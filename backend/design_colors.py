# Artwork tone: is a design mostly white (light), mostly black (dark), or colorful (mixed)?
# The storefront hides shirt colors the artwork would disappear on:
#   light -> no white / light shirts      dark -> no black / navy shirts      mixed -> every color
#
# The tone is measured once from the design's preview image (Pillow) and saved in designs.art_tone.
# When the preview image changes, art_tone_file_id no longer matches and the tone is measured again.
# The admin can override it per design (designs.art_tone_override: light / dark / all).

import os
import threading

from fastapi import Request
from PIL import Image
from pydantic import BaseModel

import main as m


def measure_tone(path):
    # Look at the visible (non-transparent) pixels of a small copy of the image
    with Image.open(path) as im:
        im = im.convert("RGBA")
        im.thumbnail((200, 200))
        pixels = [p for p in getattr(im, "get_flattened_data", im.getdata)() if p[3] > 128]
    if not pixels:
        return "mixed"
    light = dark = 0
    for r, g, b, _ in pixels:
        brightness = 0.299 * r + 0.587 * g + 0.114 * b   # 0 = black, 255 = white
        if brightness > 200:
            light += 1
        elif brightness < 60:
            dark += 1
    if light / len(pixels) > 0.6:
        return "light"
    if dark / len(pixels) > 0.6:
        return "dark"
    return "mixed"


def refresh_tones(cursor, design_id=None):
    # Measure designs whose tone is missing or belongs to an older preview image
    cursor.execute("""
        SELECT d.design_id, d.preview_file_id, f.storage_key
        FROM designs d JOIN files f ON f.file_id = d.preview_file_id
        WHERE d.art_tone_file_id IS DISTINCT FROM d.preview_file_id
          AND (%s::bigint IS NULL OR d.design_id = %s)
        LIMIT 500""", (design_id, design_id))
    for row in cursor.fetchall():
        path = os.path.join(m.MEDIA_DIR, row["storage_key"])
        try:
            tone = measure_tone(path)
        except Exception as e:   # missing or unreadable file: show every color
            print("ART TONE:", row["design_id"], repr(e))
            tone = "mixed"
        cursor.execute("UPDATE designs SET art_tone = %s, art_tone_file_id = %s WHERE design_id = %s",
                       (tone, row["preview_file_id"], row["design_id"]))


def refresh_all():
    try:
        with m.get_connection() as conn:
            with conn.cursor() as cursor:
                refresh_tones(cursor)
    except Exception as e:
        print("ART TONE refresh failed:", repr(e))


class ArtToneBody(BaseModel):
    override: str | None = None   # None = automatic, or 'light' / 'dark' / 'all'


def register(app):
    # Measure all designs in the background when the backend starts (new designs: on their first view)
    threading.Thread(target=refresh_all, daemon=True).start()

    @app.put("/admin/designs/{code}/art-tone")
    def set_art_tone(code: str, body: ArtToneBody, request: Request):
        if body.override not in (None, "light", "dark", "all"):
            raise m.HTTPException(status_code=422, detail="override must be light, dark, all or empty")
        admin = m.require_permission(request, "designs.manage")
        try:
            with m.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("UPDATE designs SET art_tone_override = %s WHERE public_design_code::text = %s "
                                   "RETURNING design_id", (body.override, code))
                    row = cursor.fetchone()
                    if not row:
                        raise m.HTTPException(status_code=404, detail="Design not found")
                    m.write_audit(cursor, request, admin, "design_art_tone_set", row["design_id"],
                                  "Set the shirt colors of design " + code, {}, {"override": body.override},
                                  entity_type="design")
                    return {"ok": True}
        except m.psycopg.Error as e:
            raise m.db_error_503(e)
