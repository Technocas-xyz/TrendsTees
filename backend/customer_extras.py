"""
PrintSteez - customer extras: wishlist saved to the account, address book, the A-Z directory (/find)
and the data for sitemap.xml. main.py calls register(app) at the very end.
"""

import os
import threading
import uuid

import psycopg
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel, Field

import main as m


class WishlistMerge(BaseModel):
    codes: list[str] = Field(default_factory=list, max_length=200)


class AddressBody(BaseModel):
    # Same limits as the user_addresses columns
    address_label: str = Field(default="Home", min_length=1, max_length=60)
    recipient_name: str = Field(min_length=1, max_length=150)
    phone_number: str = Field(default="", max_length=40)
    line_1: str = Field(min_length=1, max_length=200)
    line_2: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    state_region: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(min_length=3, max_length=30)
    country_code: str = Field(default="US", min_length=2, max_length=2)
    is_default_shipping: bool = False


MAX_ADDRESSES = 10


def logged_in(request):
    user = m.get_current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user


def clean_codes(codes):
    out = []
    for c in codes:
        try:
            v = str(uuid.UUID(str(c).strip()))
        except ValueError:
            continue  # old or broken entries in a browser wishlist are ignored
        if v not in out:
            out.append(v)
    return out


def register(app):
    get_connection, db_error_503 = m.get_connection, m.db_error_503
    register_thumbs(app)

    # ===================== wishlist (favorites table) =====================

    def wishlist_codes(cur, user_id):
        cur.execute("""SELECT d.public_design_code FROM favorites f JOIN designs d ON d.design_id = f.design_id
                       WHERE f.user_id = %s AND f.removed_at IS NULL AND d.deleted_at IS NULL
                       ORDER BY f.saved_at DESC""", (user_id,))
        return [str(r["public_design_code"]) for r in cur.fetchall()]

    def add_favorites(cur, user_id, codes):
        if not codes:
            return
        cur.execute("""INSERT INTO favorites (user_id, design_id)
                       SELECT %s, d.design_id FROM designs d
                       WHERE d.public_design_code = ANY(%s::uuid[]) AND d.design_status = 'published'
                         AND NOT EXISTS (SELECT 1 FROM favorites f WHERE f.user_id = %s AND f.design_id = d.design_id
                                         AND f.removed_at IS NULL)""", (user_id, codes, user_id))

    @app.get("/me/wishlist")
    def my_wishlist(request: Request):
        user = logged_in(request)
        try:
            with get_connection() as conn, conn.cursor() as cur:
                return {"codes": wishlist_codes(cur, user["user_id"])}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/me/wishlist/merge")
    def merge_wishlist(body: WishlistMerge, request: Request):
        # After login: the browser's wishlist is added to the account, the combined list comes back
        user = logged_in(request)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                add_favorites(cur, user["user_id"], clean_codes(body.codes))
                return {"codes": wishlist_codes(cur, user["user_id"])}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.put("/me/wishlist/{code}")
    def add_to_wishlist(code: uuid.UUID, request: Request):
        user = logged_in(request)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                add_favorites(cur, user["user_id"], [str(code)])
                return {"codes": wishlist_codes(cur, user["user_id"])}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.delete("/me/wishlist/{code}")
    def remove_from_wishlist(code: uuid.UUID, request: Request):
        user = logged_in(request)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("""UPDATE favorites f SET removed_at = now() FROM designs d
                               WHERE f.design_id = d.design_id AND d.public_design_code = %s
                                 AND f.user_id = %s AND f.removed_at IS NULL""", (code, user["user_id"]))
                return {"codes": wishlist_codes(cur, user["user_id"])}
        except psycopg.Error as e:
            raise db_error_503(e)

    # ===================== address book =====================

    ADDRESS_COLS = """address_id, address_label, recipient_name, phone_number, line_1, line_2, city, state_region,
                      postal_code, country_code, is_default_shipping"""

    def list_addresses(cur, user_id):
        cur.execute(f"SELECT {ADDRESS_COLS} FROM user_addresses WHERE user_id = %s "
                    "ORDER BY is_default_shipping DESC, address_id", (user_id,))
        return cur.fetchall()

    def check_country(cur, code):
        cur.execute("SELECT 1 FROM countries WHERE country_code = %s AND is_shipping_enabled", (code.upper(),))
        if not cur.fetchone():
            raise HTTPException(status_code=422, detail="We don't ship to this country yet.")

    def values(body):
        return (body.address_label.strip(), body.recipient_name.strip(), body.phone_number.strip(), body.line_1.strip(),
                (body.line_2 or "").strip() or None, body.city.strip(), body.state_region.strip(),
                body.postal_code.strip(), body.country_code.upper())

    @app.get("/me/addresses")
    def my_addresses(request: Request):
        user = logged_in(request)
        try:
            with get_connection() as conn, conn.cursor() as cur:
                return list_addresses(cur, user["user_id"])
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.post("/me/addresses", status_code=201)
    def add_address(body: AddressBody, request: Request):
        user = logged_in(request)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                check_country(cur, body.country_code)
                cur.execute("SELECT COUNT(*) AS n FROM user_addresses WHERE user_id = %s", (user["user_id"],))
                n = cur.fetchone()["n"]
                if n >= MAX_ADDRESSES:
                    raise HTTPException(status_code=422, detail=f"You can save up to {MAX_ADDRESSES} addresses.")
                default = body.is_default_shipping or n == 0  # the first address is the default
                if default:
                    cur.execute("UPDATE user_addresses SET is_default_shipping = false WHERE user_id = %s", (user["user_id"],))
                cur.execute("""INSERT INTO user_addresses (user_id, address_label, recipient_name, phone_number, line_1, line_2,
                                   city, state_region, postal_code, country_code, is_default_shipping)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                            (user["user_id"],) + values(body) + (default,))
                return list_addresses(cur, user["user_id"])
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.put("/me/addresses/{address_id}")
    def edit_address(address_id: int, body: AddressBody, request: Request):
        user = logged_in(request)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                check_country(cur, body.country_code)
                if body.is_default_shipping:
                    cur.execute("UPDATE user_addresses SET is_default_shipping = false WHERE user_id = %s", (user["user_id"],))
                cur.execute("""UPDATE user_addresses SET address_label = %s, recipient_name = %s, phone_number = %s, line_1 = %s,
                                   line_2 = %s, city = %s, state_region = %s, postal_code = %s, country_code = %s,
                                   is_default_shipping = is_default_shipping OR %s, updated_at = now()
                               WHERE address_id = %s AND user_id = %s""",
                            values(body) + (body.is_default_shipping, address_id, user["user_id"]))
                if cur.rowcount == 0:
                    raise HTTPException(status_code=404, detail="Address not found")
                return list_addresses(cur, user["user_id"])
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.delete("/me/addresses/{address_id}")
    def delete_address(address_id: int, request: Request):
        user = logged_in(request)
        try:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("DELETE FROM user_addresses WHERE address_id = %s AND user_id = %s RETURNING is_default_shipping",
                            (address_id, user["user_id"]))
                row = cur.fetchone()
                if row is None:
                    raise HTTPException(status_code=404, detail="Address not found")
                if row["is_default_shipping"]:  # another address becomes the default
                    cur.execute("""UPDATE user_addresses SET is_default_shipping = true WHERE address_id =
                                   (SELECT address_id FROM user_addresses WHERE user_id = %s ORDER BY address_id LIMIT 1)""",
                                (user["user_id"],))
                return list_addresses(cur, user["user_id"])
        except psycopg.Error as e:
            raise db_error_503(e)

    # ===================== /find directory and sitemap data =====================

    @app.get("/directory")
    def directory():
        # Every active interest with its niches, every active collection and the most used tags
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute("""SELECT c.category_id, c.parent_category_id, c.category_name, c.category_slug,
                                      (SELECT COUNT(*) FROM designs d JOIN categories dc ON dc.category_id = d.category_id
                                        WHERE d.design_status = 'published'
                                          AND (dc.category_id = c.category_id OR dc.parent_category_id = c.category_id)) AS designs
                               FROM categories c WHERE c.category_status = 'active' ORDER BY c.category_name""")
                rows = cur.fetchall()
                interests = [{"name": r["category_name"], "slug": r["category_slug"], "designs": r["designs"],
                              "niches": [{"name": n["category_name"], "slug": n["category_slug"], "designs": n["designs"]}
                                         for n in rows if n["parent_category_id"] == r["category_id"]]}
                             for r in rows if r["parent_category_id"] is None]
                cur.execute("""SELECT collection_name AS name, collection_slug AS slug FROM collections
                               WHERE collection_status = 'active' ORDER BY collection_name""")
                collections = cur.fetchall()
                cur.execute("""SELECT t.tag_name AS tag, COUNT(*) AS designs FROM design_tags dt
                               JOIN tags t ON t.tag_id = dt.tag_id JOIN designs d ON d.design_id = dt.design_id
                               WHERE d.design_status = 'published' GROUP BY t.tag_name
                               ORDER BY COUNT(*) DESC, t.tag_name LIMIT 150""")
                return {"interests": interests, "collections": collections, "tags": cur.fetchall()}
        except psycopg.Error as e:
            raise db_error_503(e)

    @app.get("/sitemap-data")
    def sitemap_data():
        # Used by the website's sitemap.xml: every public page that should be in Google
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute("""SELECT public_design_code AS code, GREATEST(updated_at, last_published_at) AS updated
                               FROM designs WHERE design_status = 'published' AND deleted_at IS NULL
                               ORDER BY design_id DESC LIMIT 45000""")
                designs = cur.fetchall()
                cur.execute("SELECT category_slug AS slug, parent_category_id IS NULL AS interest FROM categories WHERE category_status = 'active'")
                categories = cur.fetchall()
                cur.execute("SELECT collection_slug AS slug FROM collections WHERE collection_status = 'active'")
                return {"designs": designs, "categories": categories, "collections": [r["slug"] for r in cur.fetchall()]}
        except psycopg.Error as e:
            raise db_error_503(e)


# ===================== image thumbnails =====================
# Cards and the design page show a small WEBP copy instead of the full print file (which can be 3600 px / 10+ MB).
# /media-thumb/800/designs/own/<file>.png -> media/thumbs/800/designs/own/<file>.png.webp, made once and then reused.
THUMB_WIDTHS = (400, 800, 1200, 2400)
THUMB_FOLDERS = ("designs/", "categories/", "collections/", "content/")
_thumb_lock = threading.Lock()


def register_thumbs(app):
    @app.get("/media-thumb/{width}/{key:path}")
    def media_thumb(width: int, key: str):
        if width not in THUMB_WIDTHS or not key.startswith(THUMB_FOLDERS) or ".." in key or "\\" in key:
            raise HTTPException(status_code=404, detail="Not found")
        media = os.path.realpath(m.MEDIA_DIR)
        src = os.path.realpath(os.path.join(media, key))
        if not src.startswith(media + os.sep) or not os.path.isfile(src):
            raise HTTPException(status_code=404, detail="Not found")
        out = os.path.join(media, "thumbs", str(width), key + ".webp")
        if not os.path.isfile(out):
            with _thumb_lock:
                if not os.path.isfile(out):
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    try:
                        with Image.open(src) as im:
                            im.thumbnail((width, width * 2))
                            if im.mode not in ("RGB", "RGBA"):
                                im = im.convert("RGBA")
                            tmp = out + ".tmp"
                            im.save(tmp, "WEBP", quality=82, method=4)
                            os.replace(tmp, out)
                    except Exception:
                        raise HTTPException(status_code=404, detail="Not an image")
        # file names are random and never reused, so browsers may keep the copy for a year
        return FileResponse(out, media_type="image/webp", headers={"Cache-Control": "public, max-age=31536000, immutable"})
