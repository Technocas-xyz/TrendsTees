# Artwork tone: is a design mostly white (light), mostly black (dark), or colorful (mixed)?
# The storefront hides shirt colors the artwork would disappear on:
#   light -> no white / light shirts      dark -> no black / navy shirts      mixed -> every color
#
# The tone is measured once from the design's preview image (Pillow) and saved in designs.art_tone.
# When the preview image changes, art_tone_file_id no longer matches and the tone is measured again.
# The admin can override it per design (designs.art_tone_override: light / dark / all).

import json
import os
import threading
import time

from fastapi import Request
from PIL import Image, ImageChops, ImageDraw
from pydantic import BaseModel

import main as m


def measure_tone(path):
    # Returns (tone, main color "#rrggbb") from the visible (non-transparent) pixels of a small copy
    # of the image. The main color is the average color; the shop picks a card shirt color that
    # stands out from it.
    with Image.open(path) as im:
        im = im.convert("RGBA")
        im.thumbnail((200, 200))
        pixels = [p for p in getattr(im, "get_flattened_data", im.getdata)() if p[3] > 128]
    if not pixels:
        return "mixed", None
    n = len(pixels)
    main = "#%02x%02x%02x" % tuple(round(sum(p[i] for p in pixels) / n) for i in range(3))
    return tone_of(pixels), main, palette_of(pixels)


def palette_of(pixels):
    # The artwork's main colors: up to 12 colors with their share of the artwork, as JSON
    # [["#rrggbb", 0.31], ...]. The shop checks every shirt color against them: a shirt color close
    # to a big part of the artwork hides that part, so it is not offered; the best one is shown first.
    strip = Image.new("RGB", (len(pixels), 1))
    strip.putdata([p[:3] for p in pixels])
    small = strip.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
    pal = small.getpalette()
    counts = sorted(small.getcolors(), reverse=True)
    out = [["#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]), round(c / len(pixels), 3)] for c, i in counts if c / len(pixels) >= 0.01]
    return json.dumps(out)


def tone_of(pixels):
    light = dark = 0
    for r, g, b, _ in pixels:
        brightness = 0.299 * r + 0.587 * g + 0.114 * b   # 0 = black, 255 = white
        if brightness > 200:
            light += 1
        elif brightness < 60:
            dark += 1
    light, dark = light / len(pixels), dark / len(pixels)
    # 30% or more black (black text, black line art): hide black / navy shirts, the black would disappear.
    # Mostly white with little black: hide white / light shirts.
    if dark >= 0.3:
        return "dark"
    if light >= 0.4 and dark < 0.15:
        return "light"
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
            tone, main, palette = measure_tone(path)
        except Exception as e:   # missing or unreadable file: show every color
            print("ART TONE:", row["design_id"], repr(e))
            tone, main, palette = "mixed", None, None
        cursor.execute("UPDATE designs SET art_tone = %s, art_color = %s, art_palette = %s, art_tone_file_id = %s "
                       "WHERE design_id = %s", (tone, main, palette, row["preview_file_id"], row["design_id"]))


# ---------------------------------------------------------------------------------------------
# White background removal
# Many artworks are saved with a solid white background instead of a transparent one, which shows
# as a white box on colored shirts. The white that touches the image border is made transparent
# (white inside the artwork, like eyes or text, is kept). The original file stays as it is; the
# design gets a new "-nobg.png" file. Files that were checked get files.background_type set, so
# each file is looked at only once.

def remove_white_background(path):
    # Returns the image with a transparent background, or None when it already has one / is not white
    with Image.open(path) as im:
        im = im.convert("RGBA")
    w, h = im.size
    border = ([(x, 0) for x in range(0, w, 4)] + [(x, h - 1) for x in range(0, w, 4)] +
              [(0, y) for y in range(0, h, 4)] + [(w - 1, y) for y in range(0, h, 4)])
    px = im.load()
    clear = sum(1 for p in border if px[p][3] < 30)
    white = sum(1 for p in border if px[p][3] >= 30 and min(px[p][:3]) > 235)
    if clear > len(border) * 0.5 or white < len(border) * 0.85:
        return None
    # Flood fill the white from every white border point, then make the filled pixels transparent
    mark = (255, 0, 254)
    rgb = Image.new("RGB", im.size, (255, 255, 255))
    rgb.paste(im, mask=im.getchannel("A"))
    if any(rgb.getpixel(p) == mark for p in border):
        return None
    for p in border:
        if rgb.getpixel(p) != mark and min(rgb.getpixel(p)) > 235:
            ImageDraw.floodfill(rgb, p, mark, thresh=40)
    # keep = 255 where the pixel is not the fill color, 0 where it is
    diff = ImageChops.difference(rgb, Image.new("RGB", im.size, mark)).convert("L")
    keep = diff.point(lambda v: 255 if v > 0 else 0)
    im.putalpha(ImageChops.darker(im.getchannel("A"), keep))
    return im


def clean_backgrounds(cursor, design_id=None):
    cursor.execute("""
        SELECT d.design_id, d.artwork_file_id, d.preview_file_id, f.storage_key, f.uploaded_by_user_id
        FROM designs d JOIN files f ON f.file_id = d.preview_file_id
        WHERE f.background_type IS NULL
          AND (%s::bigint IS NULL OR d.design_id = %s)
        LIMIT 100""", (design_id, design_id))
    for row in cursor.fetchall():
        path = os.path.join(m.MEDIA_DIR, row["storage_key"])
        try:
            clean = remove_white_background(path)
        except Exception as e:   # missing or unreadable file: leave it
            print("BACKGROUND:", row["design_id"], repr(e))
            clean = None
        if clean is None:
            cursor.execute("UPDATE files SET background_type = 'kept' WHERE file_id = %s", (row["preview_file_id"],))
            continue
        key = row["storage_key"].rsplit(".", 1)[0] + "-nobg.png"
        clean.save(os.path.join(m.MEDIA_DIR, key), optimize=True)
        cursor.execute("""
            INSERT INTO files (uploaded_by_user_id, file_kind, original_name, storage_key, mime_type,
                               file_size_bytes, width_px, height_px, background_type)
            VALUES (%s, 'artwork', %s, %s, 'image/png', %s, %s, %s, 'transparent')
            ON CONFLICT (storage_key) DO UPDATE SET file_size_bytes = EXCLUDED.file_size_bytes
            RETURNING file_id""",
            (row["uploaded_by_user_id"], os.path.basename(key), key,
             os.path.getsize(os.path.join(m.MEDIA_DIR, key)), clean.width, clean.height))
        new_id = cursor.fetchone()["file_id"]
        cursor.execute("UPDATE files SET background_type = 'white' WHERE file_id = %s", (row["preview_file_id"],))
        # The print file changes too when it was the same image
        cursor.execute("""UPDATE designs SET preview_file_id = %s,
                              artwork_file_id = CASE WHEN artwork_file_id = %s THEN %s ELSE artwork_file_id END
                          WHERE design_id = %s""",
                       (new_id, row["preview_file_id"], new_id, row["design_id"]))
        print("BACKGROUND removed:", row["design_id"], key)


def refresh_all():
    try:
        with m.get_connection() as conn:
            with conn.cursor() as cursor:
                clean_backgrounds(cursor)
            conn.commit()
            with conn.cursor() as cursor:
                refresh_tones(cursor)
    except Exception as e:
        print("ART TONE refresh failed:", repr(e))


def refresh_loop():
    # New uploads get cleaned within a couple of minutes (and right away when their page is opened)
    while True:
        refresh_all()
        time.sleep(120)


class ArtToneBody(BaseModel):
    override: str | None = None   # None = automatic, or 'light' / 'dark' / 'all'


def register(app):
    # Measure all designs in the background when the backend starts (new designs: on their first view)
    threading.Thread(target=refresh_loop, daemon=True).start()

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
