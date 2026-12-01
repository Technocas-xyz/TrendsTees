"""
TrendsTees - bulk design import from an Excel file + an images folder

Folder example:
    E:\\new_designs\\
        designs.xlsx        (columns: image_file, title, description, interest,
                             niche, tags, products, status)
        puzzle_bird.png
        retro_cat.jpg

Run (inside the backend folder, venv on):
    python import_designs.py "E:\\new_designs"                  -> check + import
    python import_designs.py "E:\\new_designs" --dry-run        -> sirf check, kuch save nahi
    python import_designs.py "E:\\new_designs" --create-categories
                                    -> Excel mein naya interest/niche ho to bana do
    python import_designs.py "E:\\new_designs" --allow-opaque
                                    -> artwork warning wali rows bhi import karo

Rules:
  - Pehle SAARI rows check hoti hain. Ek bhi galti = kuch save nahi hota.
  - Same image dobara import ho to "already imported" (skip), error nahi.
    Isliye script dobara chalana safe hai.
  - Har row ka result folder mein "import_report.csv" mein likha jata hai.
  - Artwork check: PNG ho, transparency ho, width >= 3000px, size <= 15MB. Warning wali row skip hoti hai
    (report mein warning likhi hoti hai), jab tak --allow-opaque na lagao.
"""

import argparse
import csv
import hashlib
import os
import re
import shutil
import sys
import uuid

import psycopg
from dotenv import load_dotenv
from openpyxl import load_workbook
from artwork import check_artwork

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEDIA_DIR = os.path.join(BASE_DIR, "media")
MAX_IMAGE_BYTES = 30 * 1024 * 1024  # hard limit (same as the admin upload); check_artwork() warns above 15 MB
COLUMNS = ["image_file", "title", "description", "interest", "niche", "tags", "products", "status"]


# ---------- small helpers ----------

def clean(value):
    return "" if value is None else str(value).strip()


def make_slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("&", " ")).strip("-")


def detect_image(data):
    """Image ki asli type file ke pehle bytes se (naam se nahi). Returns (mime, ext) or None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", "png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg", "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def find_sheet_file(folder):
    files = [f for f in os.listdir(folder)
             if f.lower().endswith(".xlsx") and not f.startswith("~$")]  # ~$ = Excel ki temp file
    if len(files) != 1:
        sys.exit(f"Put exactly ONE .xlsx file in {folder} (found {len(files)}).")
    return os.path.join(folder, files[0])


def read_rows(xlsx_path):
    """Excel ki pehli sheet padho. Pehli row = column names (chhote-bade letters ka farq nahi)."""
    sheet = load_workbook(xlsx_path, read_only=True, data_only=True).worksheets[0]
    rows = sheet.iter_rows(values_only=True)
    header = [clean(h).lower().replace(" ", "_") for h in next(rows)]
    missing = [c for c in ("image_file", "title", "interest") if c not in header]
    if missing:
        sys.exit(f"Missing column(s) in Excel: {', '.join(missing)}. Expected: {', '.join(COLUMNS)}")

    result = []
    for number, values in enumerate(rows, start=2):  # Excel row 2 = pehli data row
        row = {name: clean(values[i]) if i < len(values) else "" for i, name in enumerate(header)}
        if any(row.values()):  # khaali rows chhod do
            row["_row"] = number
            result.append(row)
    return result


# ---------- step 1: check everything (nothing is saved here) ----------

def load_lookups(cur):
    cur.execute("""SELECT category_id, parent_category_id, lower(category_name), lower(category_slug)
                   FROM categories WHERE category_status <> 'hidden' OR category_status IS NULL""")
    interests, niches = {}, {}
    for cid, parent, name, slug in cur.fetchall():
        if parent is None:
            interests[name] = interests[slug] = cid
        else:
            niches[(parent, name)] = niches[(parent, slug)] = cid

    cur.execute("SELECT product_id, product_type, lower(product_name) FROM products WHERE product_status = 'active'")
    products = {}
    for pid, ptype, pname in cur.fetchall():
        products[ptype] = products[pname] = pid
    all_products = sorted(set(products.values()))

    cur.execute("SELECT fingerprint_value, title FROM designs WHERE fingerprint_value IS NOT NULL")
    existing = dict(cur.fetchall())
    return interests, niches, products, all_products, existing


def check_rows(rows, folder, lookups, create_categories, allow_opaque=False):
    interests, niches, products, all_products, existing = lookups
    errors, plans, seen_hashes = [], [], {}

    for row in rows:
        r, problems = row["_row"], []

        # Image
        image_path = os.path.join(folder, row.get("image_file", ""))
        data = mime = ext = digest = None
        warnings = []
        if not row.get("image_file"):
            problems.append("image_file is empty")
        elif os.path.basename(row["image_file"]) != row["image_file"]:
            problems.append("image_file must be a file name only, not a path")
        elif not os.path.isfile(image_path):
            problems.append(f"image not found in folder: {row['image_file']}")
        else:
            with open(image_path, "rb") as f:
                data = f.read()
            kind = detect_image(data)
            if len(data) > MAX_IMAGE_BYTES:
                problems.append("image is bigger than 30 MB")
            elif not kind:
                problems.append("image is not a real PNG, JPEG or WEBP")
            else:
                mime, ext = kind
                digest = hashlib.sha256(data).hexdigest()
                warnings = check_artwork(data)

        # Text fields
        title = row.get("title", "")
        if not 1 <= len(title) <= 160:
            problems.append("title is required (max 160 characters)")
        description = row.get("description") or None
        if description and len(description) > 2000:
            problems.append("description is longer than 2000 characters")

        # Interest + niche
        interest_name = row.get("interest", "").lower()
        niche_name = row.get("niche", "").lower()
        interest_id = interests.get(interest_name) or interests.get(make_slug(interest_name))
        if not interest_name:
            problems.append("interest is required")
        elif not interest_id and not create_categories:
            problems.append(f"interest '{row['interest']}' does not exist (check spelling, or use --create-categories)")
        niche_id = None
        if niche_name and interest_id:
            niche_id = niches.get((interest_id, niche_name)) or niches.get((interest_id, make_slug(niche_name)))
            if not niche_id and not create_categories:
                problems.append(f"niche '{row['niche']}' does not exist under '{row['interest']}' (or use --create-categories)")

        # Tags
        tags = sorted({t.strip().lower() for t in row.get("tags", "").split(",") if t.strip()})
        if len(tags) > 15:
            problems.append("more than 15 tags")
        if any(len(t) > 40 for t in tags):
            problems.append("a tag is longer than 40 characters")

        # Products (khaali = saare active products)
        product_ids = []
        for name in [p.strip().lower() for p in row.get("products", "").split(",") if p.strip()]:
            pid = products.get(name) or products.get(name.replace("-", "").replace(" ", ""))
            if pid:
                product_ids.append(pid)
            else:
                problems.append(f"unknown product '{name}' (use: {', '.join(sorted(k for k in products if k.isidentifier()))})")
        product_ids = sorted(set(product_ids)) or all_products
        if not product_ids:
            problems.append("no active products in the database")

        status = (row.get("status") or "draft").lower()
        if status not in ("draft", "published"):
            problems.append("status must be draft or published")

        # Duplicates
        skip_reason = None
        if warnings and not allow_opaque:
            skip_reason = "artwork warnings (use --allow-opaque to import anyway): " + " | ".join(warnings)
        if digest:
            if digest in existing:
                skip_reason = f"already imported as '{existing[digest]}'"
            elif digest in seen_hashes:
                problems.append(f"same image as row {seen_hashes[digest]}")
            else:
                seen_hashes[digest] = r

        if problems:
            errors.append((r, "; ".join(problems)))
            continue
        plans.append(dict(row=r, image_file=row["image_file"], data=data, mime=mime, ext=ext,
                          digest=digest, title=title, description=description,
                          interest=row["interest"], niche=row.get("niche", ""),
                          interest_id=interest_id, niche_id=niche_id, tags=tags,
                          product_ids=product_ids, status=status, skip=skip_reason, warnings=warnings))
    return errors, plans


# ---------- step 2: save (one transaction) ----------

def get_or_create_category(cur, name, parent_id):
    slug = make_slug(name) if parent_id is None else None
    if parent_id is not None:
        cur.execute("SELECT category_slug FROM categories WHERE category_id = %s", (parent_id,))
        slug = cur.fetchone()[0] + "-" + make_slug(name)  # niche slug: animals-birds (unique)
    cur.execute("SELECT category_id FROM categories WHERE lower(category_slug) = %s", (slug,))
    found = cur.fetchone()
    if found:
        return found[0]
    cur.execute("""INSERT INTO categories (parent_category_id, category_name, category_slug,
                                           description, category_status)
                   VALUES (%s, %s, %s, %s, 'active') RETURNING category_id""",
                (parent_id, name.strip(), slug, name.strip() + " designs"))
    print(f"  + created {'niche' if parent_id else 'interest'}: {name}")
    return cur.fetchone()[0]


def front_print_area(cur, product_id):
    cur.execute("SELECT print_area_id FROM product_print_areas WHERE product_id = %s AND area_code = 'front'",
                (product_id,))
    row = cur.fetchone()
    if row:
        return row[0]
    cur.execute("""INSERT INTO product_print_areas (product_id, area_code, area_name, max_width_in,
                                                    max_height_in, preview_x_percent, preview_y_percent)
                   VALUES (%s, 'front', 'Front', 12, 16, 50, 40) RETURNING print_area_id""", (product_id,))
    return cur.fetchone()[0]


def save_all(conn, plans):
    saved_files = []  # agar beech mein error aaye to copy ki hui images wapas delete karni hain
    results = []
    out_dir = os.path.join(MEDIA_DIR, "designs", "own")
    os.makedirs(out_dir, exist_ok=True)
    try:
        with conn.transaction():
            cur = conn.cursor()
            cur.execute("""SELECT ur.user_id FROM user_roles ur WHERE ur.role_code = 'admin'
                           AND ur.revoked_at IS NULL ORDER BY ur.user_id LIMIT 1""")
            admin = cur.fetchone()
            if not admin:
                sys.exit("No Super Admin in the database. Create one first (python create_admin.py).")
            admin_id = admin[0]

            for p in plans:
                if p["skip"]:
                    results.append((p["row"], "skipped", p["skip"], ""))
                    continue

                interest_id = p["interest_id"] or get_or_create_category(cur, p["interest"], None)
                category_id = interest_id
                if p["niche"]:
                    category_id = p["niche_id"] or get_or_create_category(cur, p["niche"], interest_id)

                # Image copy: naya random naam (upload ka naam path mein kabhi nahi)
                storage_name = f"{uuid.uuid4().hex}.{p['ext']}"
                target = os.path.join(out_dir, storage_name)
                with open(target, "wb") as f:
                    f.write(p["data"])
                saved_files.append(target)
                storage_key = f"designs/own/{storage_name}"

                cur.execute("""INSERT INTO files (uploaded_by_user_id, file_kind, original_name, storage_key,
                                                  mime_type, file_size_bytes, scan_status)
                               VALUES (%s, 'artwork', %s, %s, %s, %s, 'pending') RETURNING file_id""",
                            (admin_id, p["image_file"][:255], storage_key, p["mime"], len(p["data"])))
                file_id = cur.fetchone()[0]

                published = p["status"] == "published"
                cur.execute("""INSERT INTO designs (uploaded_by_user_id, category_id, title, description,
                                   artwork_file_id, preview_file_id, background_type, rights_status,
                                   design_status, first_published_at, last_published_at,
                                   source_platform, fingerprint_method, fingerprint_value)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, 'original', %s,
                                       CASE WHEN %s THEN now() END, CASE WHEN %s THEN now() END,
                                       'own', 'sha256', %s)
                               RETURNING design_id, public_design_code""",
                            (admin_id, category_id, p["title"], p["description"], file_id, file_id,
                             "transparent" if p["ext"] == "png" else "light", p["status"],
                             published, published, p["digest"]))
                design_id, code = cur.fetchone()

                for tag in p["tags"]:
                    cur.execute("SELECT tag_id FROM tags WHERE lower(tag_name) = %s", (tag,))
                    found = cur.fetchone()
                    if found:
                        tag_id = found[0]
                    else:
                        cur.execute("INSERT INTO tags (tag_name) VALUES (%s) RETURNING tag_id", (tag,))
                        tag_id = cur.fetchone()[0]
                    cur.execute("INSERT INTO design_tags (design_id, tag_id, tag_source) VALUES (%s, %s, 'manual')",
                                (design_id, tag_id))
                    cur.execute("UPDATE tags SET usage_count = usage_count + 1, updated_at = now() WHERE tag_id = %s",
                                (tag_id,))

                for product_id in p["product_ids"]:
                    cur.execute("""INSERT INTO design_product_settings (design_id, product_id, print_area_id,
                                       is_enabled, placement_x_percent, placement_y_percent, scale_percent,
                                       mockup_status)
                                   VALUES (%s, %s, %s, true, 50, 0, 80, 'pending')""",
                                (design_id, product_id, front_print_area(cur, product_id)))

                details = p["status"] + (" | artwork warnings: " + " | ".join(p["warnings"]) if p["warnings"] else "")
                results.append((p["row"], "imported", details, str(code)))
    except BaseException:
        for path in saved_files:  # database rollback hua, to images bhi hata do
            if os.path.exists(path):
                os.remove(path)
        raise
    return results


def write_report(folder, rows):
    path = os.path.join(folder, "import_report.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig = Excel sahi khole
        writer = csv.writer(f)
        writer.writerow(["excel_row", "result", "details", "design_code"])
        writer.writerows(sorted(rows))
    return path


def main():
    parser = argparse.ArgumentParser(description="Import designs from an Excel file + images folder")
    parser.add_argument("folder")
    parser.add_argument("--dry-run", action="store_true", help="only check, save nothing")
    parser.add_argument("--allow-opaque", action="store_true",
                        help="import images even when the artwork check has warnings (not a PNG, no transparency, narrow, big)")
    parser.add_argument("--create-categories", action="store_true",
                        help="create interests/niches from the Excel that don't exist yet")
    args = parser.parse_args()

    folder = os.path.abspath(args.folder)
    if not os.path.isdir(folder):
        sys.exit(f"Folder not found: {folder}")
    load_dotenv(os.path.join(BASE_DIR, ".env"))

    rows = read_rows(find_sheet_file(folder))
    print(f"Rows in Excel: {len(rows)}")
    if not rows:
        sys.exit("The Excel sheet has no data rows.")

    with psycopg.connect(host=os.getenv("DB_HOST"), port=os.getenv("DB_PORT", "5432"),
                         dbname=os.getenv("DB_NAME"), user=os.getenv("DB_USER"),
                         password=os.getenv("DB_PASSWORD")) as conn:
        errors, plans = check_rows(rows, folder, load_lookups(conn.cursor()), args.create_categories, args.allow_opaque)

        if errors:
            report = write_report(folder, [(r, "ERROR", msg, "") for r, msg in errors])
            print(f"\n{len(errors)} row(s) have problems. NOTHING was imported:")
            for r, msg in errors[:20]:
                print(f"  row {r}: {msg}")
            sys.exit(f"\nFix the Excel/images and run again. Full list: {report}")

        new = sum(1 for p in plans if not p["skip"])
        skipped = [p for p in plans if p["skip"]]
        warned = sum(1 for p in plans if p["warnings"])
        print(f"Check OK: {new} to import, {len(skipped)} skipped (already imported or artwork warnings); {warned} with artwork warnings.")
        if args.dry_run:
            report = write_report(folder, [
                (p["row"], "would skip" if p["skip"] else "would import",
                 p["skip"] or " | ".join(p["warnings"]), "") for p in plans])
            print(f"Dry run: nothing saved. Report: {report}")
            return

        results = save_all(conn, plans)

    report = write_report(folder, results)
    print(f"Done. Imported {sum(1 for r in results if r[1] == 'imported')} design(s), skipped {sum(1 for r in results if r[1] == 'skipped')}. Report: {report}")


if __name__ == "__main__":
    main()
