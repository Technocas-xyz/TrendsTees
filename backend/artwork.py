"""Artwork quality check, shared by the admin upload (main.py) and the import script.

Returns a list of warning texts (empty = fine):
  - the file is not a PNG, or the PNG has no transparency (no alpha, or alpha fully opaque)
  - the width is below 3000 px
  - the file is larger than 15 MB
"""
from io import BytesIO

from PIL import Image

MIN_WIDTH = 3000
WARN_BYTES = 15 * 1024 * 1024


def check_artwork(data):
    warnings = []
    if len(data) > WARN_BYTES:
        warnings.append("The file is larger than 15 MB (%.1f MB)." % (len(data) / 1024 / 1024))
    try:
        img = Image.open(BytesIO(data))
        is_png = img.format == "PNG"
        width = img.width
        has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
        transparent = False
        if has_alpha:
            # at least one pixel must be (partly) transparent
            transparent = img.convert("RGBA").getchannel("A").getextrema()[0] < 255
    except Exception:
        return warnings + ["The image could not be read."]
    if not is_png:
        warnings.append("Not a PNG: only PNG files can have a transparent background.")
    elif not has_alpha:
        warnings.append("No transparency: the PNG has no alpha channel.")
    elif not transparent:
        warnings.append("No transparency: the alpha channel is fully opaque.")
    if width < MIN_WIDTH:
        warnings.append("Width is %d px; at least %d px is recommended for printing." % (width, MIN_WIDTH))
    return warnings
