"""
PrintSteez - admin catalog API (store settings, interests/niches, collections, featured designs,
products/prices/stock, customers, CSV reports and the bulk design import from the admin panel).

main.py calls register(app) at the very end, after all its helpers exist. Everything here reuses
main.py's helpers (login + permissions, audit log, database connection, image checks).
"""

import csv
import io
import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

import psycopg
from fastapi import File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

import main as m  # loaded by uvicorn as "main"; register() runs after main.py is fully defined

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
WORD_RE = re.compile(r"^[a-z0-9][a-z0-9 '-]{0,39}$")
SIZE_ORDER = ["XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL"]


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:120]


def json_safe(value):
    """Rows -> plain JSON for the audit log (Decimal, dates and uuids as text)."""
    return json.loads(json.dumps(value, default=str))


def save_banner(cursor, admin, upload, folder):
    """Banner / icon image -> media/<folder>/<uuid>.<ext> + files row. Returns (file_id, path on disk)."""
    data = m.read_image_upload(upload)
    mime, ext, _ = m.detect_image_type(data)
    out_dir = os.path.join(m.MEDIA_DIR, folder)
    os.makedirs(out_dir, exist_ok=True)
    name = uuid.uuid4().hex + "." + ext
    path = os.path.join(out_dir, name)
    with open(path, "xb") as f:
        f.write(data)
    cursor.execute(
        """INSERT INTO files (uploaded_by_user_id, file_kind, original_name, storage_key, mime_type, file_size_bytes)
           VALUES (%s, 'banner', %s, %s, %s, %s) RETURNING file_id""",
        (admin["user_id"], m.safe_original_name(upload.filename, ext), folder + "/" + name, mime, len(data)),
    )
    return cursor.fetchone()["file_id"], path


def money(value, field="price"):
    try:
        d = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise HTTPException(status_code=422, detail=f"{field} must be a number")
    if d < 0 or d > 10000:
        raise HTTPException(status_code=422, detail=f"{field} must be between 0 and 10000")
    return d


def csv_response(filename, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for row in rows:
        # cells starting with = + - @ are written as text, so Excel never runs them as formulas
        w.writerow(["'" + str(v) if isinstance(v, str) and v[:1] in "=+-@" else ("" if v is None else v) for v in row])
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ---------- request bodies ----------

SETTING_RULES = {
    # key: (type, min, max)
    "free_shipping_threshold": ("number", 0, 10000),
    "standard_shipping_price": ("number", 0, 1000),
    "standard_shipping_days": ("days", 0, 60),
    "express_shipping_enabled": ("boolean", None, None),
    "express_shipping_price": ("number", 0, 1000),
    "express_shipping_days": ("days", 0, 60),
    "delivery_business_days": ("days", 0, 60),
    "announcement_text": ("string", 0, 160),
    "support_email": ("email", 0, 200),
    "support_phone": ("string", 0, 40),
    "social_links": ("social", None, None),
    "low_stock_threshold": ("int", 0, 100000),
    # sales tax: on/off and percent per US state code
    "sales_tax_enabled": ("boolean", None, None),
    "sales_tax_rates": ("tax_rates", 0, 20),
    # admin > Content
    "size_chart": ("size_chart", None, None),
    "hero_banner": ("hero", None, None),
    "about_text": ("string", 0, 5000),
    "faq_items": ("faq", None, None),
}
SOCIAL_KEYS = ["instagram", "tiktok", "youtube", "x", "facebook"]


def clean_setting(key, value):
    kind, lo, hi = SETTING_RULES[key]
    bad = HTTPException(status_code=422, detail=f"{key}: invalid value")
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise bad
        d = money(value, key)
        if d < lo or d > hi:
            raise bad
        return float(d)
    if kind == "int":
        if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
            raise bad
        return value
    if kind == "boolean":
        if not isinstance(value, bool):
            raise bad
        return value
    if kind == "tax_rates":
        # {"CA": 7.25, "TX": 6.25, ...}: two-letter state code -> percent between 0 and 20
        if not isinstance(value, dict) or len(value) > 80:
            raise bad
        out = {}
        for code, rate in value.items():
            if not (isinstance(code, str) and len(code) == 2 and code.isalpha()):
                raise bad
            if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not lo <= rate <= hi:
                raise HTTPException(status_code=422, detail=f"Sales tax for {code}: a percent between 0 and 20")
            out[code.upper()] = round(float(rate), 4)
        return out
    if kind == "days":
        if not isinstance(value, dict):
            raise bad
        a, b = value.get("min"), value.get("max")
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in (a, b)) or not lo <= a <= b <= hi:
            raise HTTPException(status_code=422, detail=f"{key}: min and max must be whole days, min <= max")
        return {"min": a, "max": b}
    if kind in ("string", "email"):
        if not isinstance(value, str):
            raise bad
        value = value.strip()
        if len(value) > hi:
            raise HTTPException(status_code=422, detail=f"{key}: at most {hi} characters")
        if kind == "email" and value and not re.match(m.EMAIL_PATTERN, value):
            raise HTTPException(status_code=422, detail=f"{key}: not a valid email")
        return value
    if kind == "size_chart":
        # {"tshirt": [{"size": "S", "chest": 18, "length": 28}, ...], "hoodie": [...]}
        if not isinstance(value, dict) or len(value) > 12:
            raise bad
        out = {}
        for ptype, rows in value.items():
            if not re.match(r"^[a-z0-9_]{2,30}$", str(ptype)) or not isinstance(rows, list) or len(rows) > 10:
                raise bad
            clean_rows = []
            for r in rows:
                size = str((r or {}).get("size", "")).strip().upper()
                try:
                    chest, length = float(r.get("chest")), float(r.get("length"))
                except (TypeError, ValueError, AttributeError):
                    raise HTTPException(status_code=422, detail=f"Size chart {ptype}: chest and length must be numbers")
                if size not in SIZE_ORDER or not (0 < chest < 100 and 0 < length < 100):
                    raise HTTPException(status_code=422, detail=f"Size chart {ptype}: check size '{size}' and its numbers")
                clean_rows.append({"size": size, "chest": chest, "length": length})
            out[ptype] = clean_rows
        return out
    if kind == "hero":
        # {"image_url": "/media/content/x.webp", "alt": "...", "link": "/designs"} ({} = built-in banner)
        if not isinstance(value, dict):
            raise bad
        image = str(value.get("image_url") or "").strip()
        if not image:
            return {}
        if not re.match(r"^/media/content/[0-9a-f]{32}\.(png|jpg|webp)$", image):
            raise HTTPException(status_code=422, detail="Upload the banner image first")
        link = str(value.get("link") or "/designs").strip()
        if not link.startswith("/") or link.startswith("//") or len(link) > 200:
            raise HTTPException(status_code=422, detail="Banner link must be a page of this site, e.g. /designs")
        alt = str(value.get("alt") or "").strip()[:200]
        return {"image_url": image, "alt": alt, "link": link}
    if kind == "faq":
        if not isinstance(value, list) or len(value) > 40:
            raise HTTPException(status_code=422, detail="FAQ: at most 40 questions")
        out = []
        for item in value:
            q = str((item or {}).get("q", "")).strip()
            a = str((item or {}).get("a", "")).strip()
            if not q and not a:
                continue
            if not q or not a or len(q) > 200 or len(a) > 2000:
                raise HTTPException(status_code=422, detail="FAQ: every question needs an answer (question 200, answer 2000 characters max)")
            out.append({"q": q, "a": a})
        return out
    if kind == "social":
        if not isinstance(value, dict):
            raise bad
        out = {}
        for k in SOCIAL_KEYS:
            url = str(value.get(k) or "").strip()
            if url and (not url.startswith("https://") or len(url) > 300):
                raise HTTPException(status_code=422, detail=f"{k}: use a full https:// link")
            out[k] = url
        return out
    raise bad


class SettingsBody(BaseModel):
    values: dict


class CategoryBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=140)
    parent_id: int | None = None
    description: str | None = Field(default=None, max_length=500)
    status: str = Field(default="active", pattern="^(active|hidden)$")
    is_trending: bool = False
    display_order: int = Field(default=1, ge=0, le=999)


class CollectionBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=140)
    description: str | None = Field(default=None, max_length=500)
    banner_alt: str | None = Field(default=None, max_length=200)
    match_terms: list[str] = Field(default_factory=list, max_length=10)
    category_slug: str | None = Field(default=None, max_length=140)
    status: str = Field(default="active", pattern="^(active|draft|hidden)$")
    show_on_home: bool = True
    display_order: int = Field(default=1, ge=0, le=999)


class CodesBody(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=100)


class FeaturedBody(BaseModel):
    featured: bool


class ProductBody(BaseModel):
    product_name: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    material_details: str | None = Field(default=None, max_length=1000)
    care_instructions: str | None = Field(default=None, max_length=1000)
    product_status: str = Field(pattern="^(draft|active|hidden|archived)$")
    production_days_min: int = Field(ge=0, le=60)
    production_days_max: int = Field(ge=0, le=60)


class PricingBody(BaseModel):
    base_price: float = Field(ge=0, le=10000)
    surcharges: dict[str, float] = Field(default_factory=dict)
    # sale: the regular price for S-XL (+ the same size extras), shown crossed out. Empty = no sale.
    compare_at_base: float | None = Field(default=None, ge=0, le=10000)


class VariantBody(BaseModel):
    customer_price: float | None = Field(default=None, ge=0, le=10000)
    compare_at_price: float | None = Field(default=None, ge=0, le=10000)
    clear_compare_at: bool = False
    variant_status: str | None = Field(default=None, pattern="^(active|out_of_stock|hidden|archived)$")


class StockBody(BaseModel):
    quantity_on_hand: int = Field(ge=0, le=1000000)
    reorder_level: int = Field(default=0, ge=0, le=1000000)
    reason: str | None = Field(default=None, max_length=200)


class ColorBody(BaseModel):
    color_name: str = Field(min_length=1, max_length=80)
    color_hex: str = Field(pattern="^#[0-9A-Fa-f]{6}$")
    sizes: list[str] = Field(min_length=1, max_length=10)
    price: float = Field(ge=0, le=10000)


class CustomerStatusBody(BaseModel):
    disabled: bool


# ---------- category / collection rows ----------

CATEGORY_SQL = """
SELECT c.category_id, c.parent_category_id, c.category_name, c.category_slug, c.description,
       c.category_status, c.is_trending, c.display_order,
       (SELECT '/media/' || f.storage_key FROM files f WHERE f.file_id = c.banner_file_id) AS banner_url,
       (SELECT '/media/' || f.storage_key FROM files f WHERE f.file_id = c.icon_file_id) AS icon_url,
       (SELECT COUNT(*) FROM designs d JOIN categories dc ON dc.category_id = d.category_id
         WHERE d.deleted_at IS NULL AND d.design_status = 'published'
           AND (dc.category_id = c.category_id OR dc.parent_category_id = c.category_id)) AS published_designs
FROM categories c
"""

COLLECTION_SQL = """
SELECT col.collection_id, col.collection_name, col.collection_slug, col.description, col.banner_alt,
       col.match_terms, col.category_slug, col.collection_status, col.show_on_home, col.display_order,
       (SELECT '/media/' || f.storage_key FROM files f WHERE f.file_id = col.cover_file_id) AS banner_url,
       (SELECT COUNT(*) FROM collection_designs cd WHERE cd.collection_id = col.collection_id) AS picked_designs
FROM collections col
"""


def clean_terms(words):
    out = []
    for w in words:
        w = (w or "").strip().lower()
        if not w:
            continue
        if not WORD_RE.match(w):
            raise HTTPException(status_code=422, detail=f"'{w}': words may use letters, numbers, spaces, ' and - (max 40)")
        if w not in out:
            out.append(w)
    return out


def check_slug(slug, name):
    slug = (slug or "").strip().lower() or slugify(name)
    if not SLUG_RE.match(slug):
        raise HTTPException(status_code=422, detail="Slug may only use a-z, 0-9 and single dashes")
    return slug


def register(app):
    get_connection, require_permission, require_any_permission = m.get_connection, m.require_permission, m.require_any_permission
    write_audit, db_error_503 = m.write_audit, m.db_error_503

    # ===================== store settings =====================

    @app.get("/settings")
    def public_settings():
        # Storefront settings (free shipping, top bar, contact, social, delivery days) + live shipping methods
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT setting_key, setting_value FROM system_settings WHERE is_public")
                values = {r["setting_key"]: r["setting_value"] for r in cur.fetchall()}
                values["shipping_methods"] = list(m.live_shipping_methods(cur).values())
                return values
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.get("/admin/store-settings")
    def admin_settings(request: Request):
        require_any_permission(request, ["settings.view", "settings.manage"])
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute("""SELECT setting_key, setting_value, description FROM system_settings
                               WHERE setting_key = ANY(%s) ORDER BY setting_key""", (list(SETTING_RULES),))
                return [{"key": r["setting_key"], "value": r["setting_value"], "description": r["description"],
                         "type": SETTING_RULES[r["setting_key"]][0]} for r in cur.fetchall()]
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.put("/admin/store-settings")
    def save_admin_settings(body: SettingsBody, request: Request):
        admin = require_permission(request, "settings.manage")
        unknown = [k for k in body.values if k not in SETTING_RULES]
        if unknown:
            raise HTTPException(status_code=422, detail="Unknown setting: " + ", ".join(unknown))
        clean = {k: clean_setting(k, v) for k, v in body.values.items()}
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                before = m.read_settings(cur, list(clean))
                for k, v in clean.items():
                    cur.execute("""UPDATE system_settings SET setting_value = %s, updated_by_user_id = %s, updated_at = now()
                                   WHERE setting_key = %s""", (m.Jsonb(v), admin["user_id"], k))
                write_audit(cur, request, admin, "settings_updated", 0, "Store settings changed: " + ", ".join(clean),
                            before, clean, entity_type="settings")
            return {"saved": list(clean)}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/admin/content/hero-image")
    def upload_hero_image(request: Request, image: UploadFile = File(...)):
        # Saves the image only; it goes live when the Content form is saved (hero_banner setting)
        admin = require_permission(request, "settings.manage")
        path, done = None, False
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                file_id, path = save_banner(cur, admin, image, "content")
                cur.execute("SELECT storage_key FROM files WHERE file_id = %s", (file_id,))
                url = "/media/" + cur.fetchone()["storage_key"]
            done = True
            return {"image_url": url}
        except psycopg.Error as e:
            raise db_error_503(e)
        finally:
            if path and not done and os.path.exists(path):
                os.remove(path)

    # ===================== interests and niches =====================

    @app.get("/admin/catalog/categories")
    def admin_category_tree(request: Request):
        require_any_permission(request, ["catalog.view", "catalog.manage"])
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(CATEGORY_SQL + " ORDER BY c.display_order, c.category_name")
                rows = cur.fetchall()
            tree = []
            for r in rows:
                if r["parent_category_id"] is None:
                    tree.append({**r, "niches": [n for n in rows if n["parent_category_id"] == r["category_id"]]})
            return tree
        except psycopg.Error as e:
            raise db_error_503(e)

    def category_or_404(cur, category_id, lock=True):
        cur.execute(CATEGORY_SQL + " WHERE c.category_id = %s" + (" FOR UPDATE OF c" if lock else ""), (category_id,))
        row = cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Interest / niche not found")
        return row

    def save_category(body, request, category_id=None):
        admin = require_permission(request, "catalog.manage")
        slug = check_slug(body.slug, body.name)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                if body.parent_id is not None:
                    cur.execute("SELECT parent_category_id FROM categories WHERE category_id = %s", (body.parent_id,))
                    parent = cur.fetchone()
                    if parent is None or parent["parent_category_id"] is not None:
                        raise HTTPException(status_code=422, detail="A niche must be under a top-level interest")
                    if category_id is not None and body.parent_id == category_id:
                        raise HTTPException(status_code=422, detail="An interest cannot be its own parent")
                values = (body.name.strip(), slug, (body.description or "").strip() or None, body.parent_id,
                          body.status, body.is_trending and body.parent_id is None, body.display_order)
                if category_id is None:
                    cur.execute("""INSERT INTO categories (category_name, category_slug, description, parent_category_id,
                                       category_status, is_trending, display_order)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING category_id""", values)
                    category_id = cur.fetchone()["category_id"]
                    before, action = None, "category_created"
                else:
                    before = category_or_404(cur, category_id)
                    if body.parent_id is not None:
                        cur.execute("SELECT 1 FROM categories WHERE parent_category_id = %s LIMIT 1", (category_id,))
                        if cur.fetchone():
                            raise HTTPException(status_code=422, detail="This interest has niches, so it cannot become a niche")
                    cur.execute("""UPDATE categories SET category_name = %s, category_slug = %s, description = %s,
                                       parent_category_id = %s, category_status = %s, is_trending = %s, display_order = %s,
                                       updated_at = now() WHERE category_id = %s""", values + (category_id,))
                    action = "category_updated"
                after = category_or_404(cur, category_id, lock=False)
                write_audit(cur, request, admin, action, category_id, "Interest/niche " + body.name,
                            json_safe(before) if before else None, json_safe(after), entity_type="category")
                return after
        except psycopg.errors.UniqueViolation:
            raise HTTPException(status_code=409, detail="That name or slug is already used")
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/admin/catalog/categories")
    def create_category(body: CategoryBody, request: Request):
        return save_category(body, request)

    @app.put("/admin/catalog/categories/{category_id}")
    def update_category(category_id: int, body: CategoryBody, request: Request):
        return save_category(body, request, category_id)

    @app.post("/admin/catalog/categories/{category_id}/image")
    def upload_category_image(category_id: int, request: Request, kind: str = Form(..., pattern="^(banner|icon)$"),
                              image: UploadFile = File(...)):
        admin = require_permission(request, "catalog.manage")
        path, done = None, False
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                category_or_404(cur, category_id)
                file_id, path = save_banner(cur, admin, image, "categories")
                column = "banner_file_id" if kind == "banner" else "icon_file_id"
                cur.execute(f"UPDATE categories SET {column} = %s, updated_at = now() WHERE category_id = %s",
                            (file_id, category_id))
                write_audit(cur, request, admin, "category_image_changed", category_id, f"New {kind} image",
                            None, {"file_id": file_id}, entity_type="category")
                result = category_or_404(cur, category_id, lock=False)
            done = True
            return result
        except psycopg.Error as e:
            raise db_error_503(e)
        finally:
            if path and not done and os.path.exists(path):
                os.remove(path)

    @app.delete("/admin/catalog/categories/{category_id}/image")
    def remove_category_image(category_id: int, request: Request, kind: str = Query(..., pattern="^(banner|icon)$")):
        admin = require_permission(request, "catalog.manage")
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                category_or_404(cur, category_id)
                column = "banner_file_id" if kind == "banner" else "icon_file_id"
                cur.execute(f"UPDATE categories SET {column} = NULL, updated_at = now() WHERE category_id = %s", (category_id,))
                write_audit(cur, request, admin, "category_image_removed", category_id, f"Removed {kind} image",
                            None, None, entity_type="category")
                return category_or_404(cur, category_id, lock=False)
        except psycopg.Error as e:
            raise db_error_503(e)

    # ===================== collections =====================

    @app.get("/collections")
    def public_collections():
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(COLLECTION_SQL + " WHERE col.collection_status = 'active' ORDER BY col.display_order, col.collection_name")
                return [{"slug": r["collection_slug"], "name": r["collection_name"], "description": r["description"],
                         "alt": r["banner_alt"] or r["collection_name"], "banner_url": r["banner_url"],
                         "show_on_home": r["show_on_home"]} for r in cur.fetchall()]
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.get("/admin/catalog/collections")
    def admin_collections(request: Request):
        require_any_permission(request, ["catalog.view", "catalog.manage"])
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(COLLECTION_SQL + " ORDER BY col.display_order, col.collection_name")
                rows = cur.fetchall()
                for r in rows:
                    cur.execute(m.DESIGNS_BASE_SQL + "SELECT COUNT(*) AS n " + m.DESIGNS_FILTER_SQL,
                                m.design_filter_params(None, None, None, None, None, 0, None, None, None, r["collection_slug"]))
                    r["published_designs"] = cur.fetchone()["n"] if r["collection_status"] == "active" else None
                return rows
        except psycopg.Error as e:
            raise db_error_503(e)

    def collection_or_404(cur, collection_id):
        cur.execute(COLLECTION_SQL + " WHERE col.collection_id = %s", (collection_id,))
        row = cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Collection not found")
        return row

    def save_collection(body, request, collection_id=None):
        admin = require_permission(request, "catalog.manage")
        slug = check_slug(body.slug, body.name)
        terms = clean_terms(body.match_terms)
        cat = (body.category_slug or "").strip().lower() or None
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                if cat:
                    cur.execute("SELECT 1 FROM categories WHERE lower(category_slug) = %s", (cat,))
                    if not cur.fetchone():
                        raise HTTPException(status_code=422, detail="Unknown interest: " + cat)
                values = (body.name.strip(), slug, (body.description or "").strip() or None,
                          (body.banner_alt or "").strip() or None, terms, cat, body.status, body.show_on_home, body.display_order)
                if collection_id is None:
                    cur.execute("""INSERT INTO collections (created_by_user_id, collection_name, collection_slug, description,
                                       banner_alt, match_terms, category_slug, collection_status, show_on_home, display_order)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING collection_id""",
                                (admin["user_id"],) + values)
                    collection_id, before = cur.fetchone()["collection_id"], None
                else:
                    before = collection_or_404(cur, collection_id)
                    cur.execute("""UPDATE collections SET collection_name = %s, collection_slug = %s, description = %s,
                                       banner_alt = %s, match_terms = %s, category_slug = %s, collection_status = %s,
                                       show_on_home = %s, display_order = %s, updated_at = now()
                                   WHERE collection_id = %s""", values + (collection_id,))
                after = collection_or_404(cur, collection_id)
                write_audit(cur, request, admin, "collection_saved", collection_id, "Collection " + body.name,
                            json_safe(before) if before else None, json_safe(after), entity_type="collection")
                return after
        except psycopg.errors.UniqueViolation:
            raise HTTPException(status_code=409, detail="That slug is already used")
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/admin/catalog/collections")
    def create_collection(body: CollectionBody, request: Request):
        return save_collection(body, request)

    @app.put("/admin/catalog/collections/{collection_id}")
    def update_collection(collection_id: int, body: CollectionBody, request: Request):
        return save_collection(body, request, collection_id)

    @app.post("/admin/catalog/collections/{collection_id}/banner")
    def upload_collection_banner(collection_id: int, request: Request, image: UploadFile = File(...)):
        admin = require_permission(request, "catalog.manage")
        path, done = None, False
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                collection_or_404(cur, collection_id)
                file_id, path = save_banner(cur, admin, image, "collections")
                cur.execute("UPDATE collections SET cover_file_id = %s, updated_at = now() WHERE collection_id = %s",
                            (file_id, collection_id))
                write_audit(cur, request, admin, "collection_banner_changed", collection_id, "New collection banner",
                            None, {"file_id": file_id}, entity_type="collection")
                result = collection_or_404(cur, collection_id)
            done = True
            return result
        except psycopg.Error as e:
            raise db_error_503(e)
        finally:
            if path and not done and os.path.exists(path):
                os.remove(path)

    @app.get("/admin/catalog/collections/{collection_id}/designs")
    def collection_picks(collection_id: int, request: Request):
        require_any_permission(request, ["catalog.view", "catalog.manage"])
        try:
            with get_connection() as conn, conn.cursor() as cur:
                collection_or_404(cur, collection_id)
                cur.execute("""SELECT d.public_design_code, d.title, d.design_status,
                                      '/media/' || f.storage_key AS preview_url
                               FROM collection_designs cd JOIN designs d ON d.design_id = cd.design_id
                               LEFT JOIN files f ON f.file_id = d.preview_file_id
                               WHERE cd.collection_id = %s ORDER BY cd.display_order, cd.collection_design_id""",
                            (collection_id,))
                return cur.fetchall()
        except psycopg.Error as e:
            raise db_error_503(e)

    def parse_codes(codes):
        out = []
        for c in codes:
            try:
                out.append(str(uuid.UUID(str(c).strip())))
            except ValueError:
                raise HTTPException(status_code=422, detail="Not a design code: " + str(c)[:40])
        return out

    @app.post("/admin/catalog/collections/{collection_id}/designs")
    def add_collection_picks(collection_id: int, body: CodesBody, request: Request):
        admin = require_permission(request, "catalog.manage")
        codes = parse_codes(body.codes)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                collection_or_404(cur, collection_id)
                cur.execute("""INSERT INTO collection_designs (collection_id, design_id)
                               SELECT %s, design_id FROM designs WHERE public_design_code = ANY(%s::uuid[]) AND deleted_at IS NULL
                               ON CONFLICT DO NOTHING""", (collection_id, codes))
                added = cur.rowcount
                write_audit(cur, request, admin, "collection_designs_added", collection_id,
                            f"{added} design(s) added to collection", None, {"codes": codes}, entity_type="collection")
            return {"added": added}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.delete("/admin/catalog/collections/{collection_id}/designs/{code}")
    def remove_collection_pick(collection_id: int, code: uuid.UUID, request: Request):
        admin = require_permission(request, "catalog.manage")
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("""DELETE FROM collection_designs cd USING designs d
                               WHERE cd.design_id = d.design_id AND cd.collection_id = %s AND d.public_design_code = %s""",
                            (collection_id, code))
                write_audit(cur, request, admin, "collection_design_removed", collection_id, "Design removed from collection",
                            {"code": str(code)}, None, entity_type="collection")
            return {"removed": cur.rowcount}
        except psycopg.Error as e:
            raise db_error_503(e)

    # ===================== featured designs (Editor's Picks) =====================

    @app.get("/admin/catalog/featured")
    def featured_designs(request: Request):
        require_any_permission(request, ["designs.view", "catalog.view"])
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute("""SELECT d.public_design_code, d.title, d.design_status, '/media/' || f.storage_key AS preview_url
                               FROM designs d LEFT JOIN files f ON f.file_id = d.preview_file_id
                               WHERE d.is_featured AND d.deleted_at IS NULL ORDER BY d.updated_at DESC""")
                return cur.fetchall()
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/admin/designs/{code}/featured")
    def set_featured(code: uuid.UUID, body: FeaturedBody, request: Request):
        admin = require_any_permission(request, ["designs.manage", "catalog.manage"])
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("""UPDATE designs SET is_featured = %s, updated_at = now()
                               WHERE public_design_code = %s AND deleted_at IS NULL RETURNING design_id""", (body.featured, code))
                row = cur.fetchone()
                if row is None:
                    raise HTTPException(status_code=404, detail="Design not found")
                write_audit(cur, request, admin, "design_featured" if body.featured else "design_unfeatured", row["design_id"],
                            ("Added to" if body.featured else "Removed from") + " Editor's Picks", None,
                            {"is_featured": body.featured}, entity_type="design")
            return {"public_design_code": str(code), "is_featured": body.featured}
        except psycopg.Error as e:
            raise db_error_503(e)

    # ===================== products, prices and stock =====================

    def default_location(cur):
        cur.execute("SELECT location_id FROM fulfillment_locations WHERE location_status = 'active' ORDER BY location_id LIMIT 1")
        row = cur.fetchone()
        if row is None:
            raise HTTPException(status_code=409, detail="No active stock location")
        return row["location_id"]

    def product_rows(cur, product_id=None):
        cur.execute("""SELECT product_id, product_code, product_type, product_name, description, material_details,
                              care_instructions, product_status, production_days_min, production_days_max
                       FROM products WHERE (%s::bigint IS NULL OR product_id = %s) ORDER BY product_id""",
                    (product_id, product_id))
        products = cur.fetchall()
        cur.execute("""SELECT pv.product_variant_id, pv.product_id, pv.sku, pv.color_name, pv.color_hex, pv.size_code,
                              pv.customer_price, pv.compare_at_price, pv.variant_status,
                              s.quantity_on_hand, s.quantity_reserved, s.reorder_level
                       FROM product_variants pv
                       LEFT JOIN LATERAL (SELECT SUM(quantity_on_hand)::int AS quantity_on_hand,
                                                 SUM(quantity_reserved)::int AS quantity_reserved,
                                                 MAX(reorder_level)::int AS reorder_level
                                          FROM inventory_stock WHERE product_variant_id = pv.product_variant_id
                                          HAVING COUNT(*) > 0) s ON true
                       WHERE (%s::bigint IS NULL OR pv.product_id = %s)
                       ORDER BY pv.color_name, pv.product_variant_id""", (product_id, product_id))
        variants = cur.fetchall()
        rank = lambda v: SIZE_ORDER.index(v["size_code"]) if v["size_code"] in SIZE_ORDER else 99
        for p in products:
            p["variants"] = sorted([v for v in variants if v["product_id"] == p["product_id"]],
                                   key=lambda v: (v["color_name"] or "", rank(v)))
        return products

    @app.get("/admin/catalog/products")
    def admin_products(request: Request):
        require_any_permission(request, ["catalog.view", "inventory.view", "catalog.manage", "inventory.manage"])
        try:
            with get_connection() as conn, conn.cursor() as cur:
                products = product_rows(cur)
                st = m.read_settings(cur, ["low_stock_threshold"])
                return {"products": products, "low_stock_threshold": st.get("low_stock_threshold", 25)}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.put("/admin/catalog/products/{product_id}")
    def update_product(product_id: int, body: ProductBody, request: Request):
        admin = require_permission(request, "catalog.manage")
        if body.production_days_min > body.production_days_max:
            raise HTTPException(status_code=422, detail="Production days: min must be <= max")
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                before = product_rows(cur, product_id)
                if not before:
                    raise HTTPException(status_code=404, detail="Product not found")
                cur.execute("""UPDATE products SET product_name = %s, description = %s, material_details = %s,
                                   care_instructions = %s, product_status = %s, production_days_min = %s,
                                   production_days_max = %s, updated_at = now() WHERE product_id = %s""",
                            (body.product_name.strip(), body.description, body.material_details, body.care_instructions,
                             body.product_status, body.production_days_min, body.production_days_max, product_id))
                if body.product_status == "active" and before[0]["product_status"] != "active":
                    # newly sold product: offer it on every design (same default placement as new designs)
                    cur.execute("""INSERT INTO design_product_settings (design_id, product_id, print_area_id, is_enabled,
                                       placement_x_percent, placement_y_percent, scale_percent)
                                   SELECT d.design_id, %s, pa.print_area_id, true, 50, 0, 80
                                   FROM designs d
                                   JOIN LATERAL (SELECT print_area_id FROM product_print_areas
                                                 WHERE product_id = %s AND is_active ORDER BY print_area_id LIMIT 1) pa ON true
                                   WHERE d.deleted_at IS NULL
                                   ON CONFLICT DO NOTHING""", (product_id, product_id))
                write_audit(cur, request, admin, "product_updated", product_id, "Product " + body.product_name,
                            json_safe({k: v for k, v in before[0].items() if k != "variants"}), body.model_dump(),
                            entity_type="product")
                return product_rows(cur, product_id)[0]
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/admin/catalog/products/{product_id}/pricing")
    def set_product_pricing(product_id: int, body: PricingBody, request: Request):
        # Every variant price = base price + the surcharge of its size (e.g. 2XL +2, 3XL +4)
        admin = require_permission(request, "catalog.manage")
        base = money(body.base_price, "base_price")
        extra = {k.strip().upper(): money(v, "surcharge " + k) for k, v in body.surcharges.items()}
        compare_base = money(body.compare_at_base, "compare_at_base") if body.compare_at_base else None
        if compare_base is not None and compare_base <= base:
            raise HTTPException(status_code=422, detail="The regular (crossed out) price must be higher than the price")
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT product_variant_id, size_code, customer_price FROM product_variants WHERE product_id = %s FOR UPDATE",
                            (product_id,))
                variants = cur.fetchall()
                if not variants:
                    raise HTTPException(status_code=404, detail="Product has no variants")
                for v in variants:
                    add = extra.get((v["size_code"] or "").upper(), Decimal("0"))
                    price = base + add
                    compare = compare_base + add if compare_base is not None else None
                    cur.execute("""UPDATE product_variants SET customer_price = %s, compare_at_price = %s, updated_at = now()
                                   WHERE product_variant_id = %s""", (price, compare, v["product_variant_id"]))
                write_audit(cur, request, admin, "product_pricing_changed", product_id,
                            f"Base price {base}, surcharges {extra}" + (f", regular price {compare_base}" if compare_base else ""),
                            json_safe({str(v["product_variant_id"]): v["customer_price"] for v in variants}),
                            json_safe({"base_price": base, "surcharges": extra}), entity_type="product")
                return product_rows(cur, product_id)[0]
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.put("/admin/catalog/variants/{variant_id}")
    def update_variant(variant_id: int, body: VariantBody, request: Request):
        admin = require_permission(request, "catalog.manage")
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT product_id, customer_price, compare_at_price, variant_status FROM product_variants WHERE product_variant_id = %s FOR UPDATE",
                            (variant_id,))
                v = cur.fetchone()
                if v is None:
                    raise HTTPException(status_code=404, detail="Variant not found")
                price = money(body.customer_price) if body.customer_price is not None else v["customer_price"]
                status = body.variant_status or v["variant_status"]
                compare = None if body.clear_compare_at else (money(body.compare_at_price) if body.compare_at_price else v["compare_at_price"])
                if compare is not None and compare <= price:
                    raise HTTPException(status_code=422, detail="The regular (crossed out) price must be higher than the price")
                cur.execute("""UPDATE product_variants SET customer_price = %s, compare_at_price = %s, variant_status = %s, updated_at = now()
                               WHERE product_variant_id = %s""", (price, compare, status, variant_id))
                write_audit(cur, request, admin, "variant_updated", variant_id, "Variant price/status",
                            json_safe(v), json_safe({"customer_price": price, "variant_status": status}), entity_type="variant")
                return {"product_variant_id": variant_id, "customer_price": price, "compare_at_price": compare, "variant_status": status}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.put("/admin/catalog/variants/{variant_id}/stock")
    def set_variant_stock(variant_id: int, body: StockBody, request: Request):
        # Counted stock for a variant. Variants without stock rows are print on demand (always available).
        admin = require_permission(request, "inventory.manage")
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT 1 FROM product_variants WHERE product_variant_id = %s", (variant_id,))
                if not cur.fetchone():
                    raise HTTPException(status_code=404, detail="Variant not found")
                loc = default_location(cur)
                cur.execute("""SELECT inventory_stock_id, quantity_on_hand, quantity_reserved FROM inventory_stock
                               WHERE product_variant_id = %s AND location_id = %s FOR UPDATE""", (variant_id, loc))
                row = cur.fetchone()
                if row and body.quantity_on_hand < row["quantity_reserved"]:
                    raise HTTPException(status_code=422, detail=f"{row['quantity_reserved']} unit(s) are reserved by orders")
                if row:
                    cur.execute("""UPDATE inventory_stock SET quantity_on_hand = %s, reorder_level = %s, last_counted_at = now(),
                                       updated_at = now() WHERE inventory_stock_id = %s""",
                                (body.quantity_on_hand, body.reorder_level, row["inventory_stock_id"]))
                    stock_id, change = row["inventory_stock_id"], body.quantity_on_hand - row["quantity_on_hand"]
                else:
                    cur.execute("""INSERT INTO inventory_stock (product_variant_id, location_id, quantity_on_hand, reorder_level, last_counted_at)
                                   VALUES (%s, %s, %s, %s, now()) RETURNING inventory_stock_id""",
                                (variant_id, loc, body.quantity_on_hand, body.reorder_level))
                    stock_id, change = cur.fetchone()["inventory_stock_id"], body.quantity_on_hand
                cur.execute("""INSERT INTO inventory_events (inventory_stock_id, event_type, quantity_change, reason, acted_by_user_id)
                               VALUES (%s, 'adjustment', %s, %s, %s)""",
                            (stock_id, change, (body.reason or "Stock count from admin")[:200], admin["user_id"]))
                write_audit(cur, request, admin, "stock_counted", variant_id, f"Stock set to {body.quantity_on_hand}",
                            json_safe(row) if row else None, body.model_dump(), entity_type="variant")
            return {"product_variant_id": variant_id, "quantity_on_hand": body.quantity_on_hand, "reorder_level": body.reorder_level}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.delete("/admin/catalog/variants/{variant_id}/stock")
    def clear_variant_stock(variant_id: int, request: Request):
        # Back to print on demand: no stock rows = always available
        admin = require_permission(request, "inventory.manage")
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT COALESCE(SUM(quantity_reserved), 0) AS r FROM inventory_stock WHERE product_variant_id = %s", (variant_id,))
                if cur.fetchone()["r"] > 0:
                    raise HTTPException(status_code=422, detail="Units are reserved by orders")
                cur.execute("""DELETE FROM inventory_events WHERE inventory_stock_id IN
                               (SELECT inventory_stock_id FROM inventory_stock WHERE product_variant_id = %s)""", (variant_id,))
                cur.execute("DELETE FROM inventory_stock WHERE product_variant_id = %s", (variant_id,))
                write_audit(cur, request, admin, "stock_tracking_off", variant_id, "Stock tracking turned off (print on demand)",
                            None, None, entity_type="variant")
            return {"product_variant_id": variant_id, "tracked": False}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/admin/catalog/products/{product_id}/colors")
    def add_product_color(product_id: int, body: ColorBody, request: Request):
        # New color for a product: one variant per size, same price for all (adjust per size afterwards)
        admin = require_permission(request, "catalog.manage")
        sizes = []
        for s in body.sizes:
            s = s.strip().upper()
            if s not in SIZE_ORDER:
                raise HTTPException(status_code=422, detail="Unknown size: " + s)
            if s not in sizes:
                sizes.append(s)
        price = money(body.price)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT product_code, needs_color, needs_size FROM products WHERE product_id = %s", (product_id,))
                p = cur.fetchone()
                if p is None:
                    raise HTTPException(status_code=404, detail="Product not found")
                color = body.color_name.strip()
                for s in sizes:
                    sku = (p["product_code"] + "-" + re.sub(r"[^A-Z0-9]+", "", color.upper())[:20] + "-" + s)[:100]
                    cur.execute("""INSERT INTO product_variants (product_id, sku, color_name, color_hex, size_code, size_name,
                                       base_product_cost, platform_amount, customer_price, variant_status)
                                   VALUES (%s, %s, %s, %s, %s, %s, 0, 0, %s, 'active')""",
                                (product_id, sku, color, body.color_hex.upper(), s, s, price))
                write_audit(cur, request, admin, "product_color_added", product_id, f"Color {color} ({', '.join(sizes)})",
                            None, json_safe(body.model_dump()), entity_type="product")
                return product_rows(cur, product_id)[0]
        except psycopg.errors.UniqueViolation:
            raise HTTPException(status_code=409, detail="This color/size already exists")
        except psycopg.Error as e:
            raise db_error_503(e)

    # ===================== customers =====================

    CUSTOMER_SQL = """
        SELECT u.user_id, u.full_name, u.email, u.account_status, u.created_at, u.last_login_at, u.marketing_allowed,
               COUNT(o.order_id) FILTER (WHERE o.order_id IS NOT NULL) AS orders_count,
               COALESCE(SUM(o.order_total) FILTER (WHERE o.payment_status IN ('paid', 'partially_refunded')), 0) AS total_spent,
               MAX(o.placed_at) AS last_order_at
        FROM app_users u
        LEFT JOIN orders o ON o.user_id = u.user_id
        WHERE u.deleted_at IS NULL
          AND NOT EXISTS (SELECT 1 FROM user_roles ur JOIN admin_roles ar ON ar.role_code = ur.role_code
                          WHERE ur.user_id = u.user_id AND ur.revoked_at IS NULL AND ar.is_staff)
    """

    @app.get("/admin/customers")
    def admin_customers(request: Request, search: str | None = Query(default=None, max_length=100),
                        limit: int = Query(default=30, ge=1, le=200), offset: int = Query(default=0, ge=0)):
        require_any_permission(request, ["customers.view", "customers.manage"])
        pattern = m.like_pattern(search.strip()) if search and search.strip() else None
        try:
            with get_connection() as conn, conn.cursor() as cur:
                where = " AND (%(p)s::text IS NULL OR u.full_name ILIKE %(p)s OR u.email ILIKE %(p)s)"
                cur.execute(CUSTOMER_SQL + where + " GROUP BY u.user_id ORDER BY MAX(o.placed_at) DESC NULLS LAST, u.created_at DESC"
                            " LIMIT %(l)s OFFSET %(o)s", {"p": pattern, "l": limit, "o": offset})
                items = cur.fetchall()
                cur.execute("SELECT COUNT(*) AS n FROM (" + CUSTOMER_SQL + where + " GROUP BY u.user_id) x", {"p": pattern})
                return {"items": items, "total": cur.fetchone()["n"], "limit": limit, "offset": offset}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.get("/admin/customers/{user_id}")
    def admin_customer(user_id: int, request: Request):
        require_any_permission(request, ["customers.view", "customers.manage"])
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(CUSTOMER_SQL + " AND u.user_id = %s GROUP BY u.user_id", (user_id,))
                customer = cur.fetchone()
                if customer is None:
                    raise HTTPException(status_code=404, detail="Customer not found")
                cur.execute("""SELECT order_public_code, placed_at, order_status, payment_status, order_total
                               FROM orders WHERE user_id = %s ORDER BY placed_at DESC LIMIT 50""", (user_id,))
                customer["orders"] = cur.fetchall()
                cur.execute("""SELECT address_label, recipient_name, line_1, line_2, city, state_region, postal_code, country_code,
                                      is_default_shipping FROM user_addresses WHERE user_id = %s ORDER BY address_id""", (user_id,))
                customer["addresses"] = cur.fetchall()
                cur.execute("""SELECT r.rating, r.title, r.status, r.created_at, d.title AS design_title
                               FROM reviews r JOIN designs d ON d.design_id = r.design_id
                               WHERE r.user_id = %s OR lower(r.reviewer_email) = lower(%s) ORDER BY r.created_at DESC LIMIT 50""",
                            (user_id, customer["email"]))
                customer["reviews"] = cur.fetchall()
                return customer
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/admin/customers/{user_id}/status")
    def set_customer_status(user_id: int, body: CustomerStatusBody, request: Request):
        admin = require_permission(request, "customers.manage")
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute(CUSTOMER_SQL + " AND u.user_id = %s GROUP BY u.user_id", (user_id,))
                c = cur.fetchone()
                if c is None:
                    raise HTTPException(status_code=404, detail="Customer not found (staff accounts are managed in Users & Roles)")
                if c["account_status"] == "closed":
                    raise HTTPException(status_code=400, detail="This account is closed")
                new = "disabled" if body.disabled else "active"
                cur.execute("UPDATE app_users SET account_status = %s, updated_at = now() WHERE user_id = %s", (new, user_id))
                if body.disabled:
                    cur.execute("DELETE FROM user_sessions WHERE user_id = %s", (user_id,))
                write_audit(cur, request, admin, "customer_" + new, user_id, f"Customer {c['email']} -> {new}",
                            {"account_status": c["account_status"]}, {"account_status": new}, entity_type="user")
            return {"user_id": user_id, "account_status": new}
        except psycopg.Error as e:
            raise db_error_503(e)

    # ===================== CSV reports =====================

    @app.get("/admin/reports/{kind}.csv")
    def export_report(kind: str, request: Request):
        if kind not in ("orders", "customers", "designs"):
            raise HTTPException(status_code=404, detail="Unknown report")
        need = {"orders": ["orders.view", "reports.view"], "customers": ["customers.view", "reports.view"],
                "designs": ["designs.view", "reports.view"]}[kind]
        admin = require_any_permission(request, need)
        stamp = datetime.now().strftime("%Y%m%d")
        try:
            with get_connection() as conn, conn.cursor() as cur:
                if kind == "orders":
                    cur.execute("""SELECT o.order_public_code, o.placed_at, o.contact_email, o.order_status, o.payment_status,
                                          o.item_subtotal, o.discount_total, o.shipping_total, o.tax_total, o.order_total,
                                          o.promo_code, o.carrier, o.tracking_number,
                                          (SELECT SUM(quantity) FROM order_items oi WHERE oi.order_id = o.order_id) AS items
                                   FROM orders o ORDER BY o.placed_at DESC""")
                    header = ["order", "placed_at", "email", "status", "payment", "subtotal", "discount", "shipping", "tax",
                              "total", "promo_code", "carrier", "tracking_number", "items"]
                elif kind == "customers":
                    cur.execute(CUSTOMER_SQL + " GROUP BY u.user_id ORDER BY u.created_at")
                    header = ["user_id", "name", "email", "status", "created_at", "last_login_at", "marketing_allowed",
                              "orders", "total_spent", "last_order_at"]
                else:
                    cur.execute("""SELECT d.public_design_code, d.title, c.category_name, pc.category_name AS parent, d.design_status,
                                          d.source_platform, d.is_featured, d.first_published_at,
                                          (SELECT COUNT(*) FROM order_items oi WHERE oi.design_id = d.design_id) AS ordered
                                   FROM designs d LEFT JOIN categories c ON c.category_id = d.category_id
                                   LEFT JOIN categories pc ON pc.category_id = c.parent_category_id
                                   WHERE d.deleted_at IS NULL ORDER BY d.design_id""")
                    header = ["code", "title", "category", "interest", "status", "source", "featured", "published_at", "ordered"]
                rows = [list(r.values()) for r in cur.fetchall()]
            return csv_response(f"printsteez-{kind}-{stamp}.csv", header, rows)
        except psycopg.Error as e:
            raise db_error_503(e)

    # ===================== bulk design import (Excel + images) =====================

    @app.post("/admin/designs/import")
    def admin_bulk_import(request: Request, sheet: UploadFile = File(...), images: list[UploadFile] = File(default=[]),
                          dry_run: bool = Form(True), allow_opaque: bool = Form(False), create_categories: bool = Form(False)):
        # Same rules as backend/import_designs.py: every row is checked first; one error = nothing is saved.
        require_permission(request, "designs.manage")
        import import_designs as imp

        if len(images) > 300:
            raise HTTPException(status_code=422, detail="At most 300 images per upload")
        work = tempfile.mkdtemp(prefix="ps-import-")
        try:
            name = os.path.basename(sheet.filename or "")
            if not name.lower().endswith(".xlsx"):
                raise HTTPException(status_code=422, detail="The sheet must be an .xlsx file")
            with open(os.path.join(work, "designs.xlsx"), "wb") as f:
                f.write(sheet.file.read(5 * 1024 * 1024 + 1)[: 5 * 1024 * 1024])
            for img in images:
                fname = os.path.basename(img.filename or "")
                if not fname or fname.startswith(".") or not re.match(r"^[\w .()-]+\.(png|jpe?g|webp)$", fname, re.I):
                    raise HTTPException(status_code=422, detail="Bad image file name: " + fname[:60])
                data = img.file.read(m.MAX_IMAGE_BYTES + 1)
                if len(data) > m.MAX_IMAGE_BYTES:
                    raise HTTPException(status_code=422, detail=fname + " is larger than 30 MB")
                with open(os.path.join(work, fname), "wb") as f:
                    f.write(data)
            try:
                rows = imp.read_rows(os.path.join(work, "designs.xlsx"))
            except Exception:
                raise HTTPException(status_code=422, detail="Could not read the Excel file (use the template columns)")
            if not rows:
                raise HTTPException(status_code=422, detail="The Excel sheet has no data rows")
            with psycopg.connect(host=os.getenv("DB_HOST"), port=os.getenv("DB_PORT", "5432"), dbname=os.getenv("DB_NAME"),
                                 user=os.getenv("DB_USER"), password=os.getenv("DB_PASSWORD")) as conn:
                errors, plans = imp.check_rows(rows, work, imp.load_lookups(conn.cursor()), create_categories, allow_opaque)
                if errors:
                    return {"ok": False, "imported": 0,
                            "rows": [{"row": r, "result": "error", "detail": msg} for r, msg in errors]}
                if dry_run:
                    return {"ok": True, "dry_run": True, "imported": 0, "rows": [
                        {"row": p["row"], "result": "would skip" if p["skip"] else "would import",
                         "detail": p["skip"] or " | ".join(p["warnings"])} for p in plans]}
                results = imp.save_all(conn, plans)
            return {"ok": True, "dry_run": False, "imported": sum(1 for r in results if r[1] == "imported"),
                    "rows": [{"row": r[0], "result": r[1], "detail": r[2]} for r in results]}
        finally:
            shutil.rmtree(work, ignore_errors=True)
