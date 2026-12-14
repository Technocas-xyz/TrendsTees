
import csv
import hashlib
import io
import json
import hmac
import ipaddress
import os
import re
import secrets
import string
import threading
import time
import uuid
import zipfile
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from html import escape
from typing import Annotated, Literal
from urllib.parse import quote_plus

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import stripe
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

load_dotenv()

import logging
import db_setup
from artwork import check_artwork
import mailer

FRONTEND_ORIGINS = [
    o.strip()
    for o in os.getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(",")
    if o.strip()
]
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"


@asynccontextmanager
async def lifespan(app):
    if os.getenv("AUTO_DB_SETUP", "true").lower() == "true":
        try:
            db_setup.run()
        except Exception:
            logging.getLogger("uvicorn.error").exception("Database setup failed")
            raise
    yield


app = FastAPI(title="TrendsTees API", lifespan=lifespan)

# Allow the configured frontend origins to call this API from the browser
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,  # needed so the browser sends the login cookie
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)

# Serve design images from the media folder next to main.py (works from any start directory)
MEDIA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "media")
os.makedirs(MEDIA_DIR, exist_ok=True)
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")


@contextmanager
def get_connection():
    with psycopg.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        row_factory=dict_row,
        connect_timeout=5,
    ) as conn:
        yield conn


@app.get("/")
def home():
    return {"message": "TrendsTees Backend is running!"}


@app.get("/products")
def get_products():
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT
                        product_id,
                        product_code,
                        product_name,
                        product_type,
                        product_status,
                        style_name,
                        style_description
                    FROM products
                    WHERE product_status = 'active'
                    ORDER BY product_id
                """)
                return cursor.fetchall()

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/products/{product_id}/variants")
def get_product_variants(product_id: int):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Step 1: make sure the product exists and is active
                cursor.execute(
                    """
                    SELECT product_id, product_name
                    FROM products
                    WHERE product_id = %s AND product_status = 'active'
                    """,
                    (product_id,),
                )
                product = cursor.fetchone()

                if product is None:
                    raise HTTPException(status_code=404, detail="Product not found")

                # Step 2: get the active variants for this product.
                # in_stock uses the same rule as the listing filters: a variant with inventory_stock rows needs
                # sum(on_hand - reserved) > 0; a variant without inventory rows is print on demand (always in stock).
                cursor.execute(
                    """
                    SELECT
                        pv.product_variant_id,
                        pv.sku,
                        pv.color_name,
                        pv.color_hex,
                        pv.size_code,
                        pv.size_name,
                        pv.customer_price,
                        pv.compare_at_price,
                        COALESCE((
                            SELECT SUM(s.quantity_on_hand - s.quantity_reserved)
                            FROM inventory_stock s
                            WHERE s.product_variant_id = pv.product_variant_id
                        ), 1) > 0 AS in_stock
                    FROM product_variants pv
                    WHERE pv.product_id = %s AND pv.variant_status = 'active'
                    ORDER BY
                        pv.color_order NULLS LAST,
                        pv.color_name,
                        array_position(ARRAY['XS','S','M','L','XL','2XL','3XL','4XL','5XL']::text[], pv.size_code::text),
                        pv.size_code
                    """,
                    (product_id,),
                )
                variants = cursor.fetchall()

                # Step 3: return product info plus its variants
                return {"product": product, "variants": variants}

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/interests")
def get_interests(trending: bool = False):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Top-level active categories; when trending=true, keep only trending ones
                cursor.execute(
                    """
                    SELECT
                        c.category_id,
                        c.category_name,
                        c.category_slug,
                        c.description,
                        cover.cover_url,
                        (
                            -- published designs in this interest or any of its niches
                            SELECT COUNT(*)
                            FROM designs d
                            JOIN categories dc ON dc.category_id = d.category_id
                            WHERE d.design_status = 'published'
                              AND (dc.category_id = c.category_id
                                   OR dc.parent_category_id = c.category_id)
                        ) AS design_count
                    FROM categories c
                    LEFT JOIN LATERAL (
                        -- preview image of the most recently published design
                        SELECT '/media/' || f.storage_key AS cover_url
                        FROM designs d
                        JOIN categories dc ON dc.category_id = d.category_id
                        JOIN files f ON f.file_id = d.preview_file_id
                        WHERE d.design_status = 'published'
                          AND (dc.category_id = c.category_id
                               OR dc.parent_category_id = c.category_id)
                        ORDER BY d.first_published_at DESC NULLS LAST, d.design_id DESC
                        LIMIT 1
                    ) cover ON true
                    WHERE c.parent_category_id IS NULL
                      AND c.category_status = 'active'
                      AND (%s = false OR c.is_trending = true)
                    ORDER BY c.display_order, c.category_name
                    """,
                    (trending,),
                )
                return cursor.fetchall()

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/interests/{category_slug}/niches")
def get_interest_niches(category_slug: str):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Step 1: find the active top-level interest by slug (case-insensitive).
                # cover_url = preview of the most recently published design in the interest or its niches (as in GET /interests)
                cursor.execute(
                    """
                    SELECT
                        c.category_id,
                        c.category_name,
                        c.category_slug,
                        c.description,
                        (
                            SELECT '/media/' || f.storage_key
                            FROM designs d
                            JOIN categories dc ON dc.category_id = d.category_id
                            JOIN files f ON f.file_id = d.preview_file_id
                            WHERE d.design_status = 'published'
                              AND (dc.category_id = c.category_id OR dc.parent_category_id = c.category_id)
                            ORDER BY d.first_published_at DESC NULLS LAST, d.design_id DESC
                            LIMIT 1
                        ) AS cover_url,
                        -- banner uploaded in admin (null = storefront uses public/categories/<slug>.webp)
                        (SELECT '/media/' || bf.storage_key FROM files bf WHERE bf.file_id = c.banner_file_id) AS banner_url
                    FROM categories c
                    WHERE lower(c.category_slug) = lower(%s)
                      AND c.parent_category_id IS NULL
                      AND c.category_status = 'active'
                    """,
                    (category_slug,),
                )
                interest = cursor.fetchone()

                if interest is None:
                    raise HTTPException(status_code=404, detail="Interest not found")

                # Step 2: get the active niches under this interest, each with its number of published designs
                # and cover_url = preview of its most recently published design (null when it has none)
                cursor.execute(
                    """
                    SELECT
                        n.category_id,
                        n.category_name,
                        n.category_slug,
                        n.description,
                        (
                            SELECT COUNT(*)
                            FROM designs d
                            WHERE d.category_id = n.category_id
                              AND d.design_status = 'published'
                        ) AS count,
                        COALESCE(
                            -- icon uploaded in admin, else the niche's newest design
                            (SELECT '/media/' || icf.storage_key FROM files icf WHERE icf.file_id = n.icon_file_id),
                            (
                            SELECT '/media/' || f.storage_key
                            FROM designs d
                            JOIN files f ON f.file_id = d.preview_file_id
                            WHERE d.category_id = n.category_id
                              AND d.design_status = 'published'
                            ORDER BY d.first_published_at DESC NULLS LAST, d.design_id DESC
                            LIMIT 1
                        )) AS cover_url
                    FROM categories n
                    WHERE n.parent_category_id = %s
                      AND n.category_status = 'active'
                    ORDER BY n.display_order, n.category_name
                    """,
                    (interest["category_id"],),
                )
                niches = cursor.fetchall()

                # Step 3: return the interest plus its niches
                return {"interest": interest, "niches": niches}

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


# Sizes in display order; any other size code is listed after these, alphabetically
SIZE_ORDER = ["XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL"]
# Most values accepted in one sizes / colors filter
MAX_FILTER_VALUES = 20

# Shared SQL for GET /designs and GET /designs/facets. The text is fixed: user values are only
# ever passed as %(name)s parameters. A filter whose parameter is None (NULL) is switched off,
# which is how each facet ignores its own filter.
#
# available = what a design can be bought in: enabled for an active product, active variant, and
#   not out of stock. A variant with inventory_stock rows needs sum(on_hand - reserved) > 0;
#   a variant with no inventory rows is print on demand, so it is always available.
# base = published designs matching category, search and product type, with starting_price
#   and popularity calculated once per design.
DESIGNS_BASE_SQL = """
WITH available AS (
    SELECT DISTINCT
        dps.design_id,
        p.product_type::text AS product_type,
        pv.size_code,
        pv.color_name,
        pv.color_hex
    FROM design_product_settings dps
    JOIN products p ON p.product_id = dps.product_id
    JOIN product_variants pv ON pv.product_id = p.product_id
    WHERE dps.is_enabled = true
      AND p.product_status = 'active'
      AND pv.variant_status = 'active'
      AND COALESCE((
            SELECT SUM(s.quantity_on_hand - s.quantity_reserved)
            FROM inventory_stock s
            WHERE s.product_variant_id = pv.product_variant_id
          ), 1) > 0
),
base AS (
    SELECT
        d.design_id,
        d.public_design_code,
        d.title,
        d.preview_file_id,
        CASE WHEN f.storage_key IS NULL THEN NULL
             ELSE '/media/' || f.storage_key END AS preview_url,
        d.category_id,
        c.category_name,
        d.first_published_at,
        CASE WHEN df.storage_key IS NULL THEN NULL
             ELSE '/media/' || df.storage_key END AS dark_preview_url,
        (
            -- placement on the card's product: the chosen product type, else the T-Shirt
            SELECT dps.scale_percent FROM design_product_settings dps
            JOIN products pp ON pp.product_id = dps.product_id
            WHERE dps.design_id = d.design_id AND dps.is_enabled
              AND pp.product_type::text = lower(COALESCE(%(product_type)s::text, 'tshirt')) LIMIT 1
        ) AS scale_percent,
        (
            SELECT dps.placement_y_percent FROM design_product_settings dps
            JOIN products pp ON pp.product_id = dps.product_id
            WHERE dps.design_id = d.design_id AND dps.is_enabled
              AND pp.product_type::text = lower(COALESCE(%(product_type)s::text, 'tshirt')) LIMIT 1
        ) AS offset_y,
        (
            -- cheapest active variant of an active, enabled product (of the chosen product type)
            SELECT MIN(pv.customer_price)
            FROM design_product_settings dps
            JOIN products p ON p.product_id = dps.product_id
            JOIN product_variants pv ON pv.product_id = p.product_id
            WHERE dps.design_id = d.design_id
              AND dps.is_enabled = true
              AND p.product_status = 'active'
              AND pv.variant_status = 'active'
              AND (%(product_type)s::text IS NULL OR lower(p.product_type::text) = lower(%(product_type)s))
        ) AS starting_price,
        (
            -- number of order items for this design
            SELECT COUNT(*) FROM order_items oi WHERE oi.design_id = d.design_id
        ) AS popularity,
        (
            -- average rating and number of approved reviews (cards show the stars when the count is above 0)
            SELECT ROUND(AVG(r.rating)::numeric, 1)
            FROM reviews r WHERE r.design_id = d.design_id AND r.status = 'approved'
        ) AS rating_avg,
        (
            SELECT COUNT(*) FROM reviews r WHERE r.design_id = d.design_id AND r.status = 'approved'
        ) AS rating_count,
        -- light / dark / mixed: the card hides shirt colors the artwork would disappear on
        COALESCE(d.art_tone_override, d.art_tone, 'mixed') AS art_tone,
        d.art_color,  -- average color of the artwork: the card picks a shirt color that stands out
        -- main colors of the artwork: the shop offers only shirt colors the artwork shows well on
        -- (not sent when the admin chose the shirt colors by hand)
        CASE WHEN d.art_tone_override IS NULL THEN d.art_palette END AS art_palette
    FROM designs d
    LEFT JOIN files f ON f.file_id = d.preview_file_id
    LEFT JOIN files df ON df.file_id = d.dark_artwork_file_id
    LEFT JOIN categories c ON c.category_id = d.category_id
    LEFT JOIN categories pc ON pc.category_id = c.parent_category_id
    WHERE d.design_status = 'published'
      AND (%(slugs)s::text[] IS NULL
           OR lower(c.category_slug) = ANY(%(slugs)s::text[])
           OR lower(pc.category_slug) = ANY(%(slugs)s::text[]))
      -- search: the title or one of the design's tags contains the words
      AND (%(search)s::text IS NULL OR d.title ILIKE %(search)s OR EXISTS (
            SELECT 1 FROM design_tags dt5 JOIN tags t5 ON t5.tag_id = dt5.tag_id
            WHERE dt5.design_id = d.design_id AND t5.tag_name ILIKE %(search)s))
      -- terms (collections): the title or one of the design's tags contains ANY of the words
      AND (%(terms)s::text[] IS NULL
           OR d.title ILIKE ANY(%(terms)s::text[])
           OR EXISTS (
                SELECT 1
                FROM design_tags dt
                JOIN tags t ON t.tag_id = dt.tag_id
                WHERE dt.design_id = d.design_id
                  AND t.tag_name ILIKE ANY(%(terms)s::text[])
           ))
      -- tag: designs with exactly this tag (/tag/<tag> pages)
      AND (%(tag)s::text IS NULL OR EXISTS (
            SELECT 1 FROM design_tags dt4 JOIN tags t4 ON t4.tag_id = dt4.tag_id
            WHERE dt4.design_id = d.design_id AND lower(t4.tag_name) = lower(%(tag)s)))
      -- featured=true: Editor's Picks only
      AND (NOT %(featured)s OR d.is_featured)
      -- on_sale=true: available on a product with a sale price (regular price set above the price)
      AND (NOT %(on_sale)s OR EXISTS (
            SELECT 1 FROM design_product_settings dps6
            JOIN products p6 ON p6.product_id = dps6.product_id
            JOIN product_variants pv6 ON pv6.product_id = p6.product_id
            WHERE dps6.design_id = d.design_id AND dps6.is_enabled
              AND p6.product_status = 'active' AND pv6.variant_status = 'active'
              AND pv6.compare_at_price > pv6.customer_price))
      -- collection: picked by hand, or matching its words and/or interest (collections table, admin > Collections)
      AND (%(collection)s::text IS NULL OR EXISTS (
            SELECT 1 FROM collections col
            WHERE lower(col.collection_slug) = lower(%(collection)s)
              AND col.collection_status = 'active'
              AND (
                EXISTS (SELECT 1 FROM collection_designs cd
                        WHERE cd.collection_id = col.collection_id AND cd.design_id = d.design_id)
                OR ((cardinality(col.match_terms) > 0 OR col.category_slug IS NOT NULL)
                    AND (col.category_slug IS NULL
                         OR lower(c.category_slug) = lower(col.category_slug)
                         OR lower(pc.category_slug) = lower(col.category_slug))
                    AND (cardinality(col.match_terms) = 0
                         OR d.title ILIKE ANY(SELECT '%%' || w || '%%' FROM unnest(col.match_terms) w)
                         OR EXISTS (SELECT 1 FROM design_tags dt3 JOIN tags t3 ON t3.tag_id = dt3.tag_id
                                    WHERE dt3.design_id = d.design_id
                                      AND t3.tag_name ILIKE ANY(SELECT '%%' || w || '%%' FROM unnest(col.match_terms) w))))
              )
          ))
      AND (%(product_type)s::text IS NULL OR EXISTS (
            -- enabled for an active product of this type
            SELECT 1
            FROM design_product_settings dps2
            JOIN products p2 ON p2.product_id = dps2.product_id
            WHERE dps2.design_id = d.design_id
              AND dps2.is_enabled = true
              AND p2.product_status = 'active'
              AND lower(p2.product_type::text) = lower(%(product_type)s)
          ))
)
"""

# Filters applied to the base CTE: price (on starting_price), minimum orders, and size / color
# availability. With sizes and colors both given, ONE available variant must have a chosen size
# AND a chosen color. With a product type, that variant must also be of that product type.
DESIGNS_FILTER_SQL = """
FROM base
WHERE (%(price_min)s::numeric IS NULL OR starting_price >= %(price_min)s::numeric)
  AND (%(price_max)s::numeric IS NULL OR starting_price <= %(price_max)s::numeric)
  AND popularity >= %(min_orders)s
  AND ((%(sizes)s::text[] IS NULL AND %(colors)s::text[] IS NULL) OR EXISTS (
        SELECT 1
        FROM available a
        WHERE a.design_id = base.design_id
          AND (%(sizes)s::text[] IS NULL OR upper(a.size_code) = ANY(%(sizes)s::text[]))
          AND (%(colors)s::text[] IS NULL OR lower(a.color_name) = ANY(%(colors)s::text[]))
          AND (%(product_type)s::text IS NULL OR lower(a.product_type) = lower(%(product_type)s))
      ))
"""


def parse_filter_list(raw: str | None, name: str, max_length: int, upper: bool) -> list[str] | None:
    """Comma separated filter values -> clean list, or None when there is nothing to filter on.

    "xs, M,,m" -> ["XS", "M"] for sizes (upper=True). Colors are lower-cased (upper=False).
    Values are trimmed, empty items dropped and duplicates removed; the SQL compares
    case-insensitively, so the case used here only has to match the SQL side.
    """
    if not raw:
        return None
    values: list[str] = []
    for part in raw.split(","):
        value = part.strip()
        if not value:
            continue
        if len(value) > max_length:
            raise HTTPException(status_code=422, detail=f"{name}: each value can be at most {max_length} characters")
        value = value.upper() if upper else value.lower()
        if value not in values:
            values.append(value)
    if len(values) > MAX_FILTER_VALUES:
        raise HTTPException(status_code=422, detail=f"{name}: at most {MAX_FILTER_VALUES} values")
    return values or None


MAX_TERMS = 10


def parse_terms(raw: str | None) -> list[str] | None:
    """Comma separated words -> escaped "%word%" ILIKE patterns (None = no filter). Used by collections."""
    if not raw:
        return None
    patterns: list[str] = []
    for part in raw.split(","):
        word = part.strip().lower()
        if not word:
            continue
        if len(word) > 40:
            raise HTTPException(status_code=422, detail="terms: each word can be at most 40 characters")
        pattern = like_pattern(word)
        if pattern not in patterns:
            patterns.append(pattern)
    if len(patterns) > MAX_TERMS:
        raise HTTPException(status_code=422, detail=f"terms: at most {MAX_TERMS} words")
    return patterns or None


def design_filter_params(category_slug, search, price_min, price_max, product_type, min_orders, sizes, colors, terms=None,
                         collection=None, featured=False, tag=None, on_sale=False) -> dict:
    """Named parameters for DESIGNS_BASE_SQL + DESIGNS_FILTER_SQL. Empty strings mean "no filter"."""
    return {
        "collection": collection or None,
        "featured": bool(featured),
        "on_sale": bool(on_sale),
        "tag": (tag or "").strip() or None,
        # relevance sort: title starting with / containing the search words
        "search_prefix": f"{search}%" if search else None,
        "terms": parse_terms(terms),
        # category_slug may list several interests / niches, comma separated (Category filter, multi-select);
        # "slug" is set only when there is exactly one (its niches are shown in the sidebar)
        "slugs": [s.strip().lower() for s in (category_slug or "").split(",") if s.strip()][:30] or None,
        "slug": category_slug.strip() if category_slug and "," not in category_slug else None,
        # ILIKE pattern built here and passed as a parameter
        "search": f"%{search}%" if search else None,
        "product_type": product_type or None,
        "price_min": price_min,
        "price_max": price_max,
        "min_orders": min_orders,
        # size_code is varchar(30), color_name varchar(80)
        "sizes": parse_filter_list(sizes, "sizes", 30, upper=True),
        "colors": parse_filter_list(colors, "colors", 80, upper=False),
    }


@app.get("/designs")
def get_designs(
    category_slug: str | None = None,
    search: str | None = Query(default=None, max_length=100),
    price_min: float | None = Query(default=None, ge=0),
    price_max: float | None = Query(default=None, ge=0),
    product_type: str | None = Query(default=None, max_length=50),
    min_orders: int = Query(default=0, ge=0),
    sizes: str | None = Query(default=None, max_length=500, description='Comma separated size codes, e.g. "XS,M"'),
    colors: str | None = Query(default=None, max_length=1000, description='Comma separated color names, e.g. "Black,Navy"'),
    terms: str | None = Query(default=None, max_length=400, description='Comma separated words; title or a tag contains any of them (collections)'),
    collection: str | None = Query(default=None, max_length=140, description='Collection slug (admin > Collections)'),
    featured: bool = False,
    tag: str | None = Query(default=None, max_length=40),
    on_sale: bool = False,
    sort: Literal["newest", "price_asc", "price_desc", "popular", "relevance"] = "newest",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    # The same filter values are used by the list query and the total query
    params = design_filter_params(category_slug, search, price_min, price_max, product_type, min_orders, sizes, colors, terms, collection, featured, tag, on_sale)

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Step 1: the page of designs, filtered and sorted
                cursor.execute(
                    DESIGNS_BASE_SQL
                    + "SELECT * "
                    + DESIGNS_FILTER_SQL
                    + """
                    ORDER BY
                        -- relevance (with a search): title starts with it, then title contains it, then tag matches
                        CASE WHEN %(sort)s = 'relevance' AND %(search_prefix)s::text IS NOT NULL THEN
                            CASE WHEN title ILIKE %(search_prefix)s THEN 0 WHEN title ILIKE %(search)s THEN 1 ELSE 2 END END ASC,
                        CASE WHEN %(sort)s = 'price_asc' THEN starting_price END ASC NULLS LAST,
                        CASE WHEN %(sort)s = 'price_desc' THEN starting_price END DESC NULLS LAST,
                        CASE WHEN %(sort)s = 'popular' THEN popularity END DESC,
                        CASE WHEN %(sort)s IN ('newest', 'popular', 'relevance') THEN first_published_at END DESC NULLS LAST,
                        design_id DESC
                    LIMIT %(limit)s OFFSET %(offset)s
                    """,
                    {**params, "sort": sort, "limit": limit, "offset": offset},
                )
                rows = cursor.fetchall()

                # Step 2: total matching designs, ignoring limit/offset
                cursor.execute(
                    DESIGNS_BASE_SQL + "SELECT COUNT(*) AS total " + DESIGNS_FILTER_SQL,
                    params,
                )
                total = cursor.fetchone()["total"]

                # Step 3: colors each design on this page is available in (same "available" rule as the
                # size/color filters; only the chosen product type when one is set). One query for the whole page;
                # the unused `base` CTE is not run by PostgreSQL. Color dots and mockups on the cards use this.
                colors_by_design: dict[int, list] = {row["design_id"]: [] for row in rows}
                if rows:
                    cursor.execute(
                        DESIGNS_BASE_SQL
                        + """
                        SELECT design_id, color_name, MAX(color_hex) AS color_hex
                        FROM available
                        WHERE design_id = ANY(%(ids)s)
                          AND color_name IS NOT NULL
                          AND (%(product_type)s::text IS NULL OR lower(product_type) = lower(%(product_type)s))
                        GROUP BY design_id, color_name
                        ORDER BY design_id, color_name
                        """,
                        {**params, "ids": list(colors_by_design)},
                    )
                    for c in cursor.fetchall():
                        colors_by_design[c["design_id"]].append({"color_name": c["color_name"], "color_hex": c["color_hex"]})

                # Remove internal fields from the response (only used for filtering and ordering)
                for row in rows:
                    row["colors"] = colors_by_design[row["design_id"]]
                    row.pop("design_id")
                    row.pop("category_id")
                    row.pop("popularity")

                return {"items": rows, "total": total, "limit": limit, "offset": offset}

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/deals")
def get_deals():
    # Public: the running bulk/bundle discounts and the promo codes marked "show on website",
    # so the store can tell shoppers about them before checkout
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT rule_name, rule_type, min_total_quantity, required_product_types_json AS product_types,
                           discount_type, discount_value, ends_at
                    FROM discount_rules
                    WHERE rule_status = 'active' AND starts_at <= now() AND (ends_at IS NULL OR ends_at > now())
                    ORDER BY rule_type, min_total_quantity NULLS LAST
                    """
                )
                rules = cursor.fetchall()
                cursor.execute(
                    """
                    SELECT code, description, discount_type, discount_value, min_subtotal, ends_at
                    FROM promo_codes
                    WHERE status = 'active' AND show_on_site AND starts_at <= now()
                      AND (ends_at IS NULL OR ends_at > now())
                      AND (max_uses IS NULL OR uses_count < max_uses)
                    ORDER BY promo_id
                    """
                )
                return {"rules": rules, "promos": cursor.fetchall()}
    except psycopg.Error as e:
        raise db_error_503(e)


# Registered before /designs/{public_design_code}, otherwise "facets" would be read as a design code
@app.get("/designs/facets")
def get_design_facets(
    category_slug: str | None = None,
    search: str | None = Query(default=None, max_length=100),
    price_min: float | None = Query(default=None, ge=0),
    price_max: float | None = Query(default=None, ge=0),
    product_type: str | None = Query(default=None, max_length=50),
    min_orders: int = Query(default=0, ge=0),
    sizes: str | None = Query(default=None, max_length=500),
    colors: str | None = Query(default=None, max_length=1000),
    terms: str | None = Query(default=None, max_length=400),
    collection: str | None = Query(default=None, max_length=140),
    featured: bool = False,
    tag: str | None = Query(default=None, max_length=40),
    on_sale: bool = False,
):
    # Counts for the listing sidebar. Same filters as GET /designs; each facet ignores its own
    # filter and applies all the others, so choosing "M" still shows the counts of the other sizes.
    params = design_filter_params(category_slug, search, price_min, price_max, product_type, min_orders, sizes, colors, terms, collection, featured, tag, on_sale)

    def without(*keys):
        return {**params, **{k: None for k in keys}}

    # Designs that pass the filters, as an extra CTE after `base`
    matched_sql = ", matched AS (SELECT design_id, category_id " + DESIGNS_FILTER_SQL + ")\n"

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # total: every filter applies
                cursor.execute(DESIGNS_BASE_SQL + "SELECT COUNT(*) AS total " + DESIGNS_FILTER_SQL, params)
                total = cursor.fetchone()["total"]

                # price: range of starting prices, ignoring the price filter (null when nothing matches)
                cursor.execute(
                    DESIGNS_BASE_SQL + "SELECT MIN(starting_price) AS min, MAX(starting_price) AS max " + DESIGNS_FILTER_SQL,
                    without("price_min", "price_max"),
                )
                price = cursor.fetchone()

                # sizes: every size that exists on an available variant of a published design, with the
                # number of matching designs available in it (ignoring the size filter, keeping colors)
                cursor.execute(
                    DESIGNS_BASE_SQL + matched_sql + """
                    SELECT all_sizes.size_code, COUNT(DISTINCT a.design_id) AS count
                    FROM (
                        SELECT DISTINCT av.size_code
                        FROM available av
                        JOIN designs d ON d.design_id = av.design_id AND d.design_status = 'published'
                        WHERE av.size_code IS NOT NULL
                    ) all_sizes
                    LEFT JOIN available a
                           ON a.size_code = all_sizes.size_code
                          AND a.design_id IN (SELECT design_id FROM matched)
                          AND (%(colors)s::text[] IS NULL OR lower(a.color_name) = ANY(%(colors)s::text[]))
                          AND (%(product_type)s::text IS NULL OR lower(a.product_type) = lower(%(product_type)s))
                    GROUP BY all_sizes.size_code
                    ORDER BY array_position(%(size_order)s::text[], upper(all_sizes.size_code)::text) NULLS LAST,
                             all_sizes.size_code
                    """,
                    {**without("sizes"), "size_order": SIZE_ORDER},
                )
                size_counts = cursor.fetchall()

                # colors: same idea, ignoring the color filter and keeping the size filter
                cursor.execute(
                    DESIGNS_BASE_SQL + matched_sql + """
                    SELECT all_colors.color_name, all_colors.color_hex, COUNT(DISTINCT a.design_id) AS count
                    FROM (
                        SELECT av.color_name, MAX(av.color_hex) AS color_hex
                        FROM available av
                        JOIN designs d ON d.design_id = av.design_id AND d.design_status = 'published'
                        WHERE av.color_name IS NOT NULL
                        GROUP BY av.color_name
                    ) all_colors
                    LEFT JOIN available a
                           ON a.color_name = all_colors.color_name
                          AND a.design_id IN (SELECT design_id FROM matched)
                          AND (%(sizes)s::text[] IS NULL OR upper(a.size_code) = ANY(%(sizes)s::text[]))
                          AND (%(product_type)s::text IS NULL OR lower(a.product_type) = lower(%(product_type)s))
                    GROUP BY all_colors.color_name, all_colors.color_hex
                    ORDER BY all_colors.color_name
                    """,
                    without("colors"),
                )
                color_counts = cursor.fetchall()

                # niches: the niches of the chosen interest (or of the chosen niche's interest), counted
                # with every filter except the category. No category chosen -> no niches.
                niches = []
                if params["slug"]:
                    cursor.execute(
                        """
                        SELECT COALESCE(parent_category_id, category_id) AS interest_id
                        FROM categories
                        WHERE lower(category_slug) = lower(%(slug)s)
                          AND category_status = 'active'
                        """,
                        params,
                    )
                    found = cursor.fetchone()
                    if found is not None:
                        cursor.execute(
                            DESIGNS_BASE_SQL + matched_sql + """
                            SELECT n.category_id, n.category_name, n.category_slug, COUNT(m.design_id) AS count
                            FROM categories n
                            LEFT JOIN matched m ON m.category_id = n.category_id
                            WHERE n.parent_category_id = %(interest_id)s
                              AND n.category_status = 'active'
                            GROUP BY n.category_id, n.category_name, n.category_slug, n.display_order
                            ORDER BY n.display_order, n.category_name
                            """,
                            {**without("slug", "slugs"), "interest_id": found["interest_id"]},
                        )
                        niches = cursor.fetchall()

                # interests: every active interest (top-level category) with the number of matching designs
                # in it or in its niches, counted with every filter except the category
                cursor.execute(
                    DESIGNS_BASE_SQL + matched_sql + """
                    SELECT i.category_id, i.category_name, i.category_slug, COUNT(m.design_id) AS count
                    FROM categories i
                    LEFT JOIN categories c ON c.category_id = i.category_id OR c.parent_category_id = i.category_id
                    LEFT JOIN matched m ON m.category_id = c.category_id
                    WHERE i.parent_category_id IS NULL
                      AND i.category_status = 'active'
                    GROUP BY i.category_id, i.category_name, i.category_slug
                    ORDER BY i.category_name
                    """,
                    without("slug", "slugs"),
                )
                interests = cursor.fetchall()

                return {
                    "niches": niches,
                    "interests": interests,
                    "price": {"min": price["min"], "max": price["max"]},
                    "sizes": size_counts,
                    "colors": color_counts,
                    "total": total,
                }

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/designs/{public_design_code}")
def get_design(public_design_code: uuid.UUID):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Step 1: find the published design by its public code
                cursor.execute(
                    """
                    SELECT
                        d.design_id,
                        d.public_design_code,
                        d.title,
                        d.description,
                        d.preview_file_id,
                        CASE WHEN f.storage_key IS NULL THEN NULL
                             ELSE '/media/' || f.storage_key END AS preview_url,
                        CASE WHEN df.storage_key IS NULL THEN NULL
                             ELSE '/media/' || df.storage_key END AS dark_preview_url,
                        d.content_rating,
                        c.category_name,
                        c.category_slug
                    FROM designs d
                    LEFT JOIN files f ON f.file_id = d.preview_file_id
                    LEFT JOIN files df ON df.file_id = d.dark_artwork_file_id
                    LEFT JOIN categories c ON c.category_id = d.category_id
                    WHERE d.public_design_code = %s
                      AND d.design_status = 'published'
                    """,
                    (public_design_code,),
                )
                design = cursor.fetchone()

                if design is None:
                    raise HTTPException(status_code=404, detail="Design not found")

                # Artwork tone (light / dark / mixed): measured on the first view after a new image, admin can override
                import design_colors
                design_colors.refresh_tones(cursor, design["design_id"])
                cursor.execute("SELECT COALESCE(art_tone_override, art_tone, 'mixed') AS art_tone, art_color, "
                               "CASE WHEN art_tone_override IS NULL THEN art_palette END AS art_palette FROM designs "
                               "WHERE design_id = %s", (design["design_id"],))
                tone_row = cursor.fetchone()
                design["art_tone"], design["art_color"] = tone_row["art_tone"], tone_row["art_color"]
                design["art_palette"] = tone_row["art_palette"]

                # Step 2: products enabled for this design, with the cheapest active variant price
                cursor.execute(
                    """
                    SELECT
                        p.product_id,
                        p.product_name,
                        p.product_type,
                        p.style_name,
                        p.style_description,
                        dps.mockup_file_id,
                        dps.scale_percent,
                        dps.placement_y_percent AS offset_y,
                        MIN(pv.customer_price) AS starting_price
                    FROM design_product_settings dps
                    JOIN products p ON p.product_id = dps.product_id
                    LEFT JOIN product_variants pv
                           ON pv.product_id = p.product_id
                          AND pv.variant_status = 'active'
                    WHERE dps.design_id = %s
                      AND dps.is_enabled = true
                      AND p.product_status = 'active'
                    GROUP BY p.product_id, p.product_name, p.product_type, p.style_name, p.style_description,
                             p.style_order, dps.mockup_file_id, dps.scale_percent, dps.placement_y_percent
                    ORDER BY p.product_type = 'tshirt' DESC, min(p.product_id) OVER (PARTITION BY p.product_type), p.style_order, p.product_id
                    """,
                    (design["design_id"],),
                )
                products = cursor.fetchall()

                # Step 3: average rating and count of approved reviews (stars next to the title)
                cursor.execute(
                    "SELECT ROUND(AVG(rating)::numeric, 1) AS rating_avg, COUNT(*) AS rating_count "
                    "FROM reviews WHERE design_id = %s AND status = 'approved'",
                    (design["design_id"],),
                )
                design.update(cursor.fetchone())

                # Tags (clickable on the design page -> /tag/<tag>)
                cursor.execute(
                    "SELECT t.tag_name FROM design_tags dt JOIN tags t ON t.tag_id = dt.tag_id "
                    "WHERE dt.design_id = %s ORDER BY t.tag_name", (design["design_id"],))
                design["tags"] = [r["tag_name"] for r in cursor.fetchall()]

                # Step 4: hide the internal id and return design plus products
                design.pop("design_id")
                design["products"] = products
                return design

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


# ---------- Reviews ----------

class ReviewBody(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    email: str = Field(max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")  # same as EMAIL_PATTERN (defined later)
    rating: int = Field(ge=1, le=5)
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    body: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


def find_published_design_id(cursor, public_design_code):
    cursor.execute(
        "SELECT design_id FROM designs WHERE public_design_code = %s AND design_status = 'published'",
        (public_design_code,),
    )
    design = cursor.fetchone()
    if design is None:
        raise HTTPException(status_code=404, detail="Design not found")
    return design["design_id"]


@app.post("/designs/{public_design_code}/reviews", status_code=201)
def submit_review(public_design_code: uuid.UUID, body: ReviewBody, request: Request):
    if rate_limited(("review", client_ip(request) or "unknown"), limit=10, seconds=3600):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    # Anyone can write a review. It stays 'pending' until an admin approves it.
    try:
        user = get_current_user(request)
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    design_id = find_published_design_id(cursor, public_design_code)

                    cursor.execute(
                        "SELECT 1 FROM reviews WHERE design_id = %s AND lower(reviewer_email) = lower(%s)",
                        (design_id, body.email),
                    )
                    if cursor.fetchone():
                        raise HTTPException(status_code=409, detail="You have already reviewed this design")

                    # Verified purchase: this email has a delivered order that contains the design
                    cursor.execute(
                        """
                        SELECT o.order_id
                        FROM orders o
                        JOIN order_items oi ON oi.order_id = o.order_id
                        WHERE lower(o.contact_email) = lower(%s)
                          AND o.order_status = 'delivered'
                          AND oi.design_id = %s
                        ORDER BY o.placed_at DESC
                        LIMIT 1
                        """,
                        (body.email, design_id),
                    )
                    order = cursor.fetchone()

                    cursor.execute(
                        """
                        INSERT INTO reviews
                            (design_id, order_id, user_id, reviewer_name, reviewer_email,
                             rating, title, body, status, verified_purchase)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s)
                        """,
                        (
                            design_id,
                            order["order_id"] if order else None,
                            user["user_id"] if user else None,
                            body.name,
                            body.email,
                            body.rating,
                            body.title or None,
                            body.body or None,
                            order is not None,
                        ),
                    )
                    return {"status": "pending", "verified_purchase": order is not None}
    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/designs/{public_design_code}/reviews")
def get_design_reviews(
    public_design_code: uuid.UUID,
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
):
    # Approved reviews only, with the average, the count and the 1-5 star breakdown
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                design_id = find_published_design_id(cursor, public_design_code)

                cursor.execute(
                    "SELECT rating, COUNT(*) AS n FROM reviews WHERE design_id = %s AND status = 'approved' GROUP BY rating",
                    (design_id,),
                )
                breakdown = {str(star): 0 for star in range(1, 6)}
                for row in cursor.fetchall():
                    breakdown[str(row["rating"])] = row["n"]
                count = sum(breakdown.values())
                average = round(sum(int(s) * n for s, n in breakdown.items()) / count, 1) if count else 0

                cursor.execute(
                    """
                    SELECT review_id, reviewer_name AS name, rating, title, body, verified_purchase, created_at
                    FROM reviews
                    WHERE design_id = %s AND status = 'approved'
                    ORDER BY created_at DESC, review_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    (design_id, limit, offset),
                )
                return {
                    "average": average,
                    "count": count,
                    "breakdown": breakdown,
                    "items": cursor.fetchall(),
                    "limit": limit,
                    "offset": offset,
                }
    except psycopg.Error as e:
        raise db_error_503(e)


# ---------- Cart ----------

class AddCartItem(BaseModel):
    public_design_code: uuid.UUID
    product_variant_id: int
    quantity: int = Field(ge=1, le=100)
    # Fit chosen on the design page: "men" or "women" (kept in cart_items.customization_json)
    fit: Literal["men", "women"] | None = None


# "Classic T-Shirt" + fit -> "Classic T-Shirt (Women's fit)": cart, order, emails and packing slips show it
FIT_LABEL_SQL = ("CASE ci.customization_json ->> 'fit' WHEN 'women' THEN ' (Women''s fit)' "
                 "WHEN 'men' THEN ' (Men''s fit)' ELSE '' END")


class UpdateCartItem(BaseModel):
    quantity: int = Field(ge=1, le=100)


def build_cart_response(cursor, cart_id, cart_token):
    # Items with CURRENT variant prices (not the stored snapshot)
    cursor.execute(
        """
        SELECT
            ci.cart_item_id,
            d.public_design_code,
            d.title,
            p.product_name || """ + FIT_LABEL_SQL + """ AS product_name,
            ci.customization_json ->> 'fit' AS fit,
            pv.sku,
            pv.color_name,
            pv.size_code,
            pv.product_variant_id,
            p.product_id,
            p.product_type,
            pv.color_hex,
            CASE WHEN f.storage_key IS NULL THEN NULL
                 ELSE '/media/' || f.storage_key END AS preview_url,
            CASE WHEN df.storage_key IS NULL THEN NULL
                 ELSE '/media/' || df.storage_key END AS dark_preview_url,
            dps.scale_percent,
            dps.placement_y_percent AS offset_y,
            ci.quantity,
            pv.customer_price AS unit_price,
            ci.quantity * pv.customer_price AS line_total
        FROM cart_items ci
        JOIN designs d ON d.design_id = ci.design_id
        LEFT JOIN files f ON f.file_id = d.preview_file_id
        JOIN product_variants pv ON pv.product_variant_id = ci.product_variant_id
        JOIN products p ON p.product_id = pv.product_id
        LEFT JOIN files df ON df.file_id = d.dark_artwork_file_id
        LEFT JOIN design_product_settings dps ON dps.design_id = d.design_id AND dps.product_id = p.product_id
        WHERE ci.cart_id = %s
        ORDER BY ci.created_at, ci.cart_item_id
        """,
        (cart_id,),
    )
    items = cursor.fetchall()

    # Totals are calculated from the rows above
    item_count = sum(item["quantity"] for item in items)
    subtotal = sum(item["line_total"] for item in items)

    return {
        "cart_token": cart_token,
        "items": items,
        "item_count": item_count,
        "subtotal": subtotal,
    }


@app.post("/cart")
def create_cart():
    # The token is generated by the server, never by the client
    cart_token = uuid.uuid4()

    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    # New active guest cart that expires in 30 days
                    cursor.execute(
                        """
                        INSERT INTO carts (guest_cart_token, cart_status, expires_at)
                        VALUES (%s, 'active', now() + interval '30 days')
                        """,
                        (cart_token,),
                    )
                    return {"cart_token": cart_token}

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/cart/{cart_token}")
def get_cart(cart_token: uuid.UUID):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Step 1: find the active cart
                cursor.execute(
                    """
                    SELECT cart_id
                    FROM carts
                    WHERE guest_cart_token = %s AND cart_status = 'active'
                    """,
                    (cart_token,),
                )
                cart = cursor.fetchone()

                if cart is None:
                    raise HTTPException(status_code=404, detail="Cart not found")

                # Step 2: build the cart response
                return build_cart_response(cursor, cart["cart_id"], cart_token)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.post("/cart/{cart_token}/items")
def add_cart_item(cart_token: uuid.UUID, body: AddCartItem):
    try:
        with get_connection() as conn:
            # One transaction: any error or HTTPException rolls everything back
            with conn.transaction():
                with conn.cursor() as cursor:
                    # a. cart exists and is active (row is locked until the transaction ends)
                    cursor.execute(
                        """
                        SELECT cart_id
                        FROM carts
                        WHERE guest_cart_token = %s AND cart_status = 'active'
                        FOR UPDATE
                        """,
                        (cart_token,),
                    )
                    cart = cursor.fetchone()
                    if cart is None:
                        raise HTTPException(status_code=404, detail="Cart not found")

                    # b. design exists and is published
                    cursor.execute(
                        """
                        SELECT design_id
                        FROM designs
                        WHERE public_design_code = %s AND design_status = 'published'
                        """,
                        (body.public_design_code,),
                    )
                    design = cursor.fetchone()
                    if design is None:
                        raise HTTPException(status_code=404, detail="Design not found")

                    # c. variant exists, is active, and its product is active
                    cursor.execute(
                        """
                        SELECT
                            pv.product_variant_id,
                            pv.product_id,
                            pv.customer_price,
                            pv.minimum_quantity,
                            pv.variant_status,
                            p.product_status
                        FROM product_variants pv
                        JOIN products p ON p.product_id = pv.product_id
                        WHERE pv.product_variant_id = %s
                        """,
                        (body.product_variant_id,),
                    )
                    variant = cursor.fetchone()
                    if variant is None:
                        raise HTTPException(status_code=404, detail="Variant not found")
                    if variant["variant_status"] != "active" or variant["product_status"] != "active":
                        raise HTTPException(status_code=400, detail="Variant is not available")

                    # d. the product must be enabled for this design
                    cursor.execute(
                        """
                        SELECT 1
                        FROM design_product_settings
                        WHERE design_id = %s AND product_id = %s AND is_enabled = true
                        """,
                        (design["design_id"], variant["product_id"]),
                    )
                    if cursor.fetchone() is None:
                        raise HTTPException(
                            status_code=400,
                            detail="This product is not available for this design"
                        )

                    # e. quantity must reach the variant minimum
                    if body.quantity < variant["minimum_quantity"]:
                        raise HTTPException(
                            status_code=400,
                            detail="Minimum quantity for this variant is "
                                   + str(variant["minimum_quantity"])
                        )

                    # Is this design + variant already in the cart?
                    cursor.execute(
                        """
                        SELECT cart_item_id, quantity
                        FROM cart_items
                        WHERE cart_id = %s AND design_id = %s AND product_variant_id = %s
                          AND customization_json ->> 'fit' IS NOT DISTINCT FROM %s
                        FOR UPDATE
                        """,
                        (cart["cart_id"], design["design_id"], body.product_variant_id, body.fit),
                    )
                    existing = cursor.fetchone()

                    if existing is not None:
                        # Same item: increase quantity (max 100) and refresh the price snapshot
                        new_quantity = existing["quantity"] + body.quantity
                        if new_quantity > 100:
                            raise HTTPException(
                                status_code=400,
                                detail="Maximum quantity per item is 100"
                            )
                        cursor.execute(
                            """
                            UPDATE cart_items
                            SET quantity = %s,
                                unit_price_snapshot = %s,
                                updated_at = now()
                            WHERE cart_item_id = %s
                            """,
                            (new_quantity, variant["customer_price"], existing["cart_item_id"]),
                        )
                    else:
                        # New item: price comes from the database, never from the client
                        cursor.execute(
                            """
                            INSERT INTO cart_items
                                (cart_id, design_id, product_variant_id, quantity,
                                 unit_price_snapshot, saved_for_later, customization_json)
                            VALUES (%s, %s, %s, %s, %s, false, %s)
                            """,
                            (
                                cart["cart_id"],
                                design["design_id"],
                                body.product_variant_id,
                                body.quantity,
                                variant["customer_price"],
                                Jsonb({"fit": body.fit}) if body.fit else None,
                            ),
                        )

                    # Touch the cart
                    cursor.execute(
                        "UPDATE carts SET updated_at = now() WHERE cart_id = %s",
                        (cart["cart_id"],),
                    )

                    # Return the updated cart
                    return build_cart_response(cursor, cart["cart_id"], cart_token)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.patch("/cart/{cart_token}/items/{cart_item_id}")
def update_cart_item(cart_token: uuid.UUID, cart_item_id: int, body: UpdateCartItem):
    try:
        with get_connection() as conn:
            # One transaction: any error or HTTPException rolls everything back
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: find the active cart (locked until the transaction ends)
                    cursor.execute(
                        """
                        SELECT cart_id
                        FROM carts
                        WHERE guest_cart_token = %s AND cart_status = 'active'
                        FOR UPDATE
                        """,
                        (cart_token,),
                    )
                    cart = cursor.fetchone()
                    if cart is None:
                        raise HTTPException(status_code=404, detail="Cart not found")

                    # Step 2: the item must belong to this cart
                    cursor.execute(
                        """
                        SELECT pv.minimum_quantity
                        FROM cart_items ci
                        JOIN product_variants pv ON pv.product_variant_id = ci.product_variant_id
                        WHERE ci.cart_item_id = %s AND ci.cart_id = %s
                        """,
                        (cart_item_id, cart["cart_id"]),
                    )
                    item = cursor.fetchone()
                    if item is None:
                        raise HTTPException(status_code=404, detail="Cart item not found")

                    # Step 3: quantity must reach the variant minimum
                    if body.quantity < item["minimum_quantity"]:
                        raise HTTPException(
                            status_code=400,
                            detail="Minimum quantity for this variant is "
                                   + str(item["minimum_quantity"])
                        )

                    # Step 4: update the quantity and touch the cart
                    cursor.execute(
                        """
                        UPDATE cart_items
                        SET quantity = %s, updated_at = now()
                        WHERE cart_item_id = %s AND cart_id = %s
                        """,
                        (body.quantity, cart_item_id, cart["cart_id"]),
                    )
                    cursor.execute(
                        "UPDATE carts SET updated_at = now() WHERE cart_id = %s",
                        (cart["cart_id"],),
                    )

                    # Return the updated cart
                    return build_cart_response(cursor, cart["cart_id"], cart_token)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.delete("/cart/{cart_token}/items/{cart_item_id}")
def delete_cart_item(cart_token: uuid.UUID, cart_item_id: int):
    try:
        with get_connection() as conn:
            # One transaction: any error or HTTPException rolls everything back
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: find the active cart (locked until the transaction ends)
                    cursor.execute(
                        """
                        SELECT cart_id
                        FROM carts
                        WHERE guest_cart_token = %s AND cart_status = 'active'
                        FOR UPDATE
                        """,
                        (cart_token,),
                    )
                    cart = cursor.fetchone()
                    if cart is None:
                        raise HTTPException(status_code=404, detail="Cart not found")

                    # Step 2: delete the item, only if it belongs to this cart
                    cursor.execute(
                        """
                        DELETE FROM cart_items
                        WHERE cart_item_id = %s AND cart_id = %s
                        RETURNING cart_item_id
                        """,
                        (cart_item_id, cart["cart_id"]),
                    )
                    if cursor.fetchone() is None:
                        raise HTTPException(status_code=404, detail="Cart item not found")

                    # Step 3: touch the cart
                    cursor.execute(
                        "UPDATE carts SET updated_at = now() WHERE cart_id = %s",
                        (cart["cart_id"],),
                    )

                    # Return the updated cart
                    return build_cart_response(cursor, cart["cart_id"], cart_token)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


# ---------- Checkout and orders ----------

# Shipping methods (static for now). free_over: free when (subtotal - discount) >= this amount
# ---------- Payments (Stripe) and tax: settings from .env ----------
PAYMENT_MODE = os.getenv("PAYMENT_MODE", "demo").strip().lower()
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "").strip()
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
if PAYMENT_MODE == "stripe" and not STRIPE_SECRET_KEY:
    print("PAYMENT_MODE=stripe but STRIPE_SECRET_KEY is empty: using demo payments")
    PAYMENT_MODE = "demo"
if PAYMENT_MODE != "stripe":
    PAYMENT_MODE = "demo"
stripe.api_key = STRIPE_SECRET_KEY

TAX_MODE = "flat" if os.getenv("TAX_MODE", "none").strip().lower() == "flat" else "none"
try:
    TAX_RATES = {k.upper(): v for k, v in json.loads(os.getenv("TAX_RATES_JSON") or "{}").items()}
except (ValueError, AttributeError):
    print("TAX_RATES_JSON is not valid JSON: tax is off")
    TAX_MODE, TAX_RATES = "none", {}


def start_stripe_payment(cursor, order_id, order_code, total, email):
    # Creates a Stripe Checkout Session for the SERVER total and a pending charge row; returns the pay URL.
    # An older unpaid session of this order is marked cancelled (retry after a failed/cancelled payment).
    base = FRONTEND_ORIGINS[0].rstrip("/")
    try:
        session = stripe.checkout.Session.create(
            mode="payment",
            client_reference_id=order_code,
            customer_email=email,
            line_items=[{
                "quantity": 1,
                "price_data": {
                    "currency": "usd",
                    "unit_amount": int(total * 100),
                    "product_data": {"name": "TrendsTees order " + order_code},
                },
            }],
            payment_intent_data={"metadata": {"order_code": order_code}},
            metadata={"order_code": order_code},
            success_url=base + "/track-order?code=" + order_code + "&email=" + quote_plus(email) + "&paid=1",
            cancel_url=base + "/track-order?code=" + order_code + "&email=" + quote_plus(email),
        )
    except stripe.StripeError as e:
        print("STRIPE ERROR:", repr(e))
        raise HTTPException(status_code=502, detail="Could not start the payment. Please try again.")
    cursor.execute(
        """
        UPDATE payments SET payment_status = 'cancelled', updated_at = now()
        WHERE order_id = %s AND action_type = 'charge' AND payment_status = 'pending'
        """,
        (order_id,),
    )
    cursor.execute(
        """
        INSERT INTO payments
            (order_id, action_type, provider_code, provider_reference, currency_code, amount, payment_status)
        VALUES (%s, 'charge', 'stripe', %s, 'USD', %s, 'pending')
        """,
        (order_id, session.id, total),
    )
    return session.url


SHIPPING_METHODS = {
    "standard": {
        "code": "standard",
        "name": "Standard Shipping",
        "price": Decimal("5.99"),
        "min_days": 5,
        "max_days": 8,
        "free_over": Decimal("75.00"),
    },
    "express": {
        "code": "express",
        "name": "Express Shipping",
        "price": Decimal("14.99"),
        "min_days": 2,
        "max_days": 3,
        "free_over": None,
    },
}

mailer.get_connection = get_connection


def read_settings(cursor, keys=None):
    """system_settings as {key: value}. Values are JSON (numbers, text, objects). Missing table rows are skipped."""
    if keys:
        cursor.execute("SELECT setting_key, setting_value FROM system_settings WHERE setting_key = ANY(%s)", (list(keys),))
    else:
        cursor.execute("SELECT setting_key, setting_value FROM system_settings")
    return {row["setting_key"]: row["setting_value"] for row in cursor.fetchall()}


def live_shipping_methods(cursor):
    """SHIPPING_METHODS with the prices, days and free-shipping threshold from admin > Settings.
    Express is left out when it is switched off there."""
    st = read_settings(cursor, ["free_shipping_threshold", "standard_shipping_price", "standard_shipping_days",
                                "express_shipping_enabled", "express_shipping_price", "express_shipping_days"])
    methods = {code: dict(m) for code, m in SHIPPING_METHODS.items()}

    def money(value, default):
        try:
            return Decimal(str(value)).quantize(Decimal("0.01")) if value is not None else default
        except Exception:
            return default

    std, exp = methods["standard"], methods["express"]
    std["price"] = money(st.get("standard_shipping_price"), std["price"])
    free = st.get("free_shipping_threshold")
    std["free_over"] = None if free in (None, "", 0) else money(free, std["free_over"])
    exp["price"] = money(st.get("express_shipping_price"), exp["price"])
    for m, key in ((std, "standard_shipping_days"), (exp, "express_shipping_days")):
        days = st.get(key)
        if isinstance(days, dict) and isinstance(days.get("min"), int) and isinstance(days.get("max"), int):
            m["min_days"], m["max_days"] = days["min"], days["max"]
    if st.get("express_shipping_enabled") is False:
        methods.pop("express")
    return methods


def shipping_method(cursor, code):
    methods = live_shipping_methods(cursor)
    if code not in methods:
        raise HTTPException(status_code=422, detail="This shipping method is not available.")
    return methods[code]

# Simple email format check (no extra library needed)
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class ShippingAddress(BaseModel):
    # Max lengths match the order_addresses columns
    full_name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=40)
    line_1: str = Field(min_length=1, max_length=200)
    line_2: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    state_region: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(min_length=1, max_length=30)
    country_code: str = Field(pattern=r"^[A-Za-z]{2}$")


class CheckoutBody(BaseModel):
    cart_token: uuid.UUID
    contact_email: str = Field(max_length=320, pattern=EMAIL_PATTERN)
    shipping_method_code: Literal["standard", "express"]
    shipping_address: ShippingAddress
    promo_code: str | None = Field(default=None, max_length=40)
    billing_address: ShippingAddress | None = None  # None = billing same as shipping


class PlaceOrderBody(BaseModel):
    cart_token: uuid.UUID


def money(value):
    # Round a Decimal to 2 places (cents)
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def check_promo(cursor, code, subtotal, email=None, lock=False):
    # Returns the promo row, or raises a 400 with a clear message (invalid / expired / minimum / limit).
    # email is only known at checkout; without it the per-email limit is not checked.
    code = (code or "").strip().upper()
    cursor.execute(
        "SELECT * FROM promo_codes WHERE code = %s" + (" FOR UPDATE" if lock else ""),
        (code,),
    )
    promo = cursor.fetchone()
    if promo is None or promo["status"] != "active":
        raise HTTPException(status_code=400, detail="This promo code is not valid")
    cursor.execute(
        "SELECT (starts_at > now()) AS not_started, (ends_at IS NOT NULL AND ends_at <= now()) AS ended FROM promo_codes WHERE promo_id = %s",
        (promo["promo_id"],),
    )
    when = cursor.fetchone()
    if when["not_started"] or when["ended"]:
        raise HTTPException(status_code=400, detail="This promo code has expired")
    if subtotal < promo["min_subtotal"]:
        raise HTTPException(
            status_code=400,
            detail="Spend at least $" + str(money(promo["min_subtotal"])) + " to use this promo code",
        )
    if promo["max_uses"] is not None and promo["uses_count"] >= promo["max_uses"]:
        raise HTTPException(status_code=400, detail="This promo code has reached its usage limit")
    if email and promo["max_uses_per_email"] is not None:
        cursor.execute(
            "SELECT COUNT(*) AS n FROM promo_redemptions WHERE promo_id = %s AND lower(email) = lower(%s)",
            (promo["promo_id"], email),
        )
        if cursor.fetchone()["n"] >= promo["max_uses_per_email"]:
            raise HTTPException(status_code=400, detail="You have already used this promo code")
    return promo


def tax_settings(cursor):
    # Sales tax from admin > Settings (percent per US state). When it is switched off there,
    # the old .env values are used (TAX_MODE=flat + TAX_RATES_JSON with fractions like 0.0725).
    st = read_settings(cursor, ["sales_tax_enabled", "sales_tax_rates"])
    if st.get("sales_tax_enabled") is True:
        rates = st.get("sales_tax_rates") or {}
        return "flat", {k.upper(): Decimal(str(v)) / 100 for k, v in rates.items()}
    return TAX_MODE, {k: Decimal(str(v)) for k, v in TAX_RATES.items()}


def tax_rate_for(cursor, country_code, state_region):
    # Sales tax rate of the shipping state (0 when tax is off, outside the US, or the state has no rate)
    mode, rates = tax_settings(cursor)
    if mode != "flat" or not state_region or (country_code or "").upper() != "US":
        return Decimal("0")
    cursor.execute(
        """
        SELECT state_code FROM states
        WHERE country_code = 'US' AND (lower(state_code) = lower(%s) OR lower(state_name) = lower(%s))
        LIMIT 1
        """,
        (state_region.strip(), state_region.strip()),
    )
    row = cursor.fetchone()
    rate = rates.get(row["state_code"].upper()) if row else None
    return rate if rate else Decimal("0")


def calculate_quote(cursor, cart_id, shipping_method_code, promo_code=None, email=None, lock_promo=False,
                    country_code=None, state_region=None):
    method = shipping_method(cursor, shipping_method_code)

    # Step 1: cart items with CURRENT prices (items saved for later are not ordered)
    cursor.execute(
        """
        SELECT
            ci.design_id,
            ci.product_variant_id,
            ci.quantity,
            d.public_design_code,
            d.title,
            d.design_status,
            CASE WHEN f.storage_key IS NULL THEN NULL
                 ELSE '/media/' || f.storage_key END AS preview_url,
            pv.sku,
            pv.color_name,
            pv.size_code,
            pv.customer_price,
            pv.variant_status,
            p.product_name || """ + FIT_LABEL_SQL + """ AS product_name,
            ci.customization_json ->> 'fit' AS fit,
            p.product_type,
            p.product_status,
            p.production_days_max
        FROM cart_items ci
        JOIN designs d ON d.design_id = ci.design_id
        LEFT JOIN files f ON f.file_id = d.preview_file_id
        JOIN product_variants pv ON pv.product_variant_id = ci.product_variant_id
        JOIN products p ON p.product_id = pv.product_id
        WHERE ci.cart_id = %s AND ci.saved_for_later = false
        ORDER BY ci.created_at, ci.cart_item_id
        """,
        (cart_id,),
    )
    items = cursor.fetchall()

    if not items:
        raise HTTPException(status_code=400, detail="Your cart is empty")

    # Step 2: every item must still be available
    for item in items:
        if (
            item["design_status"] != "published"
            or item["variant_status"] != "active"
            or item["product_status"] != "active"
        ):
            raise HTTPException(
                status_code=400,
                detail=item["title"] + " is no longer available. Please remove it from your cart.",
            )
        item["unit_price"] = item["customer_price"]
        item["line_total"] = item["quantity"] * item["customer_price"]

    subtotal = sum((item["line_total"] for item in items), Decimal("0"))
    total_quantity = sum(item["quantity"] for item in items)
    product_types = {item["product_type"] for item in items}

    # Step 3: pick the single biggest discount (rules never stack)
    cursor.execute(
        """
        SELECT
            discount_rule_id,
            rule_name,
            rule_type,
            min_total_quantity,
            required_product_types_json,
            discount_type,
            discount_value
        FROM discount_rules
        WHERE rule_status = 'active'
          AND starts_at <= now()
          AND (ends_at IS NULL OR ends_at > now())
        ORDER BY discount_rule_id
        """
    )
    best = None
    discount = Decimal("0")
    for rule in cursor.fetchall():
        # Does the cart qualify for this rule?
        if rule["rule_type"] == "bundle":
            required = set(rule["required_product_types_json"])
            qualifies = len(required) > 0 and required <= product_types
        else:
            qualifies = total_quantity >= (rule["min_total_quantity"] or 0)
        if not qualifies:
            continue

        # Discount amount, never more than the subtotal
        if rule["discount_type"] == "percent":
            amount = money(subtotal * rule["discount_value"] / Decimal("100"))
        else:
            amount = money(rule["discount_value"])
        amount = min(amount, subtotal)

        if amount > discount:
            discount = amount
            best = rule

    # Step 3b: a promo code never stacks with a bundle/bulk rule: only the bigger discount is used
    promo_applied = None
    promo_message = None
    if promo_code and promo_code.strip():
        promo = check_promo(cursor, promo_code, subtotal, email, lock_promo)
        if promo["discount_type"] == "percent":
            promo_amount = money(subtotal * promo["discount_value"] / Decimal("100"))
        else:
            promo_amount = money(promo["discount_value"])
        promo_amount = min(promo_amount, subtotal)
        if promo_amount > discount:
            discount = promo_amount
            best = {"discount_rule_id": None, "rule_type": None, "rule_name": promo["code"]}
            promo_applied = promo
        else:
            promo_message = "A bigger discount is already applied, so the promo code was not used."

    # Step 4: shipping (standard is free over the threshold, based on subtotal - discount)
    shipping = method["price"]
    if method["free_over"] is not None and (subtotal - discount) >= method["free_over"]:
        shipping = Decimal("0.00")

    # Step 5: tax on items minus discount (0 unless TAX_MODE=flat and the state has a rate), then the total
    tax = money((subtotal - discount) * tax_rate_for(cursor, country_code, state_region))
    total = subtotal - discount + shipping + tax

    # Step 6: delivery window = today + longest production time + shipping days
    production_days = max(item["production_days_max"] for item in items)
    today = date.today()
    delivery_start = today + timedelta(days=production_days + method["min_days"])
    delivery_end = today + timedelta(days=production_days + method["max_days"])

    return {
        "items": items,
        "subtotal": money(subtotal),
        "discount_total": money(discount),
        "discount_rule_id": best["discount_rule_id"] if best else None,
        "discount_type": best["rule_type"] if best else None,
        "discount_name": best["rule_name"] if best else None,
        "promo_id": promo_applied["promo_id"] if promo_applied else None,
        "promo_code": promo_applied["code"] if promo_applied else None,
        "promo_message": promo_message,
        "shipping_amount": money(shipping),
        "tax_total": money(tax),
        "total": money(total),
        "estimated_delivery_start": delivery_start,
        "estimated_delivery_end": delivery_end,
    }


@app.get("/shipping-methods")
def get_shipping_methods():
    # Prices, days and free shipping come from admin > Settings
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                return list(live_shipping_methods(cursor).values())
    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/cart/{cart_token}/quote")
def get_cart_quote(
    cart_token: uuid.UUID,
    shipping_method_code: Literal["standard", "express"] = "standard",
    promo_code: str | None = Query(default=None, max_length=40),
    state: str | None = Query(default=None, max_length=100),
):
    # Order summary for the cart page: the same calculate_quote() that POST /checkout uses (discounts,
    # free shipping over the threshold, tax, delivery window), but read-only: nothing is saved and no
    # address is needed. The final, binding quote is still made by POST /checkout.
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT cart_id FROM carts WHERE guest_cart_token = %s AND cart_status = 'active'",
                    (cart_token,),
                )
                cart = cursor.fetchone()
                if cart is None:
                    raise HTTPException(status_code=404, detail="Cart not found")

                quote = calculate_quote(cursor, cart["cart_id"], shipping_method_code, promo_code,
                                        country_code="US", state_region=state)
                method = shipping_method(cursor, shipping_method_code)
                return {
                    "shipping_method_code": shipping_method_code,
                    "free_over": method["free_over"],
                    "subtotal": quote["subtotal"],
                    "discount_total": quote["discount_total"],
                    "discount_name": quote["discount_name"],
                    "promo_code": quote["promo_code"],
                    "promo_message": quote["promo_message"],
                    "shipping_amount": quote["shipping_amount"],
                    "tax_total": quote["tax_total"],
                    "tax_mode": tax_settings(cursor)[0],
                    "payment_mode": PAYMENT_MODE,
                    "total": quote["total"],
                    "estimated_delivery_start": quote["estimated_delivery_start"],
                    "estimated_delivery_end": quote["estimated_delivery_end"],
                }

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.post("/checkout")
def create_checkout(body: CheckoutBody, request: Request):
    # Address as plain JSON (country code in upper case)
    address = body.shipping_address.model_dump()
    address["country_code"] = address["country_code"].upper()

    try:
        # Logged-in customer (None for guests)
        user = get_current_user(request)
        user_id = user["user_id"] if user else None

        with get_connection() as conn:
            # One transaction: any error or HTTPException rolls everything back
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: the cart must be active (locked until the transaction ends)
                    cursor.execute(
                        """
                        SELECT cart_id
                        FROM carts
                        WHERE guest_cart_token = %s AND cart_status = 'active'
                        FOR UPDATE
                        """,
                        (body.cart_token,),
                    )
                    cart = cursor.fetchone()
                    if cart is None:
                        raise HTTPException(status_code=404, detail="Cart not found")

                    # Step 2: the address must be real (country, state, city); saves the proper names
                    validate_shipping_address(cursor, address)
                    billing = None
                    if body.billing_address is not None:
                        billing = body.billing_address.model_dump()
                        billing["country_code"] = billing["country_code"].upper()
                        validate_shipping_address(cursor, billing)

                    # Step 3: calculate the quote (also rejects an empty cart)
                    quote = calculate_quote(
                        cursor, cart["cart_id"], body.shipping_method_code, body.promo_code, body.contact_email,
                        country_code=address["country_code"], state_region=address["state_region"],
                    )

                    # Step 3: older open/ready sessions for this cart are no longer valid
                    cursor.execute(
                        """
                        UPDATE checkout_sessions
                        SET checkout_status = 'expired', updated_at = now()
                        WHERE cart_id = %s AND checkout_status IN ('open', 'ready')
                        """,
                        (cart["cart_id"],),
                    )

                    # Step 4: save the new session; the quote is valid for 30 minutes
                    cursor.execute(
                        """
                        INSERT INTO checkout_sessions
                            (cart_id, user_id, contact_email, guest_shipping_address_json,
                             shipping_method_code, shipping_amount,
                             estimated_delivery_start, estimated_delivery_end,
                             item_subtotal, discount_total, tax_total, checkout_total,
                             checkout_status, quote_expires_at, applied_discount_rule_id, promo_code,
                             billing_address_json)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                'ready', now() + interval '30 minutes', %s, %s, %s)
                        RETURNING checkout_session_id, quote_expires_at
                        """,
                        (
                            cart["cart_id"],
                            user_id,
                            body.contact_email,
                            Jsonb(address),
                            body.shipping_method_code,
                            quote["shipping_amount"],
                            quote["estimated_delivery_start"],
                            quote["estimated_delivery_end"],
                            quote["subtotal"],
                            quote["discount_total"],
                            quote["tax_total"],
                            quote["total"],
                            quote["discount_rule_id"],
                            quote["promo_code"],
                            Jsonb(billing) if billing else None,
                        ),
                    )
                    session = cursor.fetchone()

                    # Step 5: return the quote (only fields the customer needs)
                    items = [
                        {
                            "public_design_code": item["public_design_code"],
                            "title": item["title"],
                            "product_name": item["product_name"],
                            "sku": item["sku"],
                            "color_name": item["color_name"],
                            "size_code": item["size_code"],
                            "quantity": item["quantity"],
                            "unit_price": item["unit_price"],
                            "line_total": item["line_total"],
                            "preview_url": item["preview_url"],
                        }
                        for item in quote["items"]
                    ]
                    return {
                        "checkout_session_id": session["checkout_session_id"],
                        "items": items,
                        "subtotal": quote["subtotal"],
                        "discount_total": quote["discount_total"],
                        "discount_name": quote["discount_name"],
                        "promo_code": quote["promo_code"],
                        "promo_message": quote["promo_message"],
                        "shipping_amount": quote["shipping_amount"],
                        "tax_total": quote["tax_total"],
                        "total": quote["total"],
                        "payment_mode": PAYMENT_MODE,
                        "estimated_delivery_start": quote["estimated_delivery_start"],
                        "estimated_delivery_end": quote["estimated_delivery_end"],
                        "quote_expires_at": session["quote_expires_at"],
                    }

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.post("/checkout/{checkout_session_id}/place-order")
def place_order(checkout_session_id: int, body: PlaceOrderBody, request: Request, background_tasks: BackgroundTasks):
    try:
        # Logged-in customer (None for guests)
        user = get_current_user(request)
        user_id = user["user_id"] if user else None

        with get_connection() as conn:
            # One transaction: any error or HTTPException rolls everything back
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: lock the cart (any status, so a repeat call gets a clear message)
                    cursor.execute(
                        """
                        SELECT cart_id, cart_status
                        FROM carts
                        WHERE guest_cart_token = %s
                        FOR UPDATE
                        """,
                        (body.cart_token,),
                    )
                    cart = cursor.fetchone()
                    if cart is None:
                        raise HTTPException(status_code=404, detail="Cart not found")

                    # Step 2: lock the checkout session; it must belong to this cart
                    cursor.execute(
                        """
                        SELECT
                            checkout_session_id,
                            contact_email,
                            guest_shipping_address_json,
                            billing_address_json,
                            shipping_method_code,
                            promo_code,
                            checkout_total,
                            checkout_status,
                            quote_expires_at > now() AS quote_valid
                        FROM checkout_sessions
                        WHERE checkout_session_id = %s AND cart_id = %s
                        FOR UPDATE
                        """,
                        (checkout_session_id, cart["cart_id"]),
                    )
                    session = cursor.fetchone()
                    if session is None:
                        raise HTTPException(status_code=404, detail="Checkout session not found")

                    # Step 3: the session must be ready and not expired
                    if session["checkout_status"] == "completed":
                        raise HTTPException(
                            status_code=400,
                            detail="This order was already placed"
                        )
                    if (
                        session["checkout_status"] != "ready"
                        or not session["quote_valid"]
                        or cart["cart_status"] != "active"
                    ):
                        raise HTTPException(
                            status_code=400,
                            detail="Checkout expired, please review your order again"
                        )

                    # Step 4: recalculate; if the total changed the customer must review again
                    # (the promo code is checked again here, with its row locked so the usage limit holds)
                    quote = calculate_quote(
                        cursor, cart["cart_id"], session["shipping_method_code"],
                        session["promo_code"], session["contact_email"], lock_promo=True,
                        country_code=session["guest_shipping_address_json"]["country_code"],
                        state_region=session["guest_shipping_address_json"]["state_region"],
                    )
                    if quote["total"] != session["checkout_total"]:
                        raise HTTPException(
                            status_code=409,
                            detail="Prices changed, please review your order again"
                        )

                    use_stripe = PAYMENT_MODE == "stripe"

                    # Step 5: create the order with a random public code (retry if taken)
                    alphabet = string.ascii_uppercase + string.digits
                    order = None
                    for _ in range(10):
                        code = "PS-" + "".join(secrets.choice(alphabet) for _ in range(8))
                        cursor.execute(
                            """
                            INSERT INTO orders
                                (order_public_code, checkout_session_id, user_id, contact_email,
                                 item_subtotal, discount_total, shipping_total, tax_total,
                                 order_total, order_status, payment_status,
                                 applied_discount_rule_id, applied_discount_type,
                                 promo_code_id, promo_code)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                                    %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (order_public_code) DO NOTHING
                            RETURNING order_id
                            """,
                            (
                                code,
                                checkout_session_id,
                                user_id,
                                session["contact_email"],
                                quote["subtotal"],
                                quote["discount_total"],
                                quote["shipping_amount"],
                                quote["tax_total"],
                                quote["total"],
                                "payment_pending" if use_stripe else "confirmed",
                                "unpaid" if use_stripe else "paid",
                                quote["discount_rule_id"],
                                quote["discount_type"],
                                quote["promo_id"],
                                quote["promo_code"],
                            ),
                        )
                        order = cursor.fetchone()
                        if order is not None:
                            break
                    if order is None:
                        raise HTTPException(status_code=500, detail="Could not create order code")
                    order_id = order["order_id"]

                    # Promo code used: one redemption row and one more use, in this same transaction
                    if quote["promo_id"] is not None:
                        cursor.execute(
                            """
                            INSERT INTO promo_redemptions (promo_id, order_id, email, discount_amount)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (quote["promo_id"], order_id, session["contact_email"], quote["discount_total"]),
                        )
                        cursor.execute(
                            "UPDATE promo_codes SET uses_count = uses_count + 1 WHERE promo_id = %s",
                            (quote["promo_id"],),
                        )

                    # Step 6: one order item per cart item, with snapshots
                    for item in quote["items"]:
                        cursor.execute(
                            """
                            INSERT INTO order_items
                                (order_id, design_id, product_variant_id, item_title_snapshot,
                                 design_snapshot_json, product_snapshot_json,
                                 quantity, unit_price, line_total, item_status)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
                            """,
                            (
                                order_id,
                                item["design_id"],
                                item["product_variant_id"],
                                item["title"] + " - " + item["product_name"],
                                Jsonb({
                                    "public_design_code": str(item["public_design_code"]),
                                    "title": item["title"],
                                    "preview_url": item["preview_url"],
                                }),
                                Jsonb({
                                    "product_name": item["product_name"],
                                    "product_type": item["product_type"],
                                    "sku": item["sku"],
                                    "color_name": item["color_name"],
                                    "size_code": item["size_code"],
                                    "fit": item.get("fit"),
                                }),
                                item["quantity"],
                                item["unit_price"],
                                item["line_total"],
                            ),
                        )

                    # Step 7: shipping address
                    address = session["guest_shipping_address_json"]
                    cursor.execute(
                        """
                        INSERT INTO order_addresses
                            (order_id, address_type, recipient_name, phone_number,
                             line_1, line_2, city, state_region, postal_code, country_code)
                        VALUES (%s, 'shipping', %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            order_id,
                            address["full_name"],
                            address["phone"],
                            address["line_1"],
                            address.get("line_2"),
                            address["city"],
                            address["state_region"],
                            address["postal_code"],
                            address["country_code"],
                        ),
                    )

                    # Billing address: the same as shipping unless the customer entered another one
                    billing = session["billing_address_json"] or address
                    cursor.execute(
                        """
                        INSERT INTO order_addresses
                            (order_id, address_type, recipient_name, phone_number,
                             line_1, line_2, city, state_region, postal_code, country_code)
                        VALUES (%s, 'billing', %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            order_id,
                            billing["full_name"],
                            billing["phone"],
                            billing["line_1"],
                            billing.get("line_2"),
                            billing["city"],
                            billing["state_region"],
                            billing["postal_code"],
                            billing["country_code"],
                        ),
                    )

                    # Step 8: payment record + status history
                    cursor.execute(
                        """
                        INSERT INTO order_status_history (order_id, status_code, status_message)
                        VALUES (%s, 'payment_pending', 'Order placed.')
                        """,
                        (order_id,),
                    )
                    payment_url = None
                    if use_stripe:
                        # Real payment: the order waits for the Stripe webhook; the customer pays on Stripe
                        payment_url = start_stripe_payment(cursor, order_id, code, quote["total"], session["contact_email"])
                    else:
                        # Demo payment always succeeds: charge successful, order paid and confirmed
                        cursor.execute(
                            """
                            INSERT INTO payments
                                (order_id, action_type, provider_code, currency_code,
                                 amount, payment_status, processed_at)
                            VALUES (%s, 'charge', 'demo', 'USD', %s, 'successful', now())
                            """,
                            (order_id, quote["total"]),
                        )
                        cursor.execute(
                            """
                            INSERT INTO order_status_history (order_id, status_code, status_message)
                            VALUES (%s, 'confirmed', 'Payment received. Your order is confirmed.')
                            """,
                            (order_id,),
                        )

                    # Step 10: close the checkout session and convert the cart
                    cursor.execute(
                        """
                        UPDATE checkout_sessions
                        SET checkout_status = 'completed', updated_at = now()
                        WHERE checkout_session_id = %s
                        """,
                        (checkout_session_id,),
                    )
                    cursor.execute(
                        """
                        UPDATE carts
                        SET cart_status = 'converted', updated_at = now()
                        WHERE cart_id = %s
                        """,
                        (cart["cart_id"],),
                    )

                    if not use_stripe:
                        background_tasks.add_task(send_order_confirmation, code)
                    return {"order_public_code": code, "order_total": quote["total"], "payment_url": payment_url}

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


# ---------- Emails: small senders (run after the response, so a mail problem never breaks an order) ----------
RETURN_WINDOW_DAYS = 30
CARRIERS = {
    "USPS": "https://tools.usps.com/go/TrackConfirmAction?tLabels=",
    "UPS": "https://www.ups.com/track?tracknum=",
    "FedEx": "https://www.fedex.com/fedextrack/?trknbr=",
    "DHL": "https://www.dhl.com/en/express/tracking.html?AWB=",
    "Other": None,
}


def tracking_link(carrier, number):
    # Tracking page of the carrier ("Other" has no link)
    base = CARRIERS.get(carrier or "")
    return base + quote_plus(number) if base and number else None


def send_welcome(email, name):
    subject, html = mailer.welcome(name)
    mailer.send_email(email, subject, "welcome", html)


def load_order_for_email(code):
    # Order, items and shipping address as plain dicts for the email templates
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM orders WHERE order_public_code = %s", (code,))
            order = cursor.fetchone()
            if order is None:
                return None, [], None
            cursor.execute(
                """
                SELECT item_title_snapshot AS title, quantity, line_total,
                       design_snapshot_json ->> 'public_design_code' AS public_design_code,
                       product_snapshot_json ->> 'color_name' AS color_name,
                       product_snapshot_json ->> 'size_code' AS size_code
                FROM order_items WHERE order_id = %s ORDER BY order_item_id
                """,
                (order["order_id"],),
            )
            items = cursor.fetchall()
            cursor.execute(
                "SELECT * FROM order_addresses WHERE order_id = %s AND address_type = 'shipping'",
                (order["order_id"],),
            )
            return order, items, cursor.fetchone()


def send_order_confirmation(code):
    order, items, address = load_order_for_email(code)
    if order:
        subject, html = mailer.order_confirmation(order, items, address)
        mailer.send_email(order["contact_email"], subject, "order_confirmation", html)


def send_status_email(code, status):
    order, items, _ = load_order_for_email(code)
    if not order:
        return
    if status == "shipped":
        subject, html = mailer.order_shipped(
            code, order["contact_email"], order["carrier"], order["tracking_number"],
            tracking_link(order["carrier"], order["tracking_number"]),
        )
        mailer.send_email(order["contact_email"], subject, "order_shipped", html)
    elif status == "delivered":
        subject, html = mailer.order_delivered(code, order["contact_email"], items)
        mailer.send_email(order["contact_email"], subject, "order_delivered", html)


# ---------- Order tracking ----------

# Shared by /orders/track and /me/orders/{code} (fixed text; each endpoint adds its own WHERE)
ORDER_SQL = """
    SELECT
        o.order_id,
        o.order_public_code,
        o.placed_at,
        o.order_status,
        o.payment_status,
        o.item_subtotal,
        o.discount_total,
        o.shipping_total,
        o.tax_total,
        o.order_total,
        o.carrier,
        o.tracking_number,
        COALESCE(o.promo_code, dr.rule_name) AS discount_name
    FROM orders o
    LEFT JOIN discount_rules dr ON dr.discount_rule_id = o.applied_discount_rule_id
"""


def build_order_response(cursor, order):
    # Step 1: limited shipping info (name, city, country only)
    cursor.execute(
        """
        SELECT recipient_name, city, country_code
        FROM order_addresses
        WHERE order_id = %s AND address_type = 'shipping'
        """,
        (order["order_id"],),
    )
    shipping_address = cursor.fetchone()

    # Step 2: items from the snapshots saved at order time
    cursor.execute(
        """
        SELECT
            order_item_id,
            item_title_snapshot AS title,
            design_snapshot_json,
            product_snapshot_json,
            quantity,
            unit_price,
            line_total,
            item_status
        FROM order_items
        WHERE order_id = %s
        ORDER BY order_item_id
        """,
        (order["order_id"],),
    )
    items = [
        {
            "order_item_id": row["order_item_id"],
            "title": row["title"],
            "preview_url": row["design_snapshot_json"].get("preview_url"),
            "public_design_code": row["design_snapshot_json"].get("public_design_code"),
            "product_name": row["product_snapshot_json"].get("product_name"),
            "color_name": row["product_snapshot_json"].get("color_name"),
            "size_code": row["product_snapshot_json"].get("size_code"),
            "quantity": row["quantity"],
            "unit_price": row["unit_price"],
            "line_total": row["line_total"],
            "item_status": row["item_status"],
        }
        for row in cursor.fetchall()
    ]

    # Step 3: customer-visible status history, oldest first
    cursor.execute(
        """
        SELECT status_code, status_message, changed_at
        FROM order_status_history
        WHERE order_id = %s AND is_customer_visible = true
        ORDER BY changed_at, order_status_history_id
        """,
        (order["order_id"],),
    )
    history = cursor.fetchall()

    # Returns: allowed on a delivered order for 30 days, one request at a time
    cursor.execute(
        """
        SELECT
            (SELECT max(changed_at) > now() - make_interval(days => %s)
             FROM order_status_history WHERE order_id = %s AND status_code = 'delivered') AS in_window,
            (SELECT status FROM return_requests WHERE order_id = %s ORDER BY return_id DESC LIMIT 1) AS return_status
        """,
        (RETURN_WINDOW_DAYS, order["order_id"], order["order_id"]),
    )
    ret = cursor.fetchone()

    return {
        "order_public_code": order["order_public_code"],
        "carrier": order["carrier"],
        "tracking_number": order["tracking_number"],
        "tracking_url": tracking_link(order["carrier"], order["tracking_number"]),
        "can_return": order["order_status"] == "delivered" and bool(ret["in_window"])
                      and ret["return_status"] in (None, "rejected"),
        "return_status": ret["return_status"],
        "placed_at": order["placed_at"],
        "order_status": order["order_status"],
        "payment_status": order["payment_status"],
        "item_subtotal": order["item_subtotal"],
        "discount_total": order["discount_total"],
        "discount_name": order["discount_name"],
        "shipping_total": order["shipping_total"],
        "tax_total": order["tax_total"],
        "order_total": order["order_total"],
        "can_pay": PAYMENT_MODE == "stripe" and order["order_status"] == "payment_pending"
                   and order["payment_status"] == "unpaid",
        "shipping_address": shipping_address,
        "items": items,
        "status_history": history,
    }


@app.get("/orders/track")
def track_order(
    request: Request,
    code: str = Query(min_length=1, max_length=40),
    email: str = Query(min_length=1, max_length=320),
):
    # 30 lookups per 10 minutes per IP: stops guessing order codes
    if rate_limited(("track", client_ip(request) or "unknown"), limit=30, seconds=600):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # The order code and email must both match
                cursor.execute(
                    ORDER_SQL
                    + """
                    WHERE o.order_public_code = %s
                      AND lower(o.contact_email) = lower(%s)
                    """,
                    (code.strip().upper(), email.strip()),
                )
                order = cursor.fetchone()

                # Same message for a wrong code or a wrong email
                if order is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Order not found. Check the order number and email."
                    )

                return build_order_response(cursor, order)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


# ---------- Customer accounts ----------

SESSION_COOKIE = "tt_session"
SESSION_DAYS = 7
MAX_FAILED_LOGINS = 8
LOGIN_WINDOW_SECONDS = 15 * 60

# Trimmed, lower-case email in the normal email format
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, max_length=320, pattern=EMAIL_PATTERN),
]


class SignupBody(BaseModel):
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    email: Email
    password: str = Field(min_length=12, max_length=128)


class LoginBody(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=128)


def hash_password(password):
    # Random 16-byte salt + scrypt, stored as "scrypt$<salt_hex>$<hash_hex>"
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=64)
    return "scrypt$" + salt.hex() + "$" + digest.hex()


def verify_password(password, stored):
    # Any value that is not in the format above (for example a placeholder) never matches
    try:
        scheme, salt_hex, hash_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = bytes.fromhex(hash_hex)
        digest = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=16384, r=8, p=1, dklen=64
        )
    except ValueError:
        return False
    # Constant-time comparison
    return hmac.compare_digest(digest, expected)


# Used when the email is unknown, so a wrong email takes about as long as a wrong password
DUMMY_PASSWORD_HASH = hash_password("not-a-real-password")

# Failed logins kept in memory: {(email, ip): [time, time, ...]}
login_failures = {}
login_lock = threading.Lock()


def too_many_failed_logins(key):
    now = time.monotonic()
    with login_lock:
        recent = [t for t in login_failures.get(key, []) if now - t < LOGIN_WINDOW_SECONDS]
        if recent:
            login_failures[key] = recent
        else:
            login_failures.pop(key, None)
        return len(recent) >= MAX_FAILED_LOGINS


def record_failed_login(key):
    now = time.monotonic()
    with login_lock:
        login_failures.setdefault(key, []).append(now)
        # Keep memory small: drop keys whose attempts are all old
        if len(login_failures) > 10000:
            for k in list(login_failures):
                if now - login_failures[k][-1] >= LOGIN_WINDOW_SECONDS:
                    del login_failures[k]


def clear_failed_logins(key):
    with login_lock:
        login_failures.pop(key, None)


def client_ip(request):
    # Valid IP address text, or None
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def start_session(cursor, request, response, user_id):
    # Random token for the browser; only its sha256 hash is stored
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    device = (request.headers.get("user-agent") or "")[:150] or None

    cursor.execute(
        """
        INSERT INTO user_sessions (user_id, refresh_token_hash, device_label, ip_address, expires_at)
        VALUES (%s, %s, %s, %s::inet, now() + make_interval(days => %s))
        """,
        (user_id, token_hash, device, client_ip(request), SESSION_DAYS),
    )

    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_DAYS * 24 * 60 * 60,
        path="/",
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
    )


def get_current_user(request):
    # Logged-in user from the session cookie, or None
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    with get_connection() as conn:
        with conn.cursor() as cursor:
            # Session must be unrevoked and unexpired; the account must be active
            cursor.execute(
                """
                SELECT s.session_id, u.user_id, u.full_name, u.email
                FROM user_sessions s
                JOIN app_users u ON u.user_id = s.user_id
                WHERE s.refresh_token_hash = %s
                  AND s.revoked_at IS NULL
                  AND s.expires_at > now()
                  AND u.account_status = 'active'
                  AND u.deleted_at IS NULL
                """,
                (token_hash,),
            )
            row = cursor.fetchone()
            if row is None:
                return None

            cursor.execute(
                "UPDATE user_sessions SET last_active_at = now(), updated_at = now() WHERE session_id = %s",
                (row["session_id"],),
            )
            return {"user_id": row["user_id"], "full_name": row["full_name"], "email": row["email"]}


@app.post("/auth/signup")
def signup(body: SignupBody, request: Request, response: Response, background_tasks: BackgroundTasks):
    if rate_limited(("signup", client_ip(request) or "unknown"), limit=10, seconds=3600):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    # Hash first (CPU work), before opening the database transaction
    password_hash = hash_password(body.password)

    try:
        with get_connection() as conn:
            # One transaction: user, role and session are saved together or not at all
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: the email must be new
                    cursor.execute(
                        "SELECT 1 FROM app_users WHERE lower(email) = %s",
                        (body.email,),
                    )
                    if cursor.fetchone() is not None:
                        raise HTTPException(status_code=409, detail="This email is already registered.")

                    # Step 2: create the active user and give it the customer role
                    cursor.execute(
                        """
                        INSERT INTO app_users (full_name, email, password_hash, account_status)
                        VALUES (%s, %s, %s, 'active')
                        RETURNING user_id
                        """,
                        (body.full_name, body.email, password_hash),
                    )
                    user_id = cursor.fetchone()["user_id"]
                    cursor.execute(
                        "INSERT INTO user_roles (user_id, role_code) VALUES (%s, 'customer')",
                        (user_id,),
                    )

                    # Step 3: log the new user in
                    start_session(cursor, request, response, user_id)
                    background_tasks.add_task(send_welcome, body.email, body.full_name)
                    return {"user_id": user_id, "full_name": body.full_name, "email": body.email}

    except psycopg.errors.UniqueViolation:
        # Two signups with the same email at the same moment
        raise HTTPException(status_code=409, detail="This email is already registered.")

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response):
    email = body.email.strip().lower()
    key = (email, client_ip(request) or "unknown")

    # Step 1: too many recent failures for this email + IP
    if too_many_failed_logins(key):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")

    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 2: find the active user
                    cursor.execute(
                        """
                        SELECT user_id, full_name, email, password_hash
                        FROM app_users
                        WHERE lower(email) = %s
                          AND account_status = 'active'
                          AND deleted_at IS NULL
                        """,
                        (email,),
                    )
                    user = cursor.fetchone()

                    # Step 3: check the password (a dummy hash is checked for unknown emails)
                    stored = user["password_hash"] if user else DUMMY_PASSWORD_HASH
                    password_ok = verify_password(body.password, stored)

                    # Same message for a wrong email and a wrong password
                    if user is None or not password_ok:
                        record_failed_login(key)
                        raise HTTPException(status_code=401, detail="Invalid email or password.")

                    # Step 4: success - reset the counter, save the login time, start a session
                    clear_failed_logins(key)
                    cursor.execute(
                        "UPDATE app_users SET last_login_at = now(), updated_at = now() WHERE user_id = %s",
                        (user["user_id"],),
                    )
                    start_session(cursor, request, response, user["user_id"])
                    return {"user_id": user["user_id"], "full_name": user["full_name"], "email": user["email"]}

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.post("/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)

    try:
        if token:
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            with get_connection() as conn:
                with conn.transaction():
                    with conn.cursor() as cursor:
                        # Revoke the session (does nothing if it is unknown or already revoked)
                        cursor.execute(
                            """
                            UPDATE user_sessions
                            SET revoked_at = now(), updated_at = now()
                            WHERE refresh_token_hash = %s AND revoked_at IS NULL
                            """,
                            (token_hash,),
                        )

        # Always remove the cookie and answer 200, even when nobody was logged in
        response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=COOKIE_SECURE)
        return {"message": "Logged out"}

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/auth/me")
def get_me(request: Request):
    try:
        user = get_current_user(request)
        if user is None:
            raise HTTPException(status_code=401, detail="Not logged in")

        # Tell the website which admin pages and actions this user may use
        with get_connection() as conn:
            with conn.cursor() as cursor:
                roles = get_user_roles(cursor, user["user_id"])
                permissions = get_user_permissions(cursor, user["user_id"])

        is_super_admin = any(role["role_code"] == "admin" for role in roles)
        user["is_admin"] = is_super_admin  # kept for older callers; same as is_super_admin
        user["is_super_admin"] = is_super_admin
        user["is_staff"] = any(role["is_staff"] for role in roles)
        user["roles"] = [{"role_code": r["role_code"], "role_name": r["role_name"]} for r in roles]
        user["permissions"] = permissions
        return user

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.post("/cart/{cart_token}/claim")
def claim_cart(cart_token: uuid.UUID, request: Request):
    try:
        user = get_current_user(request)
        if user is None:
            raise HTTPException(status_code=401, detail="Not logged in")

        with get_connection() as conn:
            # One transaction: the merge is all or nothing
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: the cart must be active and free (or already this user's)
                    cursor.execute(
                        """
                        SELECT cart_id, user_id
                        FROM carts
                        WHERE guest_cart_token = %s AND cart_status = 'active'
                        FOR UPDATE
                        """,
                        (cart_token,),
                    )
                    cart = cursor.fetchone()
                    if cart is None or cart["user_id"] not in (None, user["user_id"]):
                        raise HTTPException(status_code=404, detail="Cart not found")

                    if cart["user_id"] is None:
                        # Step 2: does the user already have another active cart?
                        cursor.execute(
                            """
                            SELECT cart_id
                            FROM carts
                            WHERE user_id = %s AND cart_status = 'active' AND cart_id <> %s
                            FOR UPDATE
                            """,
                            (user["user_id"], cart["cart_id"]),
                        )
                        old_cart = cursor.fetchone()

                        if old_cart is not None:
                            # Step 3: move its items into this cart (same design + variant adds up, max 100)
                            cursor.execute(
                                """
                                SELECT cart_item_id, design_id, product_variant_id, quantity,
                                       customization_json ->> 'fit' AS fit
                                FROM cart_items
                                WHERE cart_id = %s
                                ORDER BY cart_item_id
                                """,
                                (old_cart["cart_id"],),
                            )
                            for item in cursor.fetchall():
                                cursor.execute(
                                    """
                                    UPDATE cart_items
                                    SET quantity = LEAST(quantity + %s, 100), updated_at = now()
                                    WHERE cart_id = %s AND design_id = %s AND product_variant_id = %s
                                      AND customization_json ->> 'fit' IS NOT DISTINCT FROM %s
                                    RETURNING cart_item_id
                                    """,
                                    (item["quantity"], cart["cart_id"], item["design_id"], item["product_variant_id"], item["fit"]),
                                )
                                if cursor.fetchone() is None:
                                    # Not in this cart yet: move the row
                                    cursor.execute(
                                        "UPDATE cart_items SET cart_id = %s, updated_at = now() WHERE cart_item_id = %s",
                                        (cart["cart_id"], item["cart_item_id"]),
                                    )
                                else:
                                    # Merged into an existing row: remove the old one
                                    cursor.execute(
                                        "DELETE FROM cart_items WHERE cart_item_id = %s",
                                        (item["cart_item_id"],),
                                    )

                            # Step 4: the old cart is retired first (only one active cart per user is allowed)
                            cursor.execute(
                                "UPDATE carts SET cart_status = 'abandoned', updated_at = now() WHERE cart_id = %s",
                                (old_cart["cart_id"],),
                            )

                        # Step 5: this cart now belongs to the user
                        cursor.execute(
                            "UPDATE carts SET user_id = %s, updated_at = now() WHERE cart_id = %s",
                            (user["user_id"], cart["cart_id"]),
                        )

                    return build_cart_response(cursor, cart["cart_id"], cart_token)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/me/orders")
def get_my_orders(request: Request):
    try:
        user = get_current_user(request)
        if user is None:
            raise HTTPException(status_code=401, detail="Not logged in")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                # The user's orders, newest first, with the first item's image
                cursor.execute(
                    """
                    SELECT
                        o.order_public_code,
                        o.placed_at,
                        o.order_status,
                        o.payment_status,
                        o.order_total,
                        (
                            SELECT COALESCE(SUM(oi.quantity), 0)::int
                            FROM order_items oi
                            WHERE oi.order_id = o.order_id
                        ) AS item_count,
                        (
                            SELECT oi.design_snapshot_json ->> 'preview_url'
                            FROM order_items oi
                            WHERE oi.order_id = o.order_id
                            ORDER BY oi.order_item_id
                            LIMIT 1
                        ) AS preview_url
                    FROM orders o
                    WHERE o.user_id = %s
                    ORDER BY o.placed_at DESC, o.order_id DESC
                    """,
                    (user["user_id"],),
                )
                return cursor.fetchall()

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/me/orders/{order_public_code}")
def get_my_order(order_public_code: str, request: Request):
    try:
        user = get_current_user(request)
        if user is None:
            raise HTTPException(status_code=401, detail="Not logged in")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Only an order that belongs to this user
                cursor.execute(
                    ORDER_SQL
                    + """
                    WHERE o.order_public_code = %s AND o.user_id = %s
                    """,
                    (order_public_code.strip().upper(), user["user_id"]),
                )
                order = cursor.fetchone()
                if order is None:
                    raise HTTPException(status_code=404, detail="Order not found")

                return build_order_response(cursor, order)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


# ---------- Admin ----------

ORDER_STATUSES = [
    "payment_pending", "confirmed", "printing", "quality_check",
    "packed", "shipped", "delivered", "cancelled", "refunded",
]

# Allowed status moves: current status -> statuses it may move to
ALLOWED_STATUS_MOVES = {
    "payment_pending": ["confirmed", "cancelled"],
    "confirmed": ["printing", "cancelled"],
    "printing": ["quality_check"],
    "quality_check": ["packed", "printing"],  # printing again = failed quality check, reprint
    "packed": ["shipped"],
    "shipped": ["delivered"],
}

# Message shown to the customer when the admin does not type one
DEFAULT_STATUS_MESSAGES = {
    "confirmed": "Your order is confirmed.",
    "printing": "Your order is being printed.",
    "quality_check": "Your order is in quality check.",
    "packed": "Your order is packed and ready to ship.",
    "shipped": "Your order has shipped.",
    "delivered": "Your order has been delivered.",
    "cancelled": "Your order was cancelled.",
}


class OrderStatusBody(BaseModel):
    new_status: str = Field(min_length=1, max_length=30)
    message: str | None = Field(default=None, max_length=250)
    customer_visible: bool = True
    carrier: str | None = Field(default=None, max_length=20)
    tracking_number: str | None = Field(default=None, max_length=60)


def has_admin_role(cursor, user_id):
    # True if the user has an admin role that is not revoked
    cursor.execute(
        """
        SELECT 1
        FROM user_roles
        WHERE user_id = %s AND role_code = 'admin' AND revoked_at IS NULL
        """,
        (user_id,),
    )
    return cursor.fetchone() is not None


def get_user_roles(cursor, user_id):
    # The user's active (not revoked) roles
    cursor.execute(
        """
        SELECT r.role_code, r.role_name, r.is_staff
        FROM user_roles ur
        JOIN admin_roles r ON r.role_code = ur.role_code
        WHERE ur.user_id = %s AND ur.revoked_at IS NULL
        ORDER BY r.is_system DESC, r.role_name
        """,
        (user_id,),
    )
    return cursor.fetchall()


def get_user_permissions(cursor, user_id):
    # Permission codes of the user's active roles, in display order
    cursor.execute(
        "SELECT role_code FROM user_roles WHERE user_id = %s AND revoked_at IS NULL",
        (user_id,),
    )
    role_codes = [row["role_code"] for row in cursor.fetchall()]
    if not role_codes:
        return []

    if "admin" in role_codes:
        # Super Admin has every permission, no role_permission rows needed
        cursor.execute("SELECT permission_code FROM admin_permissions ORDER BY sort_order, permission_code")
    else:
        # Everyone else: the union of the permissions of their roles
        cursor.execute(
            """
            SELECT DISTINCT p.permission_code, p.sort_order
            FROM admin_role_permissions rp
            JOIN admin_permissions p ON p.permission_code = rp.permission_code
            WHERE rp.role_code = ANY(%s)
            ORDER BY p.sort_order, p.permission_code
            """,
            (role_codes,),
        )
    return [row["permission_code"] for row in cursor.fetchall()]


def require_permission(request, permission_code):
    return require_any_permission(request, [permission_code])


def require_any_permission(request, permission_codes):
    # Not logged in or account not active -> 401; none of the permissions -> 403.
    # Returns the user with "permissions", "roles" and "is_super_admin" added.
    user = get_current_user(request)  # only returns users whose account is active
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")

    with get_connection() as conn:
        with conn.cursor() as cursor:
            roles = get_user_roles(cursor, user["user_id"])
            permissions = get_user_permissions(cursor, user["user_id"])

    if not any(code in permissions for code in permission_codes):
        raise HTTPException(status_code=403, detail="You don't have permission for this.")

    user["permissions"] = permissions
    user["roles"] = roles
    user["is_super_admin"] = any(role["role_code"] == "admin" for role in roles)
    return user


def write_audit(cursor, request, admin, action_code, entity_id, summary, before, after, entity_type="order"):
    # One audit_logs row for every admin change
    cursor.execute(
        """
        INSERT INTO audit_logs
            (acted_by_user_id, action_code, entity_type, entity_id, action_summary,
             before_data, after_data, ip_address, device_label)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s::inet, %s)
        """,
        (
            admin["user_id"],
            action_code,
            entity_type,
            entity_id,
            summary,
            Jsonb(before),
            Jsonb(after),
            client_ip(request),
            (request.headers.get("user-agent") or "")[:150] or None,
        ),
    )


def build_admin_order_response(cursor, order_public_code):
    # Same data as /orders/track, plus the private details only admins may see
    cursor.execute(
        ORDER_SQL + " WHERE o.order_public_code = %s",
        (order_public_code,),
    )
    order = cursor.fetchone()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    result = build_order_response(cursor, order)

    # Contact email and the customer account (None for a guest order)
    cursor.execute(
        """
        SELECT o.contact_email, u.user_id, u.full_name, u.email
        FROM orders o
        LEFT JOIN app_users u ON u.user_id = o.user_id
        WHERE o.order_id = %s
        """,
        (order["order_id"],),
    )
    who = cursor.fetchone()
    result["contact_email"] = who["contact_email"]
    result["customer"] = (
        None if who["user_id"] is None
        else {"user_id": who["user_id"], "full_name": who["full_name"], "email": who["email"]}
    )

    # Full shipping address (the customer view only has name, city and country)
    cursor.execute(
        """
        SELECT recipient_name, phone_number, line_1, line_2, city,
               state_region, postal_code, country_code
        FROM order_addresses
        WHERE order_id = %s AND address_type = 'shipping'
        """,
        (order["order_id"],),
    )
    result["shipping_address"] = cursor.fetchone()
    cursor.execute(
        """
        SELECT recipient_name, phone_number, line_1, line_2, city,
               state_region, postal_code, country_code
        FROM order_addresses
        WHERE order_id = %s AND address_type = 'billing'
        """,
        (order["order_id"],),
    )
    result["billing_address"] = cursor.fetchone()

    # Payments
    cursor.execute(
        """
        SELECT payment_public_code, action_type, provider_code, provider_reference,
               currency_code, amount, payment_status, reason, processed_at
        FROM payments
        WHERE order_id = %s
        ORDER BY payment_id
        """,
        (order["order_id"],),
    )
    result["payments"] = cursor.fetchall()

    # All status history, including entries the customer cannot see
    cursor.execute(
        """
        SELECT h.status_code, h.status_message, h.is_customer_visible, h.changed_at,
               h.changed_by_user_id, u.full_name AS changed_by_name
        FROM order_status_history h
        LEFT JOIN app_users u ON u.user_id = h.changed_by_user_id
        WHERE h.order_id = %s
        ORDER BY h.changed_at, h.order_status_history_id
        """,
        (order["order_id"],),
    )
    result["status_history"] = cursor.fetchall()
    return result


@app.get("/admin/stats")
def get_admin_stats(request: Request):
    try:
        admin = require_permission(request, "dashboard.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Order counts and revenue (cancelled orders are not counted as revenue)
                cursor.execute(
                    """
                    SELECT
                        COUNT(*) FILTER (WHERE placed_at >= date_trunc('day', now())) AS orders_today,
                        COUNT(*) AS orders_total,
                        COALESCE(SUM(order_total) FILTER (WHERE order_status <> 'cancelled'), 0) AS revenue_total
                    FROM orders
                    """
                )
                totals = cursor.fetchone()

                # Orders per status (every status is listed, with 0 when there are none)
                cursor.execute("SELECT order_status, COUNT(*) AS n FROM orders GROUP BY order_status")
                by_status = {status: 0 for status in ORDER_STATUSES}
                for row in cursor.fetchall():
                    by_status[row["order_status"]] = row["n"]

                cursor.execute("SELECT COUNT(*) AS n FROM designs WHERE design_status = 'published'")
                designs_published = cursor.fetchone()["n"]

                # Customers = users who have a customer role and are not deleted
                cursor.execute(
                    """
                    SELECT COUNT(DISTINCT u.user_id) AS n
                    FROM app_users u
                    JOIN user_roles r ON r.user_id = u.user_id
                    WHERE r.role_code = 'customer' AND r.revoked_at IS NULL AND u.deleted_at IS NULL
                    """
                )
                customers_total = cursor.fetchone()["n"]

                # Last 5 orders
                cursor.execute(
                    """
                    SELECT
                        o.order_public_code,
                        o.placed_at,
                        COALESCE(u.full_name, o.contact_email) AS customer,
                        o.order_total,
                        o.order_status
                    FROM orders o
                    LEFT JOIN app_users u ON u.user_id = o.user_id
                    ORDER BY o.placed_at DESC, o.order_id DESC
                    LIMIT 5
                    """
                )
                recent_orders = cursor.fetchall()

                return {
                    "orders_today": totals["orders_today"],
                    "orders_total": totals["orders_total"],
                    # Revenue is finance data: hidden (null) without finance.view
                    "revenue_total": totals["revenue_total"] if "finance.view" in admin["permissions"] else None,
                    "orders_by_status": by_status,
                    "designs_published": designs_published,
                    "customers_total": customers_total,
                    "recent_orders": recent_orders,
                }

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


LOW_STOCK_THRESHOLD = 25


def pct_change(current, previous):
    # % change against the previous period; None when there is nothing to compare with
    if not previous:
        return None
    return round((float(current) - float(previous)) / float(previous) * 100, 1)


@app.get("/admin/dashboard")
def get_admin_dashboard(request: Request, days: int = Query(30)):
    # Read-only numbers for the admin dashboard: the last `days` days against the `days` before them
    if days not in (7, 30, 90):
        raise HTTPException(status_code=422, detail="days must be 7, 30 or 90")
    try:
        admin = require_permission(request, "dashboard.view")
        show_money = "finance.view" in admin["permissions"]

        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Cancelled and refunded orders do not count as revenue
                cursor.execute(
                    """
                    SELECT
                        COUNT(*) FILTER (WHERE placed_at >= now() - make_interval(days => %(d)s)) AS orders_now,
                        COUNT(*) FILTER (WHERE placed_at <  now() - make_interval(days => %(d)s)) AS orders_prev,
                        COALESCE(SUM(order_total) FILTER (
                            WHERE placed_at >= now() - make_interval(days => %(d)s)
                              AND order_status NOT IN ('cancelled','refunded')), 0) AS revenue_now,
                        COALESCE(SUM(order_total) FILTER (
                            WHERE placed_at <  now() - make_interval(days => %(d)s)
                              AND order_status NOT IN ('cancelled','refunded')), 0) AS revenue_prev
                    FROM orders
                    WHERE placed_at >= now() - make_interval(days => %(d)s * 2)
                    """,
                    {"d": days},
                )
                o = cursor.fetchone()

                cursor.execute(
                    """
                    SELECT
                        COUNT(*) FILTER (WHERE u.created_at >= now() - make_interval(days => %(d)s)) AS now_n,
                        COUNT(*) FILTER (WHERE u.created_at <  now() - make_interval(days => %(d)s)) AS prev_n
                    FROM app_users u
                    WHERE u.deleted_at IS NULL
                      AND u.created_at >= now() - make_interval(days => %(d)s * 2)
                      AND EXISTS (SELECT 1 FROM user_roles r
                                  WHERE r.user_id = u.user_id AND r.role_code = 'customer' AND r.revoked_at IS NULL)
                    """,
                    {"d": days},
                )
                c = cursor.fetchone()

                cursor.execute(
                    """
                    SELECT
                        COUNT(*) AS total,
                        COUNT(*) FILTER (WHERE first_published_at >= now() - make_interval(days => %(d)s)) AS new_now,
                        COUNT(*) FILTER (WHERE first_published_at <  now() - make_interval(days => %(d)s)
                                           AND first_published_at >= now() - make_interval(days => %(d)s * 2)) AS new_prev
                    FROM designs
                    WHERE design_status = 'published'
                    """,
                    {"d": days},
                )
                dsg = cursor.fetchone()

                # One row per day (server time zone), with 0 on days without data
                cursor.execute(
                    """
                    WITH d AS (
                        SELECT generate_series(
                            date_trunc('day', now()) - make_interval(days => %(d)s - 1),
                            date_trunc('day', now()), interval '1 day') AS day
                    )
                    SELECT
                        d.day::date AS day,
                        COALESCE((SELECT SUM(o.order_total) FROM orders o
                                  WHERE date_trunc('day', o.placed_at) = d.day
                                    AND o.order_status NOT IN ('cancelled','refunded')), 0) AS revenue,
                        (SELECT COUNT(*) FROM orders o WHERE date_trunc('day', o.placed_at) = d.day) AS orders,
                        (SELECT COUNT(*) FROM app_users u
                          WHERE date_trunc('day', u.created_at) = d.day AND u.deleted_at IS NULL
                            AND EXISTS (SELECT 1 FROM user_roles r
                                        WHERE r.user_id = u.user_id AND r.role_code = 'customer'
                                          AND r.revoked_at IS NULL)) AS customers
                    FROM d
                    ORDER BY d.day
                    """,
                    {"d": days},
                )
                series = cursor.fetchall()

                # Orders per status in this period (every status is listed)
                cursor.execute(
                    """
                    SELECT order_status, COUNT(*) AS n FROM orders
                    WHERE placed_at >= now() - make_interval(days => %(d)s)
                    GROUP BY order_status
                    """,
                    {"d": days},
                )
                by_status = {status: 0 for status in ORDER_STATUSES}
                for row in cursor.fetchall():
                    by_status[row["order_status"]] = row["n"]

                # Last 5 orders with their first item
                cursor.execute(
                    """
                    SELECT
                        o.order_public_code, o.placed_at, o.order_total, o.order_status,
                        COALESCE(u.full_name, o.contact_email) AS customer,
                        i.item_title_snapshot AS title,
                        i.design_snapshot_json ->> 'preview_url' AS preview_url,
                        i.product_snapshot_json ->> 'size_code' AS size_code,
                        i.product_snapshot_json ->> 'color_name' AS color_name,
                        (SELECT COUNT(*) FROM order_items x WHERE x.order_id = o.order_id) AS item_count
                    FROM orders o
                    LEFT JOIN app_users u ON u.user_id = o.user_id
                    LEFT JOIN LATERAL (
                        SELECT * FROM order_items x WHERE x.order_id = o.order_id
                        ORDER BY x.order_item_id LIMIT 1
                    ) i ON true
                    ORDER BY o.placed_at DESC, o.order_id DESC
                    LIMIT 5
                    """
                )
                recent_orders = cursor.fetchall()

                # Top designs by units sold in this period
                cursor.execute(
                    """
                    SELECT
                        i.design_id,
                        MAX(i.design_snapshot_json ->> 'title') AS title,
                        MAX(i.design_snapshot_json ->> 'preview_url') AS preview_url,
                        SUM(i.quantity)::int AS units,
                        SUM(i.line_total) AS revenue
                    FROM order_items i
                    JOIN orders o ON o.order_id = i.order_id
                    WHERE o.placed_at >= now() - make_interval(days => %(d)s)
                      AND o.order_status NOT IN ('cancelled','refunded')
                    GROUP BY i.design_id
                    ORDER BY units DESC, revenue DESC
                    LIMIT 5
                    """,
                    {"d": days},
                )
                top_products = cursor.fetchall()

                # Recent activity: admin changes from audit_logs and newly placed orders
                cursor.execute(
                    """
                    (SELECT a.action_summary AS text, a.action_time AS at, 'audit' AS kind
                       FROM audit_logs a ORDER BY a.action_time DESC LIMIT 8)
                    UNION ALL
                    (SELECT 'New order ' || o.order_public_code || ' placed by '
                            || COALESCE(u.full_name, o.contact_email) AS text,
                            o.placed_at AS at, 'order' AS kind
                       FROM orders o LEFT JOIN app_users u ON u.user_id = o.user_id
                      ORDER BY o.placed_at DESC LIMIT 8)
                    ORDER BY at DESC
                    LIMIT 8
                    """
                )
                activity = cursor.fetchall()

                # Inventory: only variants that have inventory rows (the others are print on demand)
                cursor.execute("SELECT EXISTS (SELECT 1 FROM inventory_stock) AS has_rows")
                has_inventory = cursor.fetchone()["has_rows"]
                low_stock = []
                threshold = read_settings(cursor, ["low_stock_threshold"]).get("low_stock_threshold")
                threshold = threshold if isinstance(threshold, int) and threshold >= 0 else LOW_STOCK_THRESHOLD
                if has_inventory:
                    cursor.execute(
                        """
                        SELECT p.product_name, pv.color_name, pv.size_code,
                               SUM(s.quantity_on_hand - s.quantity_reserved)::int AS available
                        FROM inventory_stock s
                        JOIN product_variants pv ON pv.product_variant_id = s.product_variant_id
                        JOIN products p ON p.product_id = pv.product_id
                        GROUP BY p.product_name, pv.product_variant_id, pv.color_name, pv.size_code
                        HAVING SUM(s.quantity_on_hand - s.quantity_reserved) <= %s
                        ORDER BY available, p.product_name
                        LIMIT 5
                        """,
                        (threshold,),
                    )
                    low_stock = cursor.fetchall()

                return {
                    "days": days,
                    "stats": {
                        # Revenue is finance data: hidden (null) without finance.view
                        "revenue": (
                            {"value": o["revenue_now"], "change_pct": pct_change(o["revenue_now"], o["revenue_prev"])}
                            if show_money else None
                        ),
                        "orders": {"value": o["orders_now"], "change_pct": pct_change(o["orders_now"], o["orders_prev"])},
                        "customers": {"value": c["now_n"], "change_pct": pct_change(c["now_n"], c["prev_n"])},
                        # value = all published designs; the % compares designs published in this period with the one before
                        "designs": {"value": dsg["total"], "new_in_period": dsg["new_now"],
                                    "change_pct": pct_change(dsg["new_now"], dsg["new_prev"])},
                    },
                    "series": [
                        {"day": r["day"], "revenue": r["revenue"] if show_money else None,
                         "orders": r["orders"], "customers": r["customers"]}
                        for r in series
                    ],
                    "orders_by_status": by_status,
                    "recent_orders": recent_orders,
                    "top_products": [
                        {**t, "revenue": t["revenue"] if show_money else None} for t in top_products
                    ],
                    "activity": activity,
                    "inventory": {
                        "has_inventory": has_inventory,
                        "threshold": threshold,
                        "low_stock": low_stock,
                    },
                }

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


# Shared by the admin order list and its total (fixed text, values are always %s)
ADMIN_ORDERS_FROM_SQL = """
    FROM orders o
    LEFT JOIN app_users u ON u.user_id = o.user_id
    WHERE (%s::text IS NULL OR o.order_status = %s)
      AND (%s::text IS NULL OR o.order_public_code ILIKE %s OR o.contact_email ILIKE %s)
"""


@app.get("/admin/orders")
def get_admin_orders(
    request: Request,
    status: Literal[
        "payment_pending", "confirmed", "printing", "quality_check",
        "packed", "shipped", "delivered", "cancelled", "refunded",
    ] | None = None,
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    # ILIKE pattern with the user's % and _ treated as plain characters
    term = search.strip() if search else ""
    pattern = None
    if term:
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = "%" + escaped + "%"

    filter_params = (status, status, pattern, pattern, pattern)

    try:
        require_permission(request, "orders.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Step 1: one page of orders, newest first
                cursor.execute(
                    """
                    SELECT
                        o.order_public_code,
                        o.placed_at,
                        o.contact_email,
                        u.full_name AS customer_name,
                        (
                            SELECT COALESCE(SUM(oi.quantity), 0)::int
                            FROM order_items oi
                            WHERE oi.order_id = o.order_id
                        ) AS item_count,
                        o.order_total,
                        o.order_status,
                        o.payment_status
                    """
                    + ADMIN_ORDERS_FROM_SQL
                    + """
                    ORDER BY o.placed_at DESC, o.order_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    filter_params + (limit, offset),
                )
                items = cursor.fetchall()

                # Step 2: how many orders match, ignoring limit/offset
                cursor.execute(
                    "SELECT COUNT(*) AS total " + ADMIN_ORDERS_FROM_SQL,
                    filter_params,
                )
                total = cursor.fetchone()["total"]

                return {"items": items, "total": total}

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.get("/admin/orders/{order_public_code}")
def get_admin_order(order_public_code: str, request: Request):
    try:
        require_permission(request, "orders.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                return build_admin_order_response(cursor, order_public_code.strip().upper())

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.post("/admin/orders/{order_public_code}/status")
def change_order_status(order_public_code: str, body: OrderStatusBody, request: Request, background_tasks: BackgroundTasks):
    code = order_public_code.strip().upper()

    try:
        admin = require_permission(request, "orders.manage")

        with get_connection() as conn:
            # One transaction: status, history and audit log are saved together or not at all
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: lock the order
                    cursor.execute(
                        """
                        SELECT order_id, order_status
                        FROM orders
                        WHERE order_public_code = %s
                        FOR UPDATE
                        """,
                        (code,),
                    )
                    order = cursor.fetchone()
                    if order is None:
                        raise HTTPException(status_code=404, detail="Order not found")

                    # Step 2: only the allowed moves
                    old_status = order["order_status"]
                    new_status = body.new_status
                    if new_status not in ALLOWED_STATUS_MOVES.get(old_status, []):
                        raise HTTPException(
                            status_code=400,
                            detail="Cannot move from " + old_status + " to " + new_status,
                        )

                    # Shipping needs a carrier and a tracking number
                    carrier = (body.carrier or "").strip() or None
                    tracking_number = (body.tracking_number or "").strip() or None
                    if new_status == "shipped" and (carrier not in CARRIERS or not tracking_number):
                        raise HTTPException(status_code=400, detail="Choose a carrier and enter the tracking number to ship this order.")

                    # Step 3: save the new status (cancelled also records the time)
                    cursor.execute(
                        """
                        UPDATE orders
                        SET order_status = %s,
                            cancelled_at = CASE WHEN %s = 'cancelled' THEN now() ELSE cancelled_at END,
                            carrier = CASE WHEN %s = 'shipped' THEN %s ELSE carrier END,
                            tracking_number = CASE WHEN %s = 'shipped' THEN %s ELSE tracking_number END,
                            updated_at = now()
                        WHERE order_id = %s
                        """,
                        (new_status, new_status, new_status, carrier, new_status, tracking_number, order["order_id"]),
                    )

                    # Step 4: history entry (a typed message, or the default for this status)
                    message = (body.message or "").strip() or DEFAULT_STATUS_MESSAGES[new_status]
                    cursor.execute(
                        """
                        INSERT INTO order_status_history
                            (order_id, status_code, status_message, is_customer_visible, changed_by_user_id)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (order["order_id"], new_status, message, body.customer_visible, admin["user_id"]),
                    )

                    # Step 5: audit log
                    write_audit(
                        cursor, request, admin, "order_status_changed", order["order_id"],
                        "Order " + code + " moved from " + old_status + " to " + new_status,
                        {"order_status": old_status},
                        {"order_status": new_status, "message": message,
                         "customer_visible": body.customer_visible},
                    )

                    if new_status in ("shipped", "delivered"):
                        background_tasks.add_task(send_status_email, code, new_status)
                    return build_admin_order_response(cursor, code)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


@app.post("/admin/orders/{order_public_code}/mark-paid")
def mark_order_paid(order_public_code: str, request: Request):
    code = order_public_code.strip().upper()

    try:
        admin = require_permission(request, "finance.manage")

        with get_connection() as conn:
            # One transaction: payment, order, history and audit log are saved together or not at all
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: lock the order
                    cursor.execute(
                        """
                        SELECT order_id, order_status, payment_status, order_total
                        FROM orders
                        WHERE order_public_code = %s
                        FOR UPDATE
                        """,
                        (code,),
                    )
                    order = cursor.fetchone()
                    if order is None:
                        raise HTTPException(status_code=404, detail="Order not found")

                    # Step 2: only an unpaid order that is not cancelled
                    if order["payment_status"] != "unpaid":
                        raise HTTPException(
                            status_code=400,
                            detail="Payment status is " + order["payment_status"] + ", not unpaid",
                        )
                    if order["order_status"] == "cancelled":
                        raise HTTPException(
                            status_code=400,
                            detail="Cannot mark a cancelled order as paid",
                        )

                    # Step 3: the pending charge becomes successful (demo payment, marked by hand)
                    cursor.execute(
                        """
                        UPDATE payments
                        SET payment_status = 'successful', processed_at = now(), updated_at = now()
                        WHERE order_id = %s AND action_type = 'charge' AND payment_status = 'pending'
                        RETURNING payment_id
                        """,
                        (order["order_id"],),
                    )
                    if cursor.fetchone() is None:
                        # No pending charge exists: record a successful one
                        cursor.execute(
                            """
                            INSERT INTO payments
                                (order_id, action_type, provider_code, currency_code, amount, payment_status)
                            VALUES (%s, 'charge', 'demo', 'USD', %s, 'successful')
                            """,
                            (order["order_id"], order["order_total"]),
                        )

                    # Step 4: the order is paid; a waiting order becomes confirmed
                    new_status = order["order_status"]
                    if new_status == "payment_pending":
                        new_status = "confirmed"
                    cursor.execute(
                        """
                        UPDATE orders
                        SET payment_status = 'paid', order_status = %s, updated_at = now()
                        WHERE order_id = %s
                        """,
                        (new_status, order["order_id"]),
                    )
                    if new_status != order["order_status"]:
                        cursor.execute(
                            """
                            INSERT INTO order_status_history
                                (order_id, status_code, status_message, is_customer_visible, changed_by_user_id)
                            VALUES (%s, 'confirmed', 'Payment received. Your order is confirmed.', true, %s)
                            """,
                            (order["order_id"], admin["user_id"]),
                        )

                    # Step 5: audit log
                    write_audit(
                        cursor, request, admin, "order_marked_paid", order["order_id"],
                        "Order " + code + " marked as paid",
                        {"payment_status": "unpaid", "order_status": order["order_status"]},
                        {"payment_status": "paid", "order_status": new_status},
                    )

                    return build_admin_order_response(cursor, code)

    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(
            status_code=503,
            detail="Database connection or query failed"
        )


# ---------- Stripe: pay again, webhook, refund ----------

class PayAgainBody(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    email: str = Field(min_length=1, max_length=320)


@app.post("/orders/pay")
def pay_order_again(body: PayAgainBody):
    # Retry after a failed or cancelled payment: a new Stripe Checkout Session for the same unpaid order
    if PAYMENT_MODE != "stripe":
        raise HTTPException(status_code=400, detail="Online payment is not enabled")
    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT order_id, order_public_code, order_total, order_status, payment_status, contact_email
                        FROM orders
                        WHERE order_public_code = %s AND lower(contact_email) = lower(%s)
                        FOR UPDATE
                        """,
                        (body.code.strip().upper(), body.email.strip()),
                    )
                    order = cursor.fetchone()
                    if order is None:
                        raise HTTPException(status_code=404, detail="Order not found. Check the order number and email.")
                    if order["order_status"] != "payment_pending" or order["payment_status"] != "unpaid":
                        raise HTTPException(status_code=400, detail="This order does not need a payment")
                    url = start_stripe_payment(
                        cursor, order["order_id"], order["order_public_code"],
                        order["order_total"], order["contact_email"],
                    )
                    return {"payment_url": url}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


def stripe_mark_paid(cursor, session):
    # checkout.session.completed with payment_status "paid": order paid + confirmed (safe to run twice)
    code = (session.get("client_reference_id") or "").upper()
    cursor.execute(
        "SELECT order_id, order_status, payment_status, order_total FROM orders WHERE order_public_code = %s FOR UPDATE",
        (code,),
    )
    order = cursor.fetchone()
    if order is None or order["payment_status"] != "unpaid":
        return None
    if session.get("amount_total") != int(order["order_total"] * 100):
        print("STRIPE: amount mismatch for order", code)
        return None
    intent = session.get("payment_intent")
    cursor.execute(
        """
        UPDATE payments
        SET payment_status = 'successful', provider_reference = %s, processed_at = now(), updated_at = now()
        WHERE order_id = %s AND action_type = 'charge' AND provider_reference = %s
        """,
        (intent, order["order_id"], session["id"]),
    )
    if cursor.rowcount == 0:
        cursor.execute(
            """
            INSERT INTO payments
                (order_id, action_type, provider_code, provider_reference, currency_code, amount, payment_status)
            VALUES (%s, 'charge', 'stripe', %s, 'USD', %s, 'successful')
            ON CONFLICT (provider_reference) DO NOTHING
            """,
            (order["order_id"], intent, order["order_total"]),
        )
    new_status = "confirmed" if order["order_status"] == "payment_pending" else order["order_status"]
    cursor.execute(
        "UPDATE orders SET payment_status = 'paid', order_status = %s, updated_at = now() WHERE order_id = %s",
        (new_status, order["order_id"]),
    )
    cursor.execute(
        """
        INSERT INTO order_status_history (order_id, status_code, status_message)
        VALUES (%s, %s, 'Payment received. Your order is confirmed.')
        """,
        (order["order_id"], new_status),
    )
    return code


def stripe_payment_problem(cursor, code, message, session_id=None):
    # Failed / expired payment: the order stays payment_pending so the customer can pay again
    cursor.execute(
        "SELECT order_id, payment_status FROM orders WHERE order_public_code = %s FOR UPDATE",
        ((code or "").upper(),),
    )
    order = cursor.fetchone()
    if order is None or order["payment_status"] != "unpaid":
        return
    if session_id:
        cursor.execute(
            """
            UPDATE payments SET payment_status = 'cancelled', updated_at = now()
            WHERE order_id = %s AND provider_reference = %s AND payment_status = 'pending'
            """,
            (order["order_id"], session_id),
        )
    cursor.execute(
        "INSERT INTO order_status_history (order_id, status_code, status_message) VALUES (%s, 'payment_pending', %s)",
        (order["order_id"], message),
    )


@app.post("/payments/stripe/webhook")
async def stripe_webhook(request: Request, background_tasks: BackgroundTasks):
    if not STRIPE_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Webhook is not configured")
    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(
            payload, request.headers.get("stripe-signature", ""), STRIPE_WEBHOOK_SECRET
        )
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(status_code=400, detail="Invalid signature")

    # Signature is verified: read the event as plain JSON
    event = json.loads(payload)
    kind = event["type"]
    obj = event["data"]["object"]
    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
                        if obj.get("payment_status") == "paid":
                            paid_code = stripe_mark_paid(cursor, obj)
                            if paid_code:
                                background_tasks.add_task(send_order_confirmation, paid_code)
                    elif kind in ("checkout.session.expired", "checkout.session.async_payment_failed"):
                        stripe_payment_problem(
                            cursor, obj.get("client_reference_id"),
                            "Payment was not completed. You can try again.", obj.get("id"),
                        )
                    elif kind == "payment_intent.payment_failed":
                        stripe_payment_problem(
                            cursor, (obj.get("metadata") or {}).get("order_code"),
                            "Payment failed. You can try again.",
                        )
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")
    return {"received": True}


class RefundBody(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)  # None = refund the rest
    reason: str | None = Field(default=None, max_length=150)


@app.post("/admin/orders/{order_public_code}/refund")
def refund_order(order_public_code: str, body: RefundBody, request: Request):
    code = order_public_code.strip().upper()
    try:
        admin = require_permission(request, "finance.manage")
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT order_id, order_status, payment_status, order_total
                        FROM orders WHERE order_public_code = %s FOR UPDATE
                        """,
                        (code,),
                    )
                    order = cursor.fetchone()
                    if order is None:
                        raise HTTPException(status_code=404, detail="Order not found")
                    if order["payment_status"] not in ("paid", "partially_refunded"):
                        raise HTTPException(status_code=400, detail="Only a paid order can be refunded")

                    cursor.execute(
                        """
                        SELECT payment_id, provider_code, provider_reference
                        FROM payments
                        WHERE order_id = %s AND action_type = 'charge' AND payment_status = 'successful'
                        ORDER BY payment_id DESC LIMIT 1
                        """,
                        (order["order_id"],),
                    )
                    charge = cursor.fetchone()
                    if charge is None:
                        raise HTTPException(status_code=400, detail="No successful payment found")
                    cursor.execute(
                        """
                        SELECT COALESCE(SUM(amount), 0) AS refunded
                        FROM payments
                        WHERE order_id = %s AND action_type = 'refund' AND payment_status = 'successful'
                        """,
                        (order["order_id"],),
                    )
                    remaining = order["order_total"] - cursor.fetchone()["refunded"]
                    amount = money(body.amount) if body.amount is not None else remaining
                    if amount <= 0 or amount > remaining:
                        raise HTTPException(status_code=400, detail="Refund must be between 0.01 and " + str(remaining))

                    # Money back through Stripe (demo payments have nothing to send)
                    refund_ref = None
                    if charge["provider_code"] == "stripe":
                        try:
                            refund = stripe.Refund.create(
                                payment_intent=charge["provider_reference"],
                                amount=int(amount * 100),
                                idempotency_key="refund-" + secrets.token_hex(8),
                            )
                        except stripe.StripeError as e:
                            print("STRIPE ERROR:", repr(e))
                            raise HTTPException(status_code=502, detail="Stripe refused the refund: " + str(e.user_message or e))
                        refund_ref = refund.id
                    cursor.execute(
                        """
                        INSERT INTO payments
                            (order_id, parent_payment_id, action_type, provider_code, provider_reference,
                             currency_code, amount, payment_status, reason)
                        VALUES (%s, %s, 'refund', %s, %s, 'USD', %s, 'successful', %s)
                        """,
                        (order["order_id"], charge["payment_id"], charge["provider_code"], refund_ref,
                         amount, (body.reason or "").strip() or None),
                    )

                    full = amount == remaining
                    new_payment = "refunded" if full else "partially_refunded"
                    new_status = "refunded" if full else order["order_status"]
                    cursor.execute(
                        "UPDATE orders SET payment_status = %s, order_status = %s, updated_at = now() WHERE order_id = %s",
                        (new_payment, new_status, order["order_id"]),
                    )
                    cursor.execute(
                        """
                        INSERT INTO order_status_history
                            (order_id, status_code, status_message, is_customer_visible, changed_by_user_id)
                        VALUES (%s, %s, %s, true, %s)
                        """,
                        (order["order_id"], new_status,
                         ("Your order was refunded." if full else "A partial refund of $" + str(amount) + " was issued."),
                         admin["user_id"]),
                    )
                    write_audit(
                        cursor, request, admin, "order_refunded", order["order_id"],
                        "Order " + code + " refunded $" + str(amount),
                        {"payment_status": order["payment_status"], "order_status": order["order_status"]},
                        {"payment_status": new_payment, "order_status": new_status,
                         "amount": str(amount), "reason": body.reason},
                    )
                    return build_admin_order_response(cursor, code)
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


# ---------- Password reset, profile, account delete ----------

# Tries kept in memory: {key: [time, ...]}. Used for "5 per hour" limits.
rate_hits = {}
rate_lock = threading.Lock()


def rate_limited(key, limit=5, seconds=3600):
    # Counts this try. True when the key already used up its tries in the time window.
    now = time.monotonic()
    with rate_lock:
        recent = [x for x in rate_hits.get(key, []) if now - x < seconds]
        over = len(recent) >= limit
        if not over:
            recent.append(now)
        rate_hits[key] = recent
        if len(rate_hits) > 10000:
            for k in [k for k, v in rate_hits.items() if not v or now - v[-1] >= seconds]:
                del rate_hits[k]
        return over


RESET_MESSAGE = "If an account exists for that email, we have sent a link to reset the password."


class ForgotBody(BaseModel):
    email: Email


class ResetBody(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=12, max_length=128)


@app.post("/auth/forgot-password")
def forgot_password(body: ForgotBody, request: Request, background_tasks: BackgroundTasks):
    # Same answer whether the email exists or not; 5 tries per hour per email and per IP
    blocked_email = rate_limited(("pw-email", body.email))
    blocked_ip = rate_limited(("pw-ip", client_ip(request) or "unknown"))
    if blocked_email or blocked_ip:
        return {"message": RESET_MESSAGE}
    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        "SELECT user_id, full_name FROM app_users WHERE lower(email) = %s AND account_status = 'active' AND deleted_at IS NULL",
                        (body.email,),
                    )
                    user = cursor.fetchone()
                    if user is not None:
                        token = secrets.token_urlsafe(32)
                        cursor.execute(
                            "INSERT INTO password_resets (token_hash, user_id, expires_at) VALUES (%s, %s, now() + interval '1 hour')",
                            (hashlib.sha256(token.encode("utf-8")).hexdigest(), user["user_id"]),
                        )
                        link = mailer.SITE_URL + "/reset-password?token=" + token
                        subject, html = mailer.password_reset(user["full_name"], link)
                        background_tasks.add_task(mailer.send_email, body.email, subject, "password_reset", html)
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
    return {"message": RESET_MESSAGE}


@app.post("/auth/reset-password")
def reset_password(body: ResetBody):
    token_hash = hashlib.sha256(body.token.encode("utf-8")).hexdigest()
    password_hash = hash_password(body.password)
    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Single use: the row is locked, checked and marked used in this transaction
                    cursor.execute(
                        """
                        SELECT user_id FROM password_resets
                        WHERE token_hash = %s AND used_at IS NULL AND expires_at > now()
                        FOR UPDATE
                        """,
                        (token_hash,),
                    )
                    row = cursor.fetchone()
                    if row is None:
                        raise HTTPException(status_code=400, detail="This reset link is invalid or has expired.")
                    cursor.execute("UPDATE password_resets SET used_at = now() WHERE token_hash = %s", (token_hash,))
                    cursor.execute(
                        "UPDATE app_users SET password_hash = %s, updated_at = now() WHERE user_id = %s",
                        (password_hash, row["user_id"]),
                    )
                    # Log out everywhere
                    cursor.execute(
                        "UPDATE user_sessions SET revoked_at = now(), updated_at = now() WHERE user_id = %s AND revoked_at IS NULL",
                        (row["user_id"],),
                    )
                    return {"message": "Your password was changed. You can sign in now."}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


class ProfileBody(BaseModel):
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class ChangePasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class DeleteAccountBody(BaseModel):
    password: str = Field(min_length=1, max_length=128)


def require_customer(request):
    user = get_current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user


@app.put("/me/profile")
def update_profile(body: ProfileBody, request: Request):
    user = require_customer(request)
    try:
        with get_connection() as conn:
            conn.execute(
                "UPDATE app_users SET full_name = %s, updated_at = now() WHERE user_id = %s",
                (body.full_name, user["user_id"]),
            )
        return {"full_name": body.full_name, "email": user["email"]}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


def check_current_password(cursor, user_id, password):
    cursor.execute("SELECT password_hash FROM app_users WHERE user_id = %s", (user_id,))
    if not verify_password(password, cursor.fetchone()["password_hash"]):
        raise HTTPException(status_code=400, detail="The current password is not correct.")


@app.post("/me/password")
def change_password(body: ChangePasswordBody, request: Request):
    user = require_customer(request)
    new_hash = hash_password(body.new_password)
    keep = hashlib.sha256(request.cookies.get(SESSION_COOKIE, "").encode("utf-8")).hexdigest()
    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    check_current_password(cursor, user["user_id"], body.current_password)
                    cursor.execute(
                        "UPDATE app_users SET password_hash = %s, updated_at = now() WHERE user_id = %s",
                        (new_hash, user["user_id"]),
                    )
                    # Other devices are logged out; this one stays
                    cursor.execute(
                        """
                        UPDATE user_sessions SET revoked_at = now(), updated_at = now()
                        WHERE user_id = %s AND revoked_at IS NULL AND refresh_token_hash <> %s
                        """,
                        (user["user_id"], keep),
                    )
        return {"message": "Password changed."}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


@app.post("/me/delete")
def delete_account(body: DeleteAccountBody, request: Request, response: Response):
    # Personal data is removed or anonymized; old orders and reviews stay (as "Deleted user")
    user = require_customer(request)
    uid, email = user["user_id"], user["email"].lower()
    fake = "deleted-%d@deleted.invalid" % uid
    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    if any(r["is_staff"] for r in get_user_roles(cursor, uid)):
                        raise HTTPException(status_code=400, detail="Staff accounts cannot be deleted here. Ask a Super Admin.")
                    check_current_password(cursor, uid, body.password)
                    mine = "(user_id = %s OR lower(contact_email) = %s)"
                    cursor.execute(
                        "UPDATE order_addresses SET recipient_name = 'Deleted user', phone_number = '-', line_1 = 'Deleted', "
                        "line_2 = NULL, postal_code = '-' WHERE order_id IN (SELECT order_id FROM orders WHERE " + mine + ")",
                        (uid, email),
                    )
                    cursor.execute("UPDATE orders SET contact_email = %s, user_id = NULL WHERE " + mine, (fake, uid, email))
                    cursor.execute(
                        "UPDATE checkout_sessions SET contact_email = %s, user_id = NULL, guest_shipping_address_json = NULL, "
                        "guest_billing_address_json = NULL WHERE " + mine,
                        (fake, uid, email),
                    )
                    cursor.execute("UPDATE promo_redemptions SET email = %s WHERE lower(email) = %s", (fake, email))
                    cursor.execute(
                        "UPDATE reviews SET reviewer_name = 'Deleted user', reviewer_email = %s, user_id = NULL "
                        "WHERE user_id = %s OR lower(reviewer_email) = %s",
                        (fake, uid, email),
                    )
                    cursor.execute("UPDATE carts SET user_id = NULL, cart_status = 'abandoned' WHERE user_id = %s", (uid,))
                    cursor.execute("DELETE FROM newsletter_subscribers WHERE lower(email) = %s", (email,))
                    cursor.execute("DELETE FROM contact_messages WHERE lower(email) = %s", (email,))
                    cursor.execute("DELETE FROM email_log WHERE lower(to_email) = %s", (email,))
                    cursor.execute("DELETE FROM password_resets WHERE user_id = %s", (uid,))
                    cursor.execute("DELETE FROM user_sessions WHERE user_id = %s", (uid,))
                    cursor.execute("DELETE FROM user_roles WHERE user_id = %s", (uid,))
                    cursor.execute(
                        "UPDATE app_users SET full_name = 'Deleted user', email = %s, password_hash = '!deleted', "
                        "phone_number = NULL, marketing_allowed = false, account_status = 'closed', "
                        "deleted_at = now(), updated_at = now() WHERE user_id = %s",
                        (fake, uid),
                    )
        response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=COOKIE_SECURE)
        return {"message": "Your account was deleted."}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


# ---------- Contact form, newsletter ----------

class ContactBody(BaseModel):
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    email: Email
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=3000)]


@app.post("/contact", status_code=201)
def send_contact_message(body: ContactBody, request: Request, background_tasks: BackgroundTasks):
    if rate_limited(("contact", client_ip(request) or "unknown")):
        raise HTTPException(status_code=429, detail="Too many messages. Please try again later.")
    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO contact_messages (full_name, email, message) VALUES (%s, %s, %s)",
                (body.full_name, body.email, body.message),
            )
        subject, html = mailer.contact_autoreply(body.full_name)
        background_tasks.add_task(mailer.send_email, body.email, subject, "contact_autoreply", html)
        return {"message": "Thanks, we will reply soon."}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


class NewsletterBody(BaseModel):
    email: Email


class UnsubscribeBody(BaseModel):
    token: str = Field(min_length=10, max_length=64)


@app.post("/newsletter")
def newsletter_subscribe(body: NewsletterBody, request: Request):
    if rate_limited(("newsletter", client_ip(request) or "unknown"), limit=10):
        raise HTTPException(status_code=429, detail="Too many tries. Please try again later.")
    try:
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO newsletter_subscribers (email, unsubscribe_token) VALUES (%s, %s)
                ON CONFLICT ((lower(email))) DO UPDATE SET
                    subscribed_at = CASE WHEN newsletter_subscribers.unsubscribed_at IS NULL
                                         THEN newsletter_subscribers.subscribed_at ELSE now() END,
                    unsubscribed_at = NULL
                """,
                (body.email, secrets.token_hex(24)),
            )
        return {"message": "Thanks for subscribing!"}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


@app.post("/newsletter/unsubscribe")
def newsletter_unsubscribe(body: UnsubscribeBody):
    try:
        with get_connection() as conn:
            row = conn.execute(
                "UPDATE newsletter_subscribers SET unsubscribed_at = COALESCE(unsubscribed_at, now()) "
                "WHERE unsubscribe_token = %s RETURNING subscriber_id",
                (body.token,),
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="This unsubscribe link is not valid.")
        return {"message": "You are unsubscribed."}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


@app.get("/admin/messages")
def admin_messages(request: Request, status: str = Query(default="", max_length=10), limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    require_permission(request, "support.manage")
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT status, COUNT(*) AS n FROM contact_messages GROUP BY status")
                counts = {r["status"]: r["n"] for r in cursor.fetchall()}
                cursor.execute(
                    "SELECT * FROM contact_messages WHERE (%s = '' OR status = %s) ORDER BY message_id DESC LIMIT %s OFFSET %s",
                    (status, status, limit, offset),
                )
                items = cursor.fetchall()
                return {"items": items, "total": sum(counts.values()) if not status else counts.get(status, 0), "counts": counts}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


class MessageStatusBody(BaseModel):
    status: Literal["read", "replied"]


@app.post("/admin/messages/{message_id}/status")
def set_message_status(message_id: int, body: MessageStatusBody, request: Request):
    admin = require_permission(request, "support.manage")
    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE contact_messages
                        SET status = %s, replied_at = CASE WHEN %s = 'replied' THEN now() ELSE replied_at END
                        WHERE message_id = %s RETURNING message_id
                        """,
                        (body.status, body.status, message_id),
                    )
                    if cursor.fetchone() is None:
                        raise HTTPException(status_code=404, detail="Message not found")
                    write_audit(cursor, request, admin, "message_" + body.status, message_id,
                                "Contact message " + str(message_id) + " marked " + body.status, None, {"status": body.status},
                                entity_type="contact_message")
        return {"ok": True}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


@app.get("/admin/newsletter")
def admin_newsletter(request: Request, limit: int = Query(50, ge=1, le=20000), offset: int = Query(0, ge=0)):
    require_permission(request, "support.manage")
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS n FROM newsletter_subscribers")
                total = cursor.fetchone()["n"]
                cursor.execute(
                    "SELECT email, subscribed_at, unsubscribed_at, unsubscribe_token FROM newsletter_subscribers "
                    "ORDER BY subscriber_id DESC LIMIT %s OFFSET %s",
                    (limit, offset),
                )
                items = [
                    dict(r, unsubscribe_url=mailer.SITE_URL + "/unsubscribe?token=" + r.pop("unsubscribe_token"))
                    for r in cursor.fetchall()
                ]
                return {"items": items, "total": total}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


# ---------- Return requests ----------

MAX_RETURN_PHOTO_BYTES = 5 * 1024 * 1024


@app.post("/orders/returns", status_code=201)
def create_return_request(
    request: Request,
    order_code: str = Form(max_length=40),
    email: str = Form(max_length=320),
    reason: Literal["misprint", "defect", "wrong_size", "other"] = Form(),
    items: str = Form(max_length=2000),  # JSON: [{"order_item_id": 1, "quantity": 1}]
    details: str = Form(default="", max_length=1000),
    photo: UploadFile | None = File(default=None),
):
    if rate_limited(("return", client_ip(request) or "unknown"), limit=10, seconds=3600):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    # The customer proves the order with its number + email (same as tracking)
    try:
        wanted = {int(x["order_item_id"]): int(x["quantity"]) for x in json.loads(items)}
    except (ValueError, TypeError, KeyError):
        raise HTTPException(status_code=400, detail="Please choose the items to return.")
    if not wanted:
        raise HTTPException(status_code=400, detail="Please choose the items to return.")

    photo_data, ext = None, None
    if photo is not None and photo.filename:
        photo_data = photo.file.read(MAX_RETURN_PHOTO_BYTES + 1)
        if len(photo_data) > MAX_RETURN_PHOTO_BYTES:
            raise HTTPException(status_code=400, detail="The photo is too large. The maximum size is 5 MB.")
        _, ext, _ = detect_image_type(photo_data)

    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        ORDER_SQL + " WHERE o.order_public_code = %s AND lower(o.contact_email) = lower(%s) FOR UPDATE OF o",
                        (order_code.strip().upper(), email.strip()),
                    )
                    order = cursor.fetchone()
                    if order is None:
                        raise HTTPException(status_code=404, detail="Order not found. Check the order number and email.")
                    info = build_order_response(cursor, order)
                    if not info["can_return"]:
                        raise HTTPException(
                            status_code=400,
                            detail="Returns are possible for delivered orders within %d days, one request per order." % RETURN_WINDOW_DAYS,
                        )
                    bought = {i["order_item_id"]: i["quantity"] for i in info["items"]}
                    chosen = []
                    for item_id, qty in wanted.items():
                        if item_id not in bought or qty < 1 or qty > bought[item_id]:
                            raise HTTPException(status_code=400, detail="Invalid item or quantity.")
                        chosen.append({"order_item_id": item_id, "quantity": qty})
                    photo_key = None
                    if photo_data is not None:
                        folder = os.path.join(MEDIA_DIR, "returns")
                        os.makedirs(folder, exist_ok=True)
                        name = uuid.uuid4().hex + "." + ext
                        with open(os.path.join(folder, name), "xb") as f:
                            f.write(photo_data)
                        photo_key = "returns/" + name
                    cursor.execute(
                        """
                        INSERT INTO return_requests (order_id, reason, details, items_json, photo_key)
                        VALUES (%s, %s, %s, %s, %s) RETURNING return_id
                        """,
                        (order["order_id"], reason, details.strip() or None, Jsonb(chosen), photo_key),
                    )
                    return {"return_id": cursor.fetchone()["return_id"], "status": "pending"}
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=400, detail="A return request already exists for this order.")
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


@app.get("/admin/returns")
def admin_returns(request: Request, status: str = Query(default="", max_length=10), limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    require_permission(request, "support.manage")
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT status, COUNT(*) AS n FROM return_requests GROUP BY status")
                counts = {r["status"]: r["n"] for r in cursor.fetchall()}
                cursor.execute(
                    """
                    SELECT r.return_id, r.order_id, r.reason, r.details, r.items_json, r.photo_key, r.status,
                           r.admin_note, r.created_at, r.decided_at, o.order_public_code, o.contact_email
                    FROM return_requests r JOIN orders o ON o.order_id = r.order_id
                    WHERE (%s = '' OR r.status = %s)
                    ORDER BY r.return_id DESC LIMIT %s OFFSET %s
                    """,
                    (status, status, limit, offset),
                )
                rows = cursor.fetchall()
                cursor.execute(
                    "SELECT order_item_id, item_title_snapshot FROM order_items WHERE order_id = ANY(%s)",
                    ([r["order_id"] for r in rows],),
                )
                titles = {r["order_item_id"]: r["item_title_snapshot"] for r in cursor.fetchall()}
                for r in rows:
                    r["items"] = [{"title": titles.get(x["order_item_id"], "Item"), "quantity": x["quantity"]} for x in r.pop("items_json")]
                    r["photo_url"] = "/media/" + r["photo_key"] if r["photo_key"] else None
                    del r["order_id"], r["photo_key"]
                return {"items": rows, "total": sum(counts.values()) if not status else counts.get(status, 0), "counts": counts}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


class ReturnDecisionBody(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)


@app.post("/admin/returns/{return_id}/decision")
def decide_return(return_id: int, body: ReturnDecisionBody, request: Request, background_tasks: BackgroundTasks):
    admin = require_permission(request, "support.manage")
    note = (body.note or "").strip() or None
    try:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT r.return_id, r.status, o.order_public_code, o.contact_email
                        FROM return_requests r JOIN orders o ON o.order_id = r.order_id
                        WHERE r.return_id = %s FOR UPDATE OF r
                        """,
                        (return_id,),
                    )
                    row = cursor.fetchone()
                    if row is None:
                        raise HTTPException(status_code=404, detail="Return request not found")
                    if row["status"] != "pending":
                        raise HTTPException(status_code=400, detail="This request was already decided.")
                    cursor.execute(
                        "UPDATE return_requests SET status = %s, admin_note = %s, decided_by = %s, decided_at = now() WHERE return_id = %s",
                        (body.decision, note, admin["user_id"], return_id),
                    )
                    write_audit(cursor, request, admin, "return_" + body.decision, return_id,
                                "Return " + str(return_id) + " for order " + row["order_public_code"] + " " + body.decision,
                                {"status": "pending"}, {"status": body.decision, "note": note}, entity_type="return")
                    subject, html = mailer.return_decision(row["order_public_code"], body.decision == "approved", note)
                    background_tasks.add_task(mailer.send_email, row["contact_email"], subject, "return_decision", html)
        return {"ok": True}
    except psycopg.Error as e:
        print("DATABASE ERROR:", repr(e))
        raise HTTPException(status_code=503, detail="Database connection or query failed")


# ---------- Fulfillment: print files, packing slips, bulk export ----------

def is_dark(hex_color):
    # Dark shirt colors use the "dark shirt version" of the artwork when there is one
    m = re.match(r"^#?([0-9a-fA-F]{6})$", hex_color or "")
    if not m:
        return False
    v = int(m.group(1), 16)
    return (0.299 * (v >> 16 & 255) + 0.587 * (v >> 8 & 255) + 0.114 * (v & 255)) / 255 < 0.45


def file_part(text):
    # Safe piece of a file name
    return re.sub(r"[^A-Za-z0-9]+", "-", text or "").strip("-") or "x"


def parse_codes(text):
    codes = list(dict.fromkeys(c.strip().upper() for c in text.split(",") if c.strip()))
    if not codes or len(codes) > 100:
        raise HTTPException(status_code=400, detail="Choose 1 to 100 orders.")
    return codes


def fulfillment_data(cursor, codes):
    # Orders with their shipping address and items (the artwork file to print for each), in the order of `codes`
    cursor.execute(
        """
        SELECT o.order_public_code, o.order_id, oi.order_item_id, oi.quantity,
               oi.item_title_snapshot AS title,
               oi.product_snapshot_json ->> 'product_name' AS product,
               oi.product_snapshot_json ->> 'color_name' AS color,
               oi.product_snapshot_json ->> 'size_code' AS size,
               pv.color_hex, af.storage_key AS art_key, df.storage_key AS dark_key,
               dps.scale_percent, dps.placement_y_percent AS offset_y
        FROM orders o
        JOIN order_items oi ON oi.order_id = o.order_id
        JOIN designs d ON d.design_id = oi.design_id
        JOIN files af ON af.file_id = d.artwork_file_id
        LEFT JOIN files df ON df.file_id = d.dark_artwork_file_id
        JOIN product_variants pv ON pv.product_variant_id = oi.product_variant_id
        LEFT JOIN design_product_settings dps ON dps.design_id = d.design_id AND dps.product_id = pv.product_id
        WHERE o.order_public_code = ANY(%s)
        ORDER BY o.order_id, oi.order_item_id
        """,
        (codes,),
    )
    orders = {}
    for r in cursor.fetchall():
        o = orders.setdefault(r["order_public_code"], {"code": r["order_public_code"], "order_id": r["order_id"], "items": [], "address": None})
        r["n"] = len(o["items"]) + 1
        r["art_key"] = r["dark_key"] if r["dark_key"] and is_dark(r["color_hex"]) else r["art_key"]
        o["items"].append(r)
    cursor.execute(
        """
        SELECT order_id, recipient_name, phone_number, line_1, line_2, city, state_region, postal_code, country_code
        FROM order_addresses WHERE address_type = 'shipping' AND order_id = ANY(%s)
        """,
        ([o["order_id"] for o in orders.values()],),
    )
    by_id = {a["order_id"]: a for a in cursor.fetchall()}
    for o in orders.values():
        o["address"] = by_id.get(o["order_id"])
    return [orders[c] for c in codes if c in orders]


def load_fulfillment(codes):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            orders = fulfillment_data(cursor, codes)
    if not orders:
        raise HTTPException(status_code=404, detail="Order not found")
    return orders


def address_lines(a):
    if not a:
        return []
    return [a["recipient_name"], a["line_1"], a["line_2"] or "",
            "%s, %s %s" % (a["city"], a["state_region"], a["postal_code"]), a["country_code"], a["phone_number"]]


def packing_slips_html(orders, base_url):
    # One printable page per order, no prices (use the browser's Print / Save as PDF)
    pages = ""
    for o in orders:
        rows = "".join(
            '<tr><td><img src="%s" alt=""></td><td>%s<br><small>%s</small></td><td>%s</td><td>%s</td><td class="q">%d</td></tr>'
            % (escape(base_url + "/media/" + i["art_key"], quote=True), escape(i["title"]), escape(i["product"] or ""),
               escape(i["color"] or "-"), escape(i["size"] or "-"), i["quantity"])
            for i in o["items"]
        )
        addr = "<br>".join(escape(x) for x in address_lines(o["address"]) if x)
        pages += (
            '<section class="page"><header><div class="logo">Print<span>Steez</span></div>'
            '<div class="code">Packing slip<br><b>%s</b></div></header>'
            '<h3>Ship to</h3><p class="addr">%s</p>'
            '<table><thead><tr><th></th><th>Item</th><th>Color</th><th>Size</th><th class="q">Qty</th></tr></thead><tbody>%s</tbody></table>'
            '<footer>Thank you for your order! Questions? Reply to your order email.</footer></section>'
            % (escape(o["code"]), addr, rows)
        )
    return (
        '<!doctype html><html><head><meta charset="utf-8"><title>Packing slips</title><style>'
        "body{font-family:Arial,Helvetica,sans-serif;color:#111;margin:0;background:#f3f4f6}"
        ".page{background:#fff;max-width:760px;margin:16px auto;padding:32px;page-break-after:always}"
        "header{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:3px solid #6937ed;padding-bottom:12px}"
        ".logo{font-size:28px;font-weight:700;color:#6937ed}.logo span{color:#F97316}.code{text-align:right}"
        ".addr{font-size:16px;line-height:1.5}table{width:100%;border-collapse:collapse;margin-top:16px}"
        "th,td{border-bottom:1px solid #ddd;padding:8px;text-align:left;vertical-align:middle}.q{text-align:center}"
        "td img{width:64px;height:64px;object-fit:contain;background:#eee;border-radius:6px}"
        "footer{margin-top:24px;font-size:12px;color:#666}.bar{max-width:760px;margin:12px auto;text-align:right}"
        "@media print{body{background:#fff}.page{margin:0;max-width:none}.bar{display:none}}"
        '</style></head><body><div class="bar"><button onclick="window.print()">Print / Save as PDF</button></div>'
        + pages + "</body></html>"
    )


def csv_safe(v):
    # Stop spreadsheet formulas in names and addresses
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


@app.get("/admin/orders/{order_public_code}/print-files")
def download_print_files(order_public_code: str, request: Request):
    require_permission(request, "orders.view")
    order = load_fulfillment([order_public_code.strip().upper()])[0]
    buf = io.BytesIO()
    missing = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for i in order["items"]:
            name = "_".join([order["code"], str(i["n"]), file_part(i["product"]), file_part(i["color"]), file_part(i["size"])])
            name += "." + i["art_key"].rsplit(".", 1)[-1]
            path = os.path.normpath(os.path.join(MEDIA_DIR, i["art_key"]))
            if path.startswith(MEDIA_DIR) and os.path.isfile(path):
                z.write(path, name)
            else:
                missing.append(name)
        if missing:
            z.writestr("MISSING.txt", "Artwork file not found for:\n" + "\n".join(missing))
    return Response(
        content=buf.getvalue(), media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="%s_print_files.zip"' % order["code"]},
    )


@app.get("/admin/orders/{order_public_code}/packing-slip")
def packing_slip(order_public_code: str, request: Request):
    require_permission(request, "orders.view")
    orders = load_fulfillment([order_public_code.strip().upper()])
    return Response(content=packing_slips_html(orders, str(request.base_url).rstrip("/")), media_type="text/html")


@app.get("/admin/fulfillment/packing-slips")
def bulk_packing_slips(request: Request, codes: str = Query(max_length=3000)):
    require_permission(request, "orders.view")
    orders = load_fulfillment(parse_codes(codes))
    return Response(content=packing_slips_html(orders, str(request.base_url).rstrip("/")), media_type="text/html")


@app.get("/admin/fulfillment/export.csv")
def bulk_export_csv(request: Request, codes: str = Query(max_length=3000)):
    require_permission(request, "orders.view")
    orders = load_fulfillment(parse_codes(codes))
    base = str(request.base_url).rstrip("/")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["order", "item", "product", "color", "size", "qty", "artwork_url", "scale_percent", "offset_y_percent", "ship_to"])
    for o in orders:
        ship_to = ", ".join(x for x in address_lines(o["address"]) if x)
        for i in o["items"]:
            w.writerow([
                o["code"], i["n"], csv_safe(i["product"]), csv_safe(i["color"]), csv_safe(i["size"]), i["quantity"],
                base + "/media/" + i["art_key"],
                "" if i["scale_percent"] is None else float(i["scale_percent"]),
                "" if i["offset_y"] is None else float(i["offset_y"]),
                csv_safe(ship_to),
            ])
    return Response(
        content=out.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="print_orders.csv"'},
    )


# ---------- Artwork check, dark shirt artwork, placement ----------

@app.post("/admin/designs/check-artwork")
def check_artwork_upload(request: Request, image: UploadFile = File(...)):
    # Used by the upload form to show the warnings before saving anything
    require_permission(request, "designs.manage")
    return {"warnings": check_artwork(read_image_upload(image))}


@app.post("/admin/designs/{code}/dark-image")
def upload_dark_image(code: uuid.UUID, request: Request, image: UploadFile = File(...)):
    saved_path = None
    committed = False
    try:
        admin = require_permission(request, "designs.manage")
        data = read_image_upload(image)
        mime, ext, _ = detect_image_type(data)
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    design = lock_design(cursor, code)
                    saved_path, storage_key = write_image_file(data, ext)
                    file_id = insert_file_row(cursor, admin, image.filename, storage_key, mime, len(data))
                    cursor.execute(
                        "UPDATE designs SET dark_artwork_file_id = %s, updated_at = now() WHERE design_id = %s",
                        (file_id, design["design_id"]),
                    )
                    write_audit(cursor, request, admin, "design_dark_image_set", design["design_id"],
                                "Set the dark shirt artwork of design " + str(code), {}, {"storage_key": storage_key},
                                entity_type="design")
                    result = build_admin_design(cursor, code)
        committed = True
        return result
    except psycopg.Error as e:
        raise db_error_503(e)
    finally:
        if saved_path and not committed and os.path.exists(saved_path):
            os.remove(saved_path)


@app.delete("/admin/designs/{code}/dark-image")
def remove_dark_image(code: uuid.UUID, request: Request):
    try:
        admin = require_permission(request, "designs.manage")
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    design = lock_design(cursor, code)
                    cursor.execute(
                        "UPDATE designs SET dark_artwork_file_id = NULL, updated_at = now() WHERE design_id = %s",
                        (design["design_id"],),
                    )
                    write_audit(cursor, request, admin, "design_dark_image_removed", design["design_id"],
                                "Removed the dark shirt artwork of design " + str(code), {}, {}, entity_type="design")
                    return build_admin_design(cursor, code)
    except psycopg.Error as e:
        raise db_error_503(e)


class PlacementBody(BaseModel):
    scale_percent: int = Field(ge=50, le=120)
    offset_y: int = Field(ge=-50, le=50)


@app.put("/admin/designs/{code}/products/{product_id}/placement")
def set_design_placement(code: uuid.UUID, product_id: int, body: PlacementBody, request: Request):
    try:
        admin = require_permission(request, "designs.manage")
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    design = lock_design(cursor, code)
                    cursor.execute(
                        """
                        UPDATE design_product_settings
                        SET scale_percent = %s, placement_y_percent = %s, updated_at = now()
                        WHERE design_id = %s AND product_id = %s AND is_enabled = true
                        RETURNING design_product_setting_id
                        """,
                        (body.scale_percent, body.offset_y, design["design_id"], product_id),
                    )
                    if cursor.fetchone() is None:
                        raise HTTPException(status_code=404, detail="This product is not enabled for the design.")
                    write_audit(cursor, request, admin, "design_placement_changed", design["design_id"],
                                "Placement of design " + str(code) + " on product " + str(product_id), {},
                                {"product_id": product_id, "scale_percent": body.scale_percent, "offset_y": body.offset_y},
                                entity_type="design")
                    return build_admin_design(cursor, code)
    except psycopg.Error as e:
        raise db_error_503(e)


# ---------- Roles, admin users, locations ----------

SUPER_ADMIN_ONLY = "Only a Super Admin can give or remove the admin role."
LAST_ADMIN = "There must always be at least one active Super Admin."
ROLES_SUPER_ONLY = "Only a Super Admin can create, edit or delete roles."
CANNOT_GIVE = "You can't give permissions you don't have."
SUPER_TARGET = "Only a Super Admin can change a Super Admin's account."
OWN_ROLES = "You can't change your own roles."
OWN_ROLES_REMOVE = "You can't remove your own roles."

PermissionCode = Annotated[str, StringConstraints(max_length=60)]
RoleCode = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,29}$")]
RoleName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class RoleCreateBody(BaseModel):
    role_code: RoleCode
    role_name: RoleName
    description: str | None = Field(default=None, max_length=250)
    permissions: list[PermissionCode] = Field(default_factory=list, max_length=50)


class RoleUpdateBody(BaseModel):
    role_name: RoleName
    description: str | None = Field(default=None, max_length=250)
    permissions: list[PermissionCode] = Field(default_factory=list, max_length=50)


class AdminUserCreateBody(BaseModel):
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    email: Email
    password: str = Field(min_length=12, max_length=128)  # temporary password
    roles: list[RoleCode] = Field(min_length=1, max_length=20)


class UserRolesBody(BaseModel):
    roles: list[RoleCode] = Field(max_length=20)


class CountrySettingBody(BaseModel):
    is_shipping_enabled: bool


def like_pattern(text):
    # "%text%" for ILIKE, with the user's % and _ treated as plain characters
    term = (text or "").strip()
    if not term:
        return None
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def require_super_admin_for_roles(admin):
    # Creating, editing and deleting roles is for Super Admins only
    if not admin["is_super_admin"]:
        raise HTTPException(status_code=403, detail=ROLES_SUPER_ONLY)


def check_can_give_roles(cursor, admin, role_codes):
    # A Super Admin may give any role; everyone else only roles whose permissions they have themselves
    if admin["is_super_admin"] or not role_codes:
        return
    cursor.execute(
        "SELECT DISTINCT permission_code FROM admin_role_permissions WHERE role_code = ANY(%s)",
        (role_codes,),
    )
    for row in cursor.fetchall():
        if row["permission_code"] not in admin["permissions"]:
            raise HTTPException(status_code=403, detail=CANNOT_GIVE)


def check_not_super_admin_target(cursor, admin, target_user_id):
    # Only a Super Admin may change the account of a Super Admin
    if not admin["is_super_admin"] and has_admin_role(cursor, target_user_id):
        raise HTTPException(status_code=403, detail=SUPER_TARGET)


def lock_admin_role(cursor):
    # Serialises changes that could remove the last Super Admin
    cursor.execute("SELECT role_code FROM admin_roles WHERE role_code = 'admin' FOR UPDATE")


def count_other_active_admins(cursor, user_id):
    # Active, non-deleted users with the admin role, not counting this user
    cursor.execute(
        """
        SELECT COUNT(DISTINCT u.user_id) AS n
        FROM user_roles ur
        JOIN app_users u ON u.user_id = ur.user_id
        WHERE ur.role_code = 'admin' AND ur.revoked_at IS NULL
          AND u.account_status = 'active' AND u.deleted_at IS NULL
          AND u.user_id <> %s
        """,
        (user_id,),
    )
    return cursor.fetchone()["n"]


def check_permission_codes(cursor, codes):
    # Every code must exist; returns the codes without duplicates
    codes = list(dict.fromkeys(codes))
    if codes:
        cursor.execute(
            "SELECT permission_code FROM admin_permissions WHERE permission_code = ANY(%s)",
            (codes,),
        )
        known = {row["permission_code"] for row in cursor.fetchall()}
        unknown = [code for code in codes if code not in known]
        if unknown:
            raise HTTPException(status_code=400, detail="Unknown permission: " + ", ".join(unknown))
    return codes


def check_staff_roles(cursor, role_codes):
    # Every role must exist and be a staff role; returns the codes without duplicates
    role_codes = list(dict.fromkeys(role_codes))
    if role_codes:
        cursor.execute(
            "SELECT role_code FROM admin_roles WHERE role_code = ANY(%s) AND is_staff = true",
            (role_codes,),
        )
        known = {row["role_code"] for row in cursor.fetchall()}
        unknown = [code for code in role_codes if code not in known]
        if unknown:
            raise HTTPException(status_code=400, detail="Unknown or non-staff role: " + ", ".join(unknown))
    return role_codes


def fetch_roles(cursor, role_code=None):
    # Roles except 'customer' with their permission codes and number of users holding them
    cursor.execute(
        """
        SELECT
            r.role_code,
            r.role_name,
            r.description,
            r.is_system,
            r.is_staff,
            CASE WHEN r.role_code = 'admin' THEN (
                    SELECT COALESCE(array_agg(p.permission_code ORDER BY p.sort_order, p.permission_code), '{}')
                    FROM admin_permissions p
                 ) ELSE (
                    SELECT COALESCE(array_agg(p.permission_code ORDER BY p.sort_order, p.permission_code), '{}')
                    FROM admin_role_permissions rp
                    JOIN admin_permissions p ON p.permission_code = rp.permission_code
                    WHERE rp.role_code = r.role_code
                 ) END AS permissions,
            (
                SELECT COUNT(DISTINCT ur.user_id)::int
                FROM user_roles ur
                WHERE ur.role_code = r.role_code AND ur.revoked_at IS NULL
            ) AS user_count
        FROM admin_roles r
        WHERE r.role_code <> 'customer'
          AND (%s::text IS NULL OR r.role_code = %s)
        ORDER BY r.is_system DESC, r.role_name
        """,
        (role_code, role_code),
    )
    return cursor.fetchall()


def fetch_users(cursor, search=None, user_id=None, staff_only=True):
    # Users (staff only, or any) with their active staff roles
    pattern = like_pattern(search)
    cursor.execute(
        """
        SELECT
            u.user_id,
            u.full_name,
            u.email,
            u.account_status,
            u.last_login_at,
            COALESCE((
                SELECT json_agg(json_build_object('role_code', r.role_code, 'role_name', r.role_name)
                                ORDER BY r.role_name)
                FROM user_roles ur
                JOIN admin_roles r ON r.role_code = ur.role_code
                WHERE ur.user_id = u.user_id AND ur.revoked_at IS NULL AND r.is_staff = true
            ), '[]'::json) AS roles
        FROM app_users u
        WHERE u.deleted_at IS NULL
          AND (%s = false OR EXISTS (
                SELECT 1
                FROM user_roles ur
                JOIN admin_roles r ON r.role_code = ur.role_code
                WHERE ur.user_id = u.user_id AND ur.revoked_at IS NULL AND r.is_staff = true
          ))
          AND (%s::text IS NULL OR u.full_name ILIKE %s OR u.email ILIKE %s)
          AND (%s::bigint IS NULL OR u.user_id = %s)
        ORDER BY u.full_name, u.user_id
        """,
        (staff_only, pattern, pattern, pattern, user_id, user_id),
    )
    return cursor.fetchall()


def db_error_503(e):
    print("DATABASE ERROR:", repr(e))
    return HTTPException(status_code=503, detail="Database connection or query failed")


@app.get("/admin/permissions")
def get_admin_permissions(request: Request):
    try:
        require_permission(request, "users.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT permission_code, module, action, label
                    FROM admin_permissions
                    ORDER BY sort_order, permission_code
                    """
                )
                # Grouped by module; modules keep the order of their first permission
                groups = {}
                for row in cursor.fetchall():
                    groups.setdefault(row["module"], []).append(
                        {"permission_code": row["permission_code"], "action": row["action"], "label": row["label"]}
                    )
                return [{"module": module, "permissions": items} for module, items in groups.items()]

    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/admin/roles")
def get_admin_roles(request: Request):
    try:
        require_permission(request, "users.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                return fetch_roles(cursor)

    except psycopg.Error as e:
        raise db_error_503(e)


@app.post("/admin/roles")
def create_role(body: RoleCreateBody, request: Request):
    try:
        admin = require_permission(request, "users.manage")
        require_super_admin_for_roles(admin)

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: the code must be new and every permission must exist
                    cursor.execute("SELECT 1 FROM admin_roles WHERE role_code = %s", (body.role_code,))
                    if cursor.fetchone() is not None:
                        raise HTTPException(status_code=409, detail="This role code already exists.")
                    codes = check_permission_codes(cursor, body.permissions)

                    # Step 2: save the role (custom roles are staff roles) and its permissions
                    cursor.execute(
                        """
                        INSERT INTO admin_roles (role_code, role_name, description, is_system, is_staff)
                        VALUES (%s, %s, %s, false, true)
                        """,
                        (body.role_code, body.role_name, (body.description or "").strip() or None),
                    )
                    for code in codes:
                        cursor.execute(
                            "INSERT INTO admin_role_permissions (role_code, permission_code) VALUES (%s, %s)",
                            (body.role_code, code),
                        )

                    # Step 3: audit log (roles have a text key, so entity_id is 0 and the code is in the data)
                    role = fetch_roles(cursor, body.role_code)[0]
                    write_audit(
                        cursor, request, admin, "role_created", 0,
                        "Created role " + body.role_code,
                        {}, {"role_code": body.role_code, "role_name": role["role_name"],
                             "description": role["description"], "permissions": codes},
                        entity_type="role",
                    )
                    return role

    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="This role code already exists.")

    except psycopg.Error as e:
        raise db_error_503(e)


@app.put("/admin/roles/{role_code}")
def update_role(role_code: str, body: RoleUpdateBody, request: Request):
    try:
        admin = require_permission(request, "users.manage")
        require_super_admin_for_roles(admin)

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: the role must exist and must not be a system role
                    cursor.execute(
                        "SELECT is_system FROM admin_roles WHERE role_code = %s FOR UPDATE",
                        (role_code,),
                    )
                    role = cursor.fetchone()
                    if role is None:
                        raise HTTPException(status_code=404, detail="Role not found")
                    if role["is_system"]:
                        raise HTTPException(status_code=400, detail="System roles cannot be edited.")

                    codes = check_permission_codes(cursor, body.permissions)
                    before = fetch_roles(cursor, role_code)[0]

                    # Step 2: new name and description, then replace the permission rows
                    cursor.execute(
                        """
                        UPDATE admin_roles
                        SET role_name = %s, description = %s, updated_at = now()
                        WHERE role_code = %s
                        """,
                        (body.role_name, (body.description or "").strip() or None, role_code),
                    )
                    cursor.execute("DELETE FROM admin_role_permissions WHERE role_code = %s", (role_code,))
                    for code in codes:
                        cursor.execute(
                            "INSERT INTO admin_role_permissions (role_code, permission_code) VALUES (%s, %s)",
                            (role_code, code),
                        )

                    # Step 3: audit log
                    after = fetch_roles(cursor, role_code)[0]
                    write_audit(
                        cursor, request, admin, "role_updated", 0,
                        "Updated role " + role_code,
                        {"role_code": role_code, "role_name": before["role_name"],
                         "description": before["description"], "permissions": before["permissions"]},
                        {"role_code": role_code, "role_name": after["role_name"],
                         "description": after["description"], "permissions": after["permissions"]},
                        entity_type="role",
                    )
                    return after

    except psycopg.Error as e:
        raise db_error_503(e)


@app.delete("/admin/roles/{role_code}")
def delete_role(role_code: str, request: Request):
    try:
        admin = require_permission(request, "users.manage")
        require_super_admin_for_roles(admin)

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: the role must exist and must not be a system role
                    cursor.execute(
                        "SELECT is_system FROM admin_roles WHERE role_code = %s FOR UPDATE",
                        (role_code,),
                    )
                    role = cursor.fetchone()
                    if role is None:
                        raise HTTPException(status_code=404, detail="Role not found")
                    if role["is_system"]:
                        raise HTTPException(status_code=400, detail="System roles cannot be deleted.")

                    # Step 2: nobody may still have it
                    before = fetch_roles(cursor, role_code)[0]
                    if before["user_count"] > 0:
                        n = before["user_count"]
                        raise HTTPException(
                            status_code=400,
                            detail="Role is still assigned to " + str(n) + (" user" if n == 1 else " users"),
                        )

                    # Step 3: remove the old (revoked) assignments, then the role; its permission rows cascade
                    cursor.execute("DELETE FROM user_roles WHERE role_code = %s", (role_code,))
                    cursor.execute("DELETE FROM admin_roles WHERE role_code = %s", (role_code,))

                    # Step 4: audit log
                    write_audit(
                        cursor, request, admin, "role_deleted", 0,
                        "Deleted role " + role_code,
                        {"role_code": role_code, "role_name": before["role_name"],
                         "description": before["description"], "permissions": before["permissions"]},
                        {},
                        entity_type="role",
                    )
                    return {"message": "Role deleted"}

    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/admin/users")
def get_admin_users(request: Request, search: str | None = Query(default=None, max_length=100)):
    try:
        require_permission(request, "users.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                return fetch_users(cursor, search=search)

    except psycopg.Error as e:
        raise db_error_503(e)


@app.post("/admin/users")
def create_admin_user(body: AdminUserCreateBody, request: Request):
    # Hash first (CPU work), before opening the database transaction
    password_hash = hash_password(body.password)

    try:
        admin = require_permission(request, "users.manage")

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: only a Super Admin can create another Super Admin
                    role_codes = check_staff_roles(cursor, body.roles)
                    if "admin" in role_codes and not admin["is_super_admin"]:
                        raise HTTPException(status_code=400, detail=SUPER_ADMIN_ONLY)
                    # Everyone else may only give permissions they have themselves
                    check_can_give_roles(cursor, admin, role_codes)

                    # Step 2: the email must be new
                    cursor.execute("SELECT 1 FROM app_users WHERE lower(email) = %s", (body.email,))
                    if cursor.fetchone() is not None:
                        raise HTTPException(status_code=409, detail="This email is already registered.")

                    # Step 3: active user with the chosen roles
                    cursor.execute(
                        """
                        INSERT INTO app_users (full_name, email, password_hash, account_status)
                        VALUES (%s, %s, %s, 'active')
                        RETURNING user_id
                        """,
                        (body.full_name, body.email, password_hash),
                    )
                    user_id = cursor.fetchone()["user_id"]
                    for code in role_codes:
                        cursor.execute(
                            "INSERT INTO user_roles (user_id, role_code, assigned_by_user_id) VALUES (%s, %s, %s)",
                            (user_id, code, admin["user_id"]),
                        )

                    # Step 4: audit log (never the password)
                    write_audit(
                        cursor, request, admin, "admin_user_created", user_id,
                        "Created admin user " + body.email,
                        {}, {"email": body.email, "full_name": body.full_name, "roles": role_codes},
                        entity_type="user",
                    )
                    return fetch_users(cursor, user_id=user_id, staff_only=False)[0]

    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="This email is already registered.")

    except psycopg.Error as e:
        raise db_error_503(e)


@app.put("/admin/users/{user_id}/roles")
def set_user_roles(user_id: int, body: UserRolesBody, request: Request):
    try:
        admin = require_permission(request, "users.manage")

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    lock_admin_role(cursor)

                    # Step 1: the user must exist
                    cursor.execute(
                        "SELECT user_id, account_status FROM app_users WHERE user_id = %s AND deleted_at IS NULL FOR UPDATE",
                        (user_id,),
                    )
                    target = cursor.fetchone()
                    if target is None:
                        raise HTTPException(status_code=404, detail="User not found")

                    # Only a Super Admin may change a Super Admin
                    check_not_super_admin_target(cursor, admin, user_id)

                    # Step 2: work out what changes (only staff roles are managed here)
                    wanted = check_staff_roles(cursor, body.roles)
                    cursor.execute(
                        """
                        SELECT ur.role_code
                        FROM user_roles ur
                        JOIN admin_roles r ON r.role_code = ur.role_code
                        WHERE ur.user_id = %s AND ur.revoked_at IS NULL AND r.is_staff = true
                        """,
                        (user_id,),
                    )
                    current = [row["role_code"] for row in cursor.fetchall()]
                    to_add = [code for code in wanted if code not in current]
                    to_remove = [code for code in current if code not in wanted]

                    # Step 3: safety rules
                    # Nobody changes their own roles; a Super Admin may only add roles to themselves
                    if user_id == admin["user_id"] and (to_add or to_remove):
                        if "admin" in to_remove:
                            raise HTTPException(status_code=400, detail="You cannot remove your own admin role.")
                        if not admin["is_super_admin"]:
                            raise HTTPException(status_code=403, detail=OWN_ROLES)
                        if to_remove:
                            raise HTTPException(status_code=403, detail=OWN_ROLES_REMOVE)
                    if ("admin" in to_add or "admin" in to_remove) and not admin["is_super_admin"]:
                        raise HTTPException(status_code=400, detail=SUPER_ADMIN_ONLY)
                    if "admin" in to_remove:
                        if target["account_status"] == "active" and count_other_active_admins(cursor, user_id) == 0:
                            raise HTTPException(status_code=400, detail=LAST_ADMIN)
                    # Everyone else may only give roles whose permissions they have themselves
                    check_can_give_roles(cursor, admin, to_add)

                    # Step 4: revoke removed roles, add new ones
                    if to_remove:
                        cursor.execute(
                            """
                            UPDATE user_roles
                            SET revoked_at = now()
                            WHERE user_id = %s AND role_code = ANY(%s) AND revoked_at IS NULL
                            """,
                            (user_id, to_remove),
                        )
                    for code in to_add:
                        cursor.execute(
                            "INSERT INTO user_roles (user_id, role_code, assigned_by_user_id) VALUES (%s, %s, %s)",
                            (user_id, code, admin["user_id"]),
                        )

                    # Step 5: audit log (only when something actually changed)
                    if to_add or to_remove:
                        write_audit(
                            cursor, request, admin, "user_roles_changed", user_id,
                            "Changed roles of user " + str(user_id),
                            {"roles": current}, {"roles": wanted},
                            entity_type="user",
                        )
                    return fetch_users(cursor, user_id=user_id, staff_only=False)[0]

    except psycopg.Error as e:
        raise db_error_503(e)


def change_account_status(request, user_id, disable):
    # Shared by /disable and /enable
    try:
        admin = require_permission(request, "users.manage")

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    lock_admin_role(cursor)

                    # Step 1: the user must exist
                    cursor.execute(
                        "SELECT user_id, account_status FROM app_users WHERE user_id = %s AND deleted_at IS NULL FOR UPDATE",
                        (user_id,),
                    )
                    target = cursor.fetchone()
                    if target is None:
                        raise HTTPException(status_code=404, detail="User not found")
                    old_status = target["account_status"]

                    # Only a Super Admin may disable or enable a Super Admin
                    check_not_super_admin_target(cursor, admin, user_id)

                    if disable:
                        # Step 2: safety rules
                        if user_id == admin["user_id"]:
                            raise HTTPException(status_code=400, detail="You cannot disable your own account.")
                        if old_status == "closed":
                            raise HTTPException(status_code=400, detail="A closed account cannot be disabled.")
                        if (old_status == "active" and has_admin_role(cursor, user_id)
                                and count_other_active_admins(cursor, user_id) == 0):
                            raise HTTPException(status_code=400, detail=LAST_ADMIN)
                        new_status = "suspended"

                        # Step 3: log them out everywhere
                        cursor.execute(
                            """
                            UPDATE user_sessions
                            SET revoked_at = now(), updated_at = now()
                            WHERE user_id = %s AND revoked_at IS NULL
                            """,
                            (user_id,),
                        )
                    else:
                        if old_status not in ("suspended", "disabled"):
                            raise HTTPException(
                                status_code=400,
                                detail="Account status is " + old_status + ", so it cannot be enabled.",
                            )
                        new_status = "active"

                    # Step 4: save the status and write the audit log
                    cursor.execute(
                        "UPDATE app_users SET account_status = %s, updated_at = now() WHERE user_id = %s",
                        (new_status, user_id),
                    )
                    write_audit(
                        cursor, request, admin, "user_disabled" if disable else "user_enabled", user_id,
                        ("Disabled" if disable else "Enabled") + " user " + str(user_id),
                        {"account_status": old_status}, {"account_status": new_status},
                        entity_type="user",
                    )
                    return fetch_users(cursor, user_id=user_id, staff_only=False)[0]

    except psycopg.Error as e:
        raise db_error_503(e)


@app.post("/admin/users/{user_id}/disable")
def disable_user(user_id: int, request: Request):
    return change_account_status(request, user_id, True)


@app.post("/admin/users/{user_id}/enable")
def enable_user(user_id: int, request: Request):
    return change_account_status(request, user_id, False)


# ---------- Locations ----------

def clean_country_code(code):
    # "us" -> "US"; anything that is not 2 letters can never match a country
    code = code.strip().upper()
    return code if len(code) == 2 else None


@app.get("/locations/countries")
def get_countries():
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT country_code AS code, country_name AS name, phone_code
                    FROM countries
                    WHERE is_shipping_enabled = true
                    ORDER BY display_order, country_name
                    """
                )
                return cursor.fetchall()

    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/locations/countries/{code}/states")
def get_country_states(code: str):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # The country must be one we ship to
                cursor.execute(
                    "SELECT 1 FROM countries WHERE country_code = %s AND is_shipping_enabled = true",
                    (clean_country_code(code),),
                )
                if cursor.fetchone() is None:
                    raise HTTPException(status_code=404, detail="Country not found")

                cursor.execute(
                    """
                    SELECT state_id, state_code, state_name
                    FROM states
                    WHERE country_code = %s AND is_active = true
                    ORDER BY state_name
                    """,
                    (clean_country_code(code),),
                )
                return cursor.fetchall()

    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/locations/states/{state_id}/cities")
def get_state_cities(state_id: int):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # The state must be active and in a country we ship to
                cursor.execute(
                    """
                    SELECT 1
                    FROM states s
                    JOIN countries c ON c.country_code = s.country_code
                    WHERE s.state_id = %s AND s.is_active = true AND c.is_shipping_enabled = true
                    """,
                    (state_id,),
                )
                if cursor.fetchone() is None:
                    raise HTTPException(status_code=404, detail="State not found")

                cursor.execute(
                    """
                    SELECT city_id, city_name
                    FROM cities
                    WHERE state_id = %s AND is_active = true
                    ORDER BY lower(city_name), city_id
                    """,
                    (state_id,),
                )
                return cursor.fetchall()

    except psycopg.Error as e:
        raise db_error_503(e)


def fetch_country_settings(cursor, country_code=None):
    # All countries (or one) with the number of active states loaded for them
    cursor.execute(
        """
        SELECT
            c.country_code AS code,
            c.country_name AS name,
            c.phone_code,
            c.is_shipping_enabled,
            c.display_order,
            (SELECT COUNT(*)::int FROM states s WHERE s.country_code = c.country_code AND s.is_active = true) AS states_count
        FROM countries c
        WHERE (%s::text IS NULL OR c.country_code = %s)
        ORDER BY c.display_order, c.country_name
        """,
        (country_code, country_code),
    )
    return cursor.fetchall()


@app.get("/admin/settings/countries")
def get_country_settings(request: Request):
    try:
        require_permission(request, "settings.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                return fetch_country_settings(cursor)

    except psycopg.Error as e:
        raise db_error_503(e)


@app.put("/admin/settings/countries/{code}")
def set_country_shipping(code: str, body: CountrySettingBody, request: Request):
    try:
        admin = require_permission(request, "settings.manage")

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 1: the country must exist
                    country_code = clean_country_code(code)
                    cursor.execute(
                        "SELECT is_shipping_enabled FROM countries WHERE country_code = %s FOR UPDATE",
                        (country_code,),
                    )
                    country = cursor.fetchone()
                    if country is None:
                        raise HTTPException(status_code=404, detail="Country not found")

                    # Step 2: a country without states cannot take orders
                    if body.is_shipping_enabled and fetch_country_settings(cursor, country_code)[0]["states_count"] == 0:
                        raise HTTPException(
                            status_code=400,
                            detail="Load states and cities for this country first",
                        )

                    # Step 3: save and write the audit log (entity_id 0, the code is in the data)
                    cursor.execute(
                        "UPDATE countries SET is_shipping_enabled = %s WHERE country_code = %s",
                        (body.is_shipping_enabled, country_code),
                    )
                    write_audit(
                        cursor, request, admin, "country_shipping_changed", 0,
                        ("Enabled" if body.is_shipping_enabled else "Disabled") + " shipping to " + country_code,
                        {"country_code": country_code, "is_shipping_enabled": country["is_shipping_enabled"]},
                        {"country_code": country_code, "is_shipping_enabled": body.is_shipping_enabled},
                        entity_type="country",
                    )
                    return fetch_country_settings(cursor, country_code)[0]

    except psycopg.Error as e:
        raise db_error_503(e)


def validate_shipping_address(cursor, address):
    # Checks the address against the location tables and replaces state/city with the proper names
    country_code = address["country_code"]

    cursor.execute(
        "SELECT country_name FROM countries WHERE country_code = %s AND is_shipping_enabled = true",
        (country_code,),
    )
    country = cursor.fetchone()
    if country is None:
        raise HTTPException(status_code=400, detail="Sorry, we do not ship to that country yet.")

    if not address["phone"].strip():
        raise HTTPException(status_code=400, detail="Please enter a phone number.")

    # State: matches the state code or the state name, ignoring case
    cursor.execute(
        """
        SELECT state_id, state_name
        FROM states
        WHERE country_code = %s AND is_active = true
          AND (lower(state_code) = lower(%s) OR lower(state_name) = lower(%s))
        ORDER BY state_id
        LIMIT 1
        """,
        (country_code, address["state_region"].strip(), address["state_region"].strip()),
    )
    state = cursor.fetchone()
    if state is None:
        raise HTTPException(
            status_code=400,
            detail="Please choose a valid state for " + country["country_name"] + ".",
        )

    # City: must exist in that state, ignoring case
    cursor.execute(
        """
        SELECT city_name
        FROM cities
        WHERE state_id = %s AND is_active = true AND lower(city_name) = lower(%s)
        LIMIT 1
        """,
        (state["state_id"], address["city"].strip()),
    )
    city = cursor.fetchone()
    if city is None:
        raise HTTPException(
            status_code=400,
            detail="Please choose a valid city for " + state["state_name"] + ".",
        )

    # US ZIP code format
    if country_code == "US" and not re.match(r"^\d{5}(-\d{4})?$", address["postal_code"].strip()):
        raise HTTPException(status_code=400, detail="Please enter a valid US ZIP code (12345 or 12345-6789).")

    # Save the proper names
    address["state_region"] = state["state_name"]
    address["city"] = city["city_name"]
    address["phone"] = address["phone"].strip()
    address["postal_code"] = address["postal_code"].strip()


# ---------- Admin: design management ----------

MAX_IMAGE_BYTES = 30 * 1024 * 1024  # hard limit; check_artwork() warns above 15 MB
DESIGN_SORT_STATUSES = ["draft", "published", "hidden", "reported", "removed", "archived"]

# Allowed status moves: current status -> statuses it may move to
DESIGN_STATUS_MOVES = {
    "draft": ["published", "archived"],
    "published": ["hidden", "archived"],
    "hidden": ["published", "archived"],
    "reported": ["archived"],
    "removed": ["archived"],
}


class DesignPatchBody(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] | None = None
    description: str | None = Field(default=None, max_length=2000)  # null clears it
    category_id: int | None = None
    tags: list[str] | None = Field(default=None, max_length=100)
    product_ids: list[int] | None = Field(default=None, max_length=100)


class DesignStatusBody(BaseModel):
    status: Literal["draft", "published", "hidden", "archived"]


class BulkDesignStatusBody(BaseModel):
    codes: list[uuid.UUID] = Field(min_length=1, max_length=100)
    status: Literal["draft", "published", "hidden", "archived"]


def read_image_upload(image):
    # Reads the upload (never more than the limit + 1 byte) and checks the size
    data = image.file.read(MAX_IMAGE_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="The image file is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="The image is too large. The maximum size is 30 MB.")
    return data


def detect_image_type(data):
    # The type comes from the first bytes of the file, never from its name or the browser's content type
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png", "transparent"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg", "light"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp", "light"
    raise HTTPException(status_code=400, detail="Only PNG, JPEG or WEBP images are allowed.")


def write_image_file(data, ext):
    # Saves to media/designs/own/<random uuid>.<ext>; the uploaded file name is never used in the path
    folder = os.path.join(MEDIA_DIR, "designs", "own")
    os.makedirs(folder, exist_ok=True)
    name = uuid.uuid4().hex + "." + ext
    path = os.path.join(folder, name)
    with open(path, "xb") as f:  # "x" = fail instead of overwriting
        f.write(data)
    return path, "designs/own/" + name


def require_artwork_ok(data, allow_warnings):
    # Quality warnings (no transparency, narrow, large) stop the upload unless "Upload anyway" was ticked
    warnings = check_artwork(data)
    if warnings and not allow_warnings:
        raise HTTPException(status_code=400, detail="Artwork warnings: " + " ".join(warnings) + " Tick \"Upload anyway\" to continue.")


def safe_original_name(filename, ext):
    # Only kept as information in the files table
    name = os.path.basename((filename or "").replace("\\", "/"))
    name = "".join(ch for ch in name if ch.isprintable()).strip()[:255]
    return name or "upload." + ext


def normalize_tags(items):
    # Trimmed, lower-cased, no duplicates; at most 15 tags of at most 40 characters
    tags = []
    for item in items:
        tag = " ".join(item.split()).lower()
        if tag and tag not in tags:
            tags.append(tag)
    if len(tags) > 15:
        raise HTTPException(status_code=400, detail="A design can have at most 15 tags.")
    for tag in tags:
        if len(tag) > 40:
            raise HTTPException(status_code=400, detail="Each tag can have at most 40 characters.")
    return tags


def parse_id_list(text):
    # "1, 2,3" -> [1, 2, 3]
    ids = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit() or len(part) > 12:
            raise HTTPException(status_code=400, detail="product_ids must be numbers separated by commas.")
        if int(part) not in ids:
            ids.append(int(part))
    return ids


def check_active_products(cursor, product_ids):
    # Every product must exist and be active
    if product_ids:
        cursor.execute(
            "SELECT product_id FROM products WHERE product_id = ANY(%s) AND product_status = 'active'",
            (product_ids,),
        )
        known = {row["product_id"] for row in cursor.fetchall()}
        unknown = [str(pid) for pid in product_ids if pid not in known]
        if unknown:
            raise HTTPException(status_code=400, detail="Unknown or inactive product: " + ", ".join(unknown))
    return product_ids


def all_active_product_ids(cursor):
    cursor.execute("SELECT product_id FROM products WHERE product_status = 'active' ORDER BY product_id")
    return [row["product_id"] for row in cursor.fetchall()]


def check_category_exists(cursor, category_id):
    cursor.execute("SELECT 1 FROM categories WHERE category_id = %s", (category_id,))
    if cursor.fetchone() is None:
        raise HTTPException(status_code=400, detail="Category not found.")


def front_print_area_id(cursor, product_id):
    # The product's 'front' print area; created when missing (same values as import_teepublic.py)
    cursor.execute(
        "SELECT print_area_id FROM product_print_areas WHERE product_id = %s AND area_code = 'front'",
        (product_id,),
    )
    row = cursor.fetchone()
    if row is not None:
        return row["print_area_id"]
    cursor.execute(
        """
        INSERT INTO product_print_areas
            (product_id, area_code, area_name, max_width_in, max_height_in, preview_x_percent, preview_y_percent)
        VALUES (%s, 'front', 'Front', 12, 16, 50, 40)
        RETURNING print_area_id
        """,
        (product_id,),
    )
    return cursor.fetchone()["print_area_id"]


def set_design_products(cursor, design_id, product_ids):
    # Exactly these products are enabled; the others are disabled, never deleted
    for product_id in product_ids:
        cursor.execute(
            """
            UPDATE design_product_settings
            SET is_enabled = true, updated_at = now()
            WHERE design_id = %s AND product_id = %s
            RETURNING design_product_setting_id
            """,
            (design_id, product_id),
        )
        if cursor.fetchone() is None:
            cursor.execute(
                """
                INSERT INTO design_product_settings
                    (design_id, product_id, print_area_id, is_enabled,
                     placement_x_percent, placement_y_percent, scale_percent, mockup_status)
                VALUES (%s, %s, %s, true, 50, 0, 80, 'pending')
                """,
                (design_id, product_id, front_print_area_id(cursor, product_id)),
            )
    cursor.execute(
        """
        UPDATE design_product_settings
        SET is_enabled = false, updated_at = now()
        WHERE design_id = %s AND is_enabled = true AND NOT (product_id = ANY(%s))
        """,
        (design_id, product_ids),
    )


def set_design_tags(cursor, design_id, tag_names):
    # Exactly these tags are linked; missing tags are created; usage_count is kept up to date
    wanted_ids = []
    for name in tag_names:
        cursor.execute("SELECT tag_id FROM tags WHERE lower(tag_name) = %s", (name,))
        row = cursor.fetchone()
        if row is None:
            cursor.execute("INSERT INTO tags (tag_name) VALUES (%s) RETURNING tag_id", (name,))
            row = cursor.fetchone()
        wanted_ids.append(row["tag_id"])

    cursor.execute("SELECT tag_id FROM design_tags WHERE design_id = %s", (design_id,))
    current_ids = [row["tag_id"] for row in cursor.fetchall()]

    for tag_id in current_ids:
        if tag_id not in wanted_ids:
            cursor.execute("DELETE FROM design_tags WHERE design_id = %s AND tag_id = %s", (design_id, tag_id))
            cursor.execute(
                "UPDATE tags SET usage_count = GREATEST(usage_count - 1, 0), updated_at = now() WHERE tag_id = %s",
                (tag_id,),
            )
    for tag_id in wanted_ids:
        if tag_id not in current_ids:
            cursor.execute(
                "INSERT INTO design_tags (design_id, tag_id, tag_source) VALUES (%s, %s, 'manual')",
                (design_id, tag_id),
            )
            cursor.execute(
                "UPDATE tags SET usage_count = usage_count + 1, updated_at = now() WHERE tag_id = %s",
                (tag_id,),
            )


def lock_design(cursor, code):
    # The design (not soft-deleted), locked until the transaction ends
    cursor.execute(
        """
        SELECT design_id, public_design_code, title, description, category_id, design_status,
               artwork_file_id, fingerprint_method, fingerprint_value
        FROM designs
        WHERE public_design_code = %s AND deleted_at IS NULL
        FOR UPDATE
        """,
        (code,),
    )
    design = cursor.fetchone()
    if design is None:
        raise HTTPException(status_code=404, detail="Design not found")
    return design


def check_not_duplicate_image(cursor, digest):
    cursor.execute("SELECT title FROM designs WHERE fingerprint_value = %s", (digest,))
    row = cursor.fetchone()
    if row is not None:
        raise HTTPException(
            status_code=409,
            detail="This image is already uploaded as design " + row["title"],
        )


def insert_file_row(cursor, admin, filename, storage_key, mime, size):
    cursor.execute(
        """
        INSERT INTO files (uploaded_by_user_id, file_kind, original_name, storage_key, mime_type, file_size_bytes)
        VALUES (%s, 'artwork', %s, %s, %s, %s)
        RETURNING file_id
        """,
        (admin["user_id"], safe_original_name(filename, storage_key.rsplit(".", 1)[-1]), storage_key, mime, size),
    )
    return cursor.fetchone()["file_id"]


def design_snapshot(cursor, design_id):
    # What the audit log stores about a design's editable data
    cursor.execute("SELECT title, description, category_id FROM designs WHERE design_id = %s", (design_id,))
    snapshot = dict(cursor.fetchone())
    cursor.execute(
        """
        SELECT t.tag_name FROM design_tags dt JOIN tags t ON t.tag_id = dt.tag_id
        WHERE dt.design_id = %s ORDER BY t.tag_name
        """,
        (design_id,),
    )
    snapshot["tags"] = [row["tag_name"] for row in cursor.fetchall()]
    cursor.execute(
        """
        SELECT s.product_id FROM design_product_settings s
        JOIN products p ON p.product_id = s.product_id
        WHERE s.design_id = %s AND s.is_enabled = true AND p.product_status = 'active'
        ORDER BY s.product_id
        """,
        (design_id,),
    )
    snapshot["product_ids"] = [row["product_id"] for row in cursor.fetchall()]
    return snapshot


def build_admin_design(cursor, code):
    cursor.execute(
        """
        SELECT
            d.design_id, d.public_design_code, d.title, d.description, d.content_rating,
            d.background_type, d.primary_color_hex, d.rights_status, d.design_status,
            d.source_platform, d.source_reference, d.fingerprint_method, d.fingerprint_value,
            d.first_published_at, d.last_published_at, d.created_at, d.updated_at,
            d.art_tone, d.art_tone_override,
            c.category_id, c.category_name, pc.category_id AS parent_id, pc.category_name AS parent_name,
            pf.storage_key AS preview_key, df.storage_key AS dark_key,
            af.storage_key AS artwork_key, af.mime_type, af.file_size_bytes, af.original_name,
            u.full_name AS uploaded_by
        FROM designs d
        LEFT JOIN categories c ON c.category_id = d.category_id
        LEFT JOIN categories pc ON pc.category_id = c.parent_category_id
        LEFT JOIN files pf ON pf.file_id = d.preview_file_id
        LEFT JOIN files af ON af.file_id = d.artwork_file_id
        LEFT JOIN files df ON df.file_id = d.dark_artwork_file_id
        LEFT JOIN app_users u ON u.user_id = d.uploaded_by_user_id
        WHERE d.public_design_code = %s AND d.deleted_at IS NULL
        """,
        (code,),
    )
    d = cursor.fetchone()
    if d is None:
        raise HTTPException(status_code=404, detail="Design not found")

    cursor.execute(
        """
        SELECT t.tag_name FROM design_tags dt JOIN tags t ON t.tag_id = dt.tag_id
        WHERE dt.design_id = %s ORDER BY t.tag_name
        """,
        (d["design_id"],),
    )
    tags = [row["tag_name"] for row in cursor.fetchall()]

    # Every active product, with whether it is enabled for this design
    cursor.execute(
        """
        SELECT
            p.product_id, p.product_name, p.product_type,
            EXISTS (
                SELECT 1 FROM design_product_settings s
                WHERE s.design_id = %s AND s.product_id = p.product_id AND s.is_enabled = true
            ) AS is_enabled,
            COALESCE((SELECT s.scale_percent FROM design_product_settings s
                      WHERE s.design_id = %s AND s.product_id = p.product_id LIMIT 1), 80) AS scale_percent,
            COALESCE((SELECT s.placement_y_percent FROM design_product_settings s
                      WHERE s.design_id = %s AND s.product_id = p.product_id LIMIT 1), 0) AS offset_y,
            -- size of the front print area, so the admin sees the print size in inches
            (SELECT a.max_width_in FROM product_print_areas a
             WHERE a.product_id = p.product_id ORDER BY (a.area_code = 'front') DESC LIMIT 1) AS print_width_in,
            (SELECT a.max_height_in FROM product_print_areas a
             WHERE a.product_id = p.product_id ORDER BY (a.area_code = 'front') DESC LIMIT 1) AS print_height_in
        FROM products p
        WHERE p.product_status = 'active'
        ORDER BY p.product_id
        """,
        (d["design_id"], d["design_id"], d["design_id"]),
    )
    products = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) AS n FROM order_items WHERE design_id = %s", (d["design_id"],))
    times_ordered = cursor.fetchone()["n"]

    return {
        "public_design_code": d["public_design_code"],
        "title": d["title"],
        "description": d["description"],
        "content_rating": d["content_rating"],
        "background_type": d["background_type"],
        "primary_color_hex": d["primary_color_hex"],
        "rights_status": d["rights_status"],
        "design_status": d["design_status"],
        "source_platform": d["source_platform"],
        "source_reference": d["source_reference"],
        "fingerprint_method": d["fingerprint_method"],
        "fingerprint_value": d["fingerprint_value"],
        "first_published_at": d["first_published_at"],
        "last_published_at": d["last_published_at"],
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
        "preview_url": "/media/" + d["preview_key"] if d["preview_key"] else None,
        "artwork_url": "/media/" + d["artwork_key"] if d["artwork_key"] else None,
        "dark_artwork_url": "/media/" + d["dark_key"] if d["dark_key"] else None,
        "image": {
            "mime_type": d["mime_type"],
            "file_size_bytes": d["file_size_bytes"],
            "original_name": d["original_name"],
        },
        "uploaded_by": d["uploaded_by"],
        "category": {
            "category_id": d["category_id"],
            "name": d["category_name"],
            "parent": (
                None if d["parent_id"] is None
                else {"category_id": d["parent_id"], "name": d["parent_name"]}
            ),
        },
        "tags": tags,
        "products": products,
        "times_ordered": times_ordered,
    }


def move_design_status(cursor, request, admin, design, new_status):
    # One status change with its rules and audit row; raises HTTPException when not allowed
    old_status = design["design_status"]
    if new_status not in DESIGN_STATUS_MOVES.get(old_status, []):
        raise HTTPException(status_code=400, detail="Cannot move from " + old_status + " to " + new_status)

    if new_status == "published":
        cursor.execute(
            """
            SELECT COUNT(*) AS n
            FROM design_product_settings s
            JOIN products p ON p.product_id = s.product_id
            WHERE s.design_id = %s AND s.is_enabled = true AND p.product_status = 'active'
            """,
            (design["design_id"],),
        )
        if cursor.fetchone()["n"] == 0:
            raise HTTPException(status_code=400, detail="Publishing needs at least one enabled product.")

    cursor.execute(
        """
        UPDATE designs
        SET design_status = %s,
            first_published_at = CASE WHEN %s THEN COALESCE(first_published_at, now()) ELSE first_published_at END,
            last_published_at = CASE WHEN %s THEN now() ELSE last_published_at END,
            updated_at = now()
        WHERE design_id = %s
        """,
        (new_status, new_status == "published", new_status == "published", design["design_id"]),
    )
    write_audit(
        cursor, request, admin, "design_status_changed", design["design_id"],
        "Design " + str(design["public_design_code"]) + " moved from " + old_status + " to " + new_status,
        {"design_status": old_status}, {"design_status": new_status},
        entity_type="design",
    )


@app.get("/admin/categories")
def get_admin_categories(request: Request):
    try:
        require_any_permission(request, ["designs.view", "catalog.view"])

        with get_connection() as conn:
            with conn.cursor() as cursor:
                # All categories, any status; interests (no parent) with their niches
                cursor.execute(
                    """
                    SELECT category_id, parent_category_id, category_name, category_slug, category_status
                    FROM categories
                    ORDER BY display_order, category_name, category_id
                    """
                )
                rows = cursor.fetchall()

                def node(row):
                    return {
                        "category_id": row["category_id"],
                        "name": row["category_name"],
                        "slug": row["category_slug"],
                        "status": row["category_status"],
                    }

                tree = []
                for row in rows:
                    if row["parent_category_id"] is None:
                        item = node(row)
                        item["niches"] = [
                            node(child) for child in rows
                            if child["parent_category_id"] == row["category_id"]
                        ]
                        tree.append(item)
                return tree

    except psycopg.Error as e:
        raise db_error_503(e)


# Shared by the admin design list and its total (fixed text, values are always %s)
ADMIN_DESIGNS_FROM_SQL = """
    FROM designs d
    LEFT JOIN categories c ON c.category_id = d.category_id
    LEFT JOIN files f ON f.file_id = d.preview_file_id
    WHERE d.deleted_at IS NULL
      AND (%s::text IS NULL OR d.design_status = %s)
      AND (%s::text IS NOT NULL OR %s::boolean OR d.design_status <> 'archived')
      AND (%s::bigint IS NULL OR d.category_id = %s OR c.parent_category_id = %s)
      AND (%s::text IS NULL OR d.title ILIKE %s)
      AND (%s::text IS NULL OR d.source_platform = %s)
"""


@app.get("/admin/designs")
def get_admin_designs(
    request: Request,
    status: Literal["draft", "published", "hidden", "reported", "removed", "archived"] | None = None,
    category_id: int | None = None,
    search: str | None = Query(default=None, max_length=100),
    source: Literal["own", "teepublic_demo"] | None = None,
    include_archived: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    pattern = like_pattern(search)
    # Without a status filter, archived designs are left out unless include_archived is true
    filter_params = (
        status, status,
        status, include_archived,
        category_id, category_id, category_id,
        pattern, pattern,
        source, source,
    )

    try:
        require_permission(request, "designs.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                # Step 1: one page, newest first
                cursor.execute(
                    """
                    SELECT
                        d.public_design_code,
                        d.title,
                        CASE WHEN f.storage_key IS NULL THEN NULL ELSE '/media/' || f.storage_key END AS preview_url,
                        c.category_name,
                        d.design_status,
                        d.source_platform,
                        (
                            SELECT COUNT(*)::int
                            FROM design_product_settings s
                            JOIN products p ON p.product_id = s.product_id
                            WHERE s.design_id = d.design_id AND s.is_enabled = true AND p.product_status = 'active'
                        ) AS enabled_products,
                        (SELECT COUNT(*)::int FROM order_items oi WHERE oi.design_id = d.design_id) AS times_ordered,
                        d.created_at,
                        d.first_published_at
                    """
                    + ADMIN_DESIGNS_FROM_SQL
                    + """
                    ORDER BY d.created_at DESC, d.design_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    filter_params + (limit, offset),
                )
                items = cursor.fetchall()

                # Step 2: total matches, ignoring limit/offset
                cursor.execute("SELECT COUNT(*) AS total " + ADMIN_DESIGNS_FROM_SQL, filter_params)
                return {"items": items, "total": cursor.fetchone()["total"]}

    except psycopg.Error as e:
        raise db_error_503(e)


@app.post("/admin/designs/bulk-status")
def bulk_design_status(body: BulkDesignStatusBody, request: Request):
    try:
        admin = require_permission(request, "designs.manage")

        updated = 0
        skipped = []
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    for code in dict.fromkeys(body.codes):  # no duplicates, same order
                        try:
                            # Each design in its own savepoint: a refused one changes nothing
                            with conn.transaction():
                                design = lock_design(cursor, code)
                                move_design_status(cursor, request, admin, design, body.status)
                            updated += 1
                        except HTTPException as e:
                            skipped.append({"code": str(code), "reason": e.detail})
        return {"updated": updated, "skipped": skipped}

    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/admin/designs/{code}")
def get_admin_design(code: uuid.UUID, request: Request):
    try:
        require_permission(request, "designs.view")

        with get_connection() as conn:
            with conn.cursor() as cursor:
                return build_admin_design(cursor, code)

    except psycopg.Error as e:
        raise db_error_503(e)


@app.post("/admin/designs")
def create_design(
    request: Request,
    image: UploadFile = File(...),
    title: str = Form(...),
    description: str | None = Form(None),
    category_id: int = Form(...),
    tags: str | None = Form(None),
    product_ids: str | None = Form(None),
    status: Literal["draft", "published"] = Form("draft"),
    allow_warnings: bool = Form(False),
):
    saved_path = None
    committed = False
    try:
        admin = require_permission(request, "designs.manage")

        # Step 1: check everything that does not need the database
        title = title.strip()
        if not 1 <= len(title) <= 160:
            raise HTTPException(status_code=400, detail="The title must be 1 to 160 characters.")
        description = (description or "").strip() or None
        if description is not None and len(description) > 2000:
            raise HTTPException(status_code=400, detail="The description can have at most 2000 characters.")
        tag_names = normalize_tags((tags or "").split(","))
        wanted_products = parse_id_list(product_ids)

        data = read_image_upload(image)
        mime, ext, background = detect_image_type(data)
        digest = hashlib.sha256(data).hexdigest()
        require_artwork_ok(data, allow_warnings)

        with get_connection() as conn:
            # One transaction: everything is saved together or not at all
            with conn.transaction():
                with conn.cursor() as cursor:
                    # Step 2: checks that need the database (nothing is saved yet)
                    check_not_duplicate_image(cursor, digest)
                    check_category_exists(cursor, category_id)
                    products = check_active_products(cursor, wanted_products) or all_active_product_ids(cursor)
                    if status == "published" and not products:
                        raise HTTPException(status_code=400, detail="Publishing needs at least one enabled product.")

                    # Step 3: save the image file, then the rows
                    saved_path, storage_key = write_image_file(data, ext)
                    file_id = insert_file_row(cursor, admin, image.filename, storage_key, mime, len(data))
                    cursor.execute(
                        """
                        INSERT INTO designs
                            (uploaded_by_user_id, category_id, title, description,
                             artwork_file_id, preview_file_id, background_type, rights_status,
                             design_status, first_published_at, last_published_at,
                             source_platform, fingerprint_method, fingerprint_value)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, 'original', %s,
                                CASE WHEN %s THEN now() END, CASE WHEN %s THEN now() END,
                                'own', 'sha256', %s)
                        RETURNING design_id, public_design_code
                        """,
                        (
                            admin["user_id"], category_id, title, description,
                            file_id, file_id, background, status,
                            status == "published", status == "published", digest,
                        ),
                    )
                    design = cursor.fetchone()
                    set_design_tags(cursor, design["design_id"], tag_names)
                    set_design_products(cursor, design["design_id"], products)

                    # Step 4: audit log
                    write_audit(
                        cursor, request, admin, "design_created", design["design_id"],
                        "Created design " + title,
                        {},
                        {"title": title, "category_id": category_id, "design_status": status,
                         "tags": tag_names, "product_ids": products,
                         "storage_key": storage_key, "sha256": digest},
                        entity_type="design",
                    )
                    result = build_admin_design(cursor, design["public_design_code"])
        committed = True
        return result

    except psycopg.errors.UniqueViolation:
        # Two uploads of the same image at the same moment
        raise HTTPException(status_code=409, detail="This image is already uploaded.")

    except psycopg.Error as e:
        raise db_error_503(e)

    finally:
        # Anything failed after the file was saved: remove the file
        if saved_path and not committed and os.path.exists(saved_path):
            os.remove(saved_path)


@app.patch("/admin/designs/{code}")
def update_design(code: uuid.UUID, body: DesignPatchBody, request: Request):
    # Only what was sent changes (description: null clears it; the other fields ignore null)
    sent = {k for k in body.model_fields_set if k == "description" or getattr(body, k) is not None}
    if not sent:
        raise HTTPException(status_code=400, detail="Send at least one field to change.")

    try:
        admin = require_permission(request, "designs.manage")
        tag_names = normalize_tags(body.tags) if "tags" in sent else None
        description = (body.description or "").strip() or None
        if description is not None and len(description) > 2000:
            raise HTTPException(status_code=400, detail="The description can have at most 2000 characters.")

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    design = lock_design(cursor, code)
                    before = design_snapshot(cursor, design["design_id"])

                    if "category_id" in sent:
                        check_category_exists(cursor, body.category_id)
                    products = None
                    if "product_ids" in sent:
                        products = check_active_products(cursor, list(dict.fromkeys(body.product_ids)))
                        if design["design_status"] == "published" and not products:
                            raise HTTPException(
                                status_code=400,
                                detail="A published design needs at least one enabled product.",
                            )

                    # Update only the fields that were sent
                    cursor.execute(
                        """
                        UPDATE designs
                        SET title = CASE WHEN %s THEN %s ELSE title END,
                            description = CASE WHEN %s THEN %s ELSE description END,
                            category_id = CASE WHEN %s THEN %s::bigint ELSE category_id END,
                            updated_at = now()
                        WHERE design_id = %s
                        """,
                        (
                            "title" in sent, body.title,
                            "description" in sent, description,
                            "category_id" in sent, body.category_id,
                            design["design_id"],
                        ),
                    )
                    if tag_names is not None:
                        set_design_tags(cursor, design["design_id"], tag_names)
                    if products is not None:
                        set_design_products(cursor, design["design_id"], products)

                    # Audit log: only the fields that changed
                    after = design_snapshot(cursor, design["design_id"])
                    changed = [k for k in after if after[k] != before[k]]
                    write_audit(
                        cursor, request, admin, "design_updated", design["design_id"],
                        "Updated design " + str(code),
                        {k: before[k] for k in changed}, {k: after[k] for k in changed},
                        entity_type="design",
                    )
                    return build_admin_design(cursor, code)

    except psycopg.Error as e:
        raise db_error_503(e)


@app.post("/admin/designs/{code}/image")
def replace_design_image(code: uuid.UUID, request: Request, image: UploadFile = File(...), allow_warnings: bool = Form(False)):
    saved_path = None
    committed = False
    try:
        admin = require_permission(request, "designs.manage")

        data = read_image_upload(image)
        mime, ext, background = detect_image_type(data)
        digest = hashlib.sha256(data).hexdigest()
        require_artwork_ok(data, allow_warnings)

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    design = lock_design(cursor, code)
                    check_not_duplicate_image(cursor, digest)

                    # Save the new file and point the design to it; the old file row stays (orders may use it)
                    saved_path, storage_key = write_image_file(data, ext)
                    file_id = insert_file_row(cursor, admin, image.filename, storage_key, mime, len(data))
                    cursor.execute(
                        """
                        UPDATE designs
                        SET artwork_file_id = %s, preview_file_id = %s, background_type = %s,
                            fingerprint_method = 'sha256', fingerprint_value = %s, updated_at = now()
                        WHERE design_id = %s
                        """,
                        (file_id, file_id, background, digest, design["design_id"]),
                    )
                    write_audit(
                        cursor, request, admin, "design_image_replaced", design["design_id"],
                        "Replaced the image of design " + str(code),
                        {"artwork_file_id": design["artwork_file_id"], "sha256": design["fingerprint_value"]},
                        {"artwork_file_id": file_id, "storage_key": storage_key, "sha256": digest},
                        entity_type="design",
                    )
                    result = build_admin_design(cursor, code)
        committed = True
        return result

    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="This image is already uploaded.")

    except psycopg.Error as e:
        raise db_error_503(e)

    finally:
        if saved_path and not committed and os.path.exists(saved_path):
            os.remove(saved_path)


@app.post("/admin/designs/{code}/status")
def change_design_status(code: uuid.UUID, body: DesignStatusBody, request: Request):
    try:
        admin = require_permission(request, "designs.manage")

        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    design = lock_design(cursor, code)
                    move_design_status(cursor, request, admin, design, body.status)
                    return build_admin_design(cursor, code)

    except psycopg.Error as e:
        raise db_error_503(e)


# ---------- Admin: promo codes, discount rules, reviews ----------

def plain(row):
    # JSON-safe copy of a row (Decimal and datetime become text) for the audit log
    return None if row is None else json.loads(json.dumps(row, default=str))


class PromoBody(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Z0-9_-]{3,40}$")]
    description: str | None = Field(default=None, max_length=250)
    discount_type: Literal["percent", "fixed_amount"]
    discount_value: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    min_subtotal: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    max_uses: int | None = Field(default=None, gt=0)
    max_uses_per_email: int | None = Field(default=None, gt=0)
    status: Literal["active", "paused"] = "active"
    show_on_site: bool = False   # announce it in the deals bar on the store


def check_promo_body(body):
    if body.discount_type == "percent" and body.discount_value > 100:
        raise HTTPException(status_code=422, detail="A percent discount cannot be more than 100")
    if body.starts_at and body.ends_at and body.ends_at <= body.starts_at:
        raise HTTPException(status_code=422, detail="The end date must be after the start date")


@app.get("/admin/promo-codes")
def list_promo_codes(request: Request):
    try:
        require_permission(request, "discounts.manage")
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM promo_codes ORDER BY promo_id DESC")
                return cursor.fetchall()
    except psycopg.Error as e:
        raise db_error_503(e)


@app.post("/admin/promo-codes", status_code=201)
def create_promo_code(body: PromoBody, request: Request):
    check_promo_body(body)
    try:
        admin = require_permission(request, "discounts.manage")
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1 FROM promo_codes WHERE code = %s", (body.code,))
                    if cursor.fetchone():
                        raise HTTPException(status_code=409, detail="This promo code already exists")
                    cursor.execute(
                        """
                        INSERT INTO promo_codes
                            (code, description, discount_type, discount_value, min_subtotal,
                             starts_at, ends_at, max_uses, max_uses_per_email, status, show_on_site)
                        VALUES (%s, %s, %s, %s, %s, COALESCE(%s, now()), %s, %s, %s, %s, %s)
                        RETURNING *
                        """,
                        (body.code, body.description, body.discount_type, body.discount_value,
                         body.min_subtotal, body.starts_at, body.ends_at, body.max_uses,
                         body.max_uses_per_email, body.status, body.show_on_site),
                    )
                    promo = cursor.fetchone()
                    write_audit(cursor, request, admin, "promo_created", promo["promo_id"],
                                "Created promo code " + promo["code"], None, plain(promo), "promo_code")
                    return promo
    except psycopg.Error as e:
        raise db_error_503(e)


@app.put("/admin/promo-codes/{promo_id}")
def update_promo_code(promo_id: int, body: PromoBody, request: Request):
    # The code itself never changes (it may already be on orders); everything else can
    check_promo_body(body)
    try:
        admin = require_permission(request, "discounts.manage")
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute("SELECT * FROM promo_codes WHERE promo_id = %s FOR UPDATE", (promo_id,))
                    before = cursor.fetchone()
                    if before is None:
                        raise HTTPException(status_code=404, detail="Promo code not found")
                    cursor.execute(
                        """
                        UPDATE promo_codes
                        SET description = %s, discount_type = %s, discount_value = %s, min_subtotal = %s,
                            starts_at = COALESCE(%s, starts_at), ends_at = %s, max_uses = %s,
                            max_uses_per_email = %s, status = %s, show_on_site = %s
                        WHERE promo_id = %s
                        RETURNING *
                        """,
                        (body.description, body.discount_type, body.discount_value, body.min_subtotal,
                         body.starts_at, body.ends_at, body.max_uses, body.max_uses_per_email,
                         body.status, body.show_on_site, promo_id),
                    )
                    after = cursor.fetchone()
                    action = "promo_status_changed" if before["status"] != after["status"] else "promo_updated"
                    write_audit(cursor, request, admin, action, promo_id,
                                "Updated promo code " + after["code"], plain(before), plain(after), "promo_code")
                    return after
    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/admin/discount-rules")
def list_discount_rules(request: Request):
    # The bundle / bulk rules
    try:
        require_permission(request, "discounts.manage")
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT discount_rule_id, rule_name, rule_type, min_total_quantity,
                           required_product_types_json, discount_type, discount_value, rule_status
                    FROM discount_rules ORDER BY discount_rule_id
                    """
                )
                return cursor.fetchall()
    except psycopg.Error as e:
        raise db_error_503(e)


class DiscountRuleBody(BaseModel):
    discount_value: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    rule_status: Literal["active", "paused"]


@app.put("/admin/discount-rules/{rule_id}")
def update_discount_rule(rule_id: int, body: DiscountRuleBody, request: Request):
    try:
        admin = require_permission(request, "discounts.manage")
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        "SELECT discount_rule_id, rule_name, discount_type, discount_value, rule_status "
                        "FROM discount_rules WHERE discount_rule_id = %s FOR UPDATE",
                        (rule_id,),
                    )
                    before = cursor.fetchone()
                    if before is None:
                        raise HTTPException(status_code=404, detail="Discount rule not found")
                    if before["discount_type"] == "percent" and body.discount_value > 100:
                        raise HTTPException(status_code=422, detail="A percent discount cannot be more than 100")
                    cursor.execute(
                        """
                        UPDATE discount_rules SET discount_value = %s, rule_status = %s, updated_at = now()
                        WHERE discount_rule_id = %s
                        RETURNING discount_rule_id, rule_name, rule_type, min_total_quantity,
                                  required_product_types_json, discount_type, discount_value, rule_status
                        """,
                        (body.discount_value, body.rule_status, rule_id),
                    )
                    after = cursor.fetchone()
                    write_audit(cursor, request, admin, "discount_rule_updated", rule_id,
                                "Updated discount rule " + after["rule_name"], plain(before), plain(after),
                                "discount_rule")
                    return after
    except psycopg.Error as e:
        raise db_error_503(e)


@app.get("/admin/reviews")
def list_admin_reviews(
    request: Request,
    status: Literal["pending", "approved", "hidden"] | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    try:
        require_permission(request, "reviews.manage")
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT r.review_id, r.reviewer_name, r.reviewer_email, r.rating, r.title, r.body,
                           r.status, r.verified_purchase, r.created_at,
                           d.title AS design_title, d.public_design_code
                    FROM reviews r JOIN designs d ON d.design_id = r.design_id
                    WHERE (%(status)s::text IS NULL OR r.status = %(status)s)
                    ORDER BY r.created_at DESC, r.review_id DESC
                    LIMIT %(limit)s OFFSET %(offset)s
                    """,
                    {"status": status, "limit": limit, "offset": offset},
                )
                items = cursor.fetchall()
                cursor.execute("SELECT status, COUNT(*) AS n FROM reviews GROUP BY status")
                counts = {"pending": 0, "approved": 0, "hidden": 0}
                for row in cursor.fetchall():
                    counts[row["status"]] = row["n"]
                return {"items": items, "counts": counts, "total": counts[status] if status else sum(counts.values())}
    except psycopg.Error as e:
        raise db_error_503(e)


class ReviewStatusBody(BaseModel):
    status: Literal["pending", "approved", "hidden"]


@app.post("/admin/reviews/{review_id}/status")
def set_review_status(review_id: int, body: ReviewStatusBody, request: Request):
    try:
        admin = require_permission(request, "reviews.manage")
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute("SELECT status FROM reviews WHERE review_id = %s FOR UPDATE", (review_id,))
                    before = cursor.fetchone()
                    if before is None:
                        raise HTTPException(status_code=404, detail="Review not found")
                    cursor.execute("UPDATE reviews SET status = %s WHERE review_id = %s", (body.status, review_id))
                    write_audit(cursor, request, admin, "review_" + body.status, review_id,
                                "Review " + str(review_id) + " set to " + body.status,
                                {"status": before["status"]}, {"status": body.status}, "review")
                    return {"review_id": review_id, "status": body.status}
    except psycopg.Error as e:
        raise db_error_503(e)


@app.delete("/admin/reviews/{review_id}")
def delete_review(review_id: int, request: Request):
    try:
        admin = require_permission(request, "reviews.manage")
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:
                    cursor.execute(
                        "DELETE FROM reviews WHERE review_id = %s RETURNING review_id, design_id, reviewer_name, rating, status",
                        (review_id,),
                    )
                    gone = cursor.fetchone()
                    if gone is None:
                        raise HTTPException(status_code=404, detail="Review not found")
                    write_audit(cursor, request, admin, "review_deleted", review_id,
                                "Deleted review " + str(review_id), plain(gone), None, "review")
                    return {"deleted": review_id}
    except psycopg.Error as e:
        raise db_error_503(e)


# Admin catalog, store settings, customers, reports and the admin bulk import (admin_catalog.py)
import admin_catalog  # noqa: E402  (needs everything above)
admin_catalog.register(app)

# Wishlist in the account, address book, /find directory and sitemap data (customer_extras.py)
import customer_extras  # noqa: E402
customer_extras.register(app)

# Artwork tone (which shirt colors suit each design) and the admin override (design_colors.py)
import design_colors  # noqa: E402
design_colors.register(app)
