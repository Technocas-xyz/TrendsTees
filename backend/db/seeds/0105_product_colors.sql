-- Product setup that needs the T-Shirt / Hoodie products from seed 0100/0101.
-- On a fresh install the migrations run BEFORE the seeds, so migrations 0012 (T-Shirt styles) and
-- 0016 (4XL/5XL, XS) found no products there. This seed repeats those steps (safe on an existing
-- database: nothing is added twice), then sets the real colors per product type.

-- ===== T-Shirt styles (same as migration 0012) =====
-- The existing products are the "Classic" style of their type
UPDATE public.products SET style_name = 'Classic', style_description = 'A customer-favorite everyday tee.'
WHERE product_code = 'TSHIRT001' AND style_name IS NULL;
UPDATE public.products SET style_name = 'Classic'
WHERE product_code IN ('HOODIE001','SWEAT001','TANK001','PANTS001') AND style_name IS NULL;

-- New T-Shirt styles. Price = Classic price + extra (change the prices in admin > Products & Stock).
INSERT INTO public.products (product_code, product_type, product_name, product_slug, description,
                             needs_color, needs_size, production_days_min, production_days_max, product_status,
                             style_name, style_description, style_order)
SELECT v.code, 'tshirt', v.style || ' T-Shirt', lower(replace(v.style, ' ', '-')) || '-t-shirt', v.descr,
       true, true, t.production_days_min, t.production_days_max, t.product_status, v.style, v.descr, v.ord
FROM public.products t
CROSS JOIN (VALUES
  ('TSHIRT_HEAVY',   'Heavyweight', 'Thick, sturdy cotton with a structured feel.', 1),
  ('TSHIRT_SOFT',    'Extra-Soft',  'Ultra-soft, lightweight fabric with a smooth hand.', 2),
  ('TSHIRT_STREET',  'Streetwear',  'Boxy oversized fit with dropped shoulders.', 3),
  ('TSHIRT_PREMIUM', 'Premium',     'Fine combed cotton with a fitted cut.', 4),
  ('TSHIRT_VNECK',   'V-Neck',      'Classic fit with a V-shaped neckline.', 5),
  ('TSHIRT_VINTAGE', 'Vintage',     'Garment-dyed for a soft, worn-in look.', 6),
  ('TSHIRT_ACTIVE',  'Active',      'Moisture-wicking performance fabric.', 7)
) AS v(code, style, descr, ord)
WHERE t.product_code = 'TSHIRT001'
ON CONFLICT DO NOTHING;

-- Same print area as the Classic tee
INSERT INTO public.product_print_areas (product_id, area_code, area_name, max_width_in, max_height_in, preview_x_percent, preview_y_percent)
SELECT p.product_id, a.area_code, a.area_name, a.max_width_in, a.max_height_in, a.preview_x_percent, a.preview_y_percent
FROM public.products p
JOIN public.products t ON t.product_code = 'TSHIRT001'
JOIN public.product_print_areas a ON a.product_id = t.product_id
WHERE p.product_code LIKE 'TSHIRT\_%'
ON CONFLICT DO NOTHING;

-- Same colors and sizes as the Classic tee, plus the style's extra price
INSERT INTO public.product_variants (product_id, sku, color_name, color_hex, size_code, size_name,
                                     base_product_cost, platform_amount, customer_price, variant_status)
SELECT p.product_id, p.product_code || '-' || cv.sku, cv.color_name, cv.color_hex, cv.size_code, cv.size_name,
       cv.base_product_cost, cv.platform_amount + x.extra, cv.customer_price + x.extra, cv.variant_status
FROM public.products p
JOIN (VALUES ('TSHIRT_HEAVY',3.00), ('TSHIRT_SOFT',2.00), ('TSHIRT_STREET',5.00), ('TSHIRT_PREMIUM',4.00),
             ('TSHIRT_VNECK',2.00), ('TSHIRT_VINTAGE',4.00), ('TSHIRT_ACTIVE',3.00)) AS x(code, extra)
  ON x.code = p.product_code
JOIN public.products t ON t.product_code = 'TSHIRT001'
JOIN public.product_variants cv ON cv.product_id = t.product_id AND cv.variant_status <> 'archived'
ON CONFLICT DO NOTHING;

-- Every design that has the Classic tee also gets the new styles, with the same placement
INSERT INTO public.design_product_settings (design_id, product_id, print_area_id, is_enabled,
                                           placement_x_percent, placement_y_percent, scale_percent, mockup_status)
SELECT s.design_id, p.product_id, pa.print_area_id, s.is_enabled,
       s.placement_x_percent, s.placement_y_percent, s.scale_percent, 'pending'
FROM public.design_product_settings s
JOIN public.products t ON t.product_id = s.product_id AND t.product_code = 'TSHIRT001'
JOIN public.products p ON p.product_code LIKE 'TSHIRT\_%'
JOIN public.product_print_areas pa ON pa.product_id = p.product_id AND pa.area_code = 'front'
ON CONFLICT DO NOTHING;

-- ===== Size ranges (same as migration 0016) =====
-- 4XL and 5XL for T-Shirts and Tank Tops
INSERT INTO public.product_variants (product_id, sku, color_name, color_hex, size_code, size_name,
                                     base_product_cost, platform_amount, customer_price, compare_at_price, variant_status)
SELECT v.product_id, regexp_replace(v.sku, '-3XL$', '') || '-' || s.code, v.color_name, v.color_hex, s.code, s.name,
       v.base_product_cost, v.platform_amount + s.extra, v.customer_price + s.extra,
       CASE WHEN v.compare_at_price IS NULL THEN NULL ELSE v.compare_at_price + s.extra END, v.variant_status
FROM public.product_variants v
JOIN public.products p ON p.product_id = v.product_id AND p.product_type::text IN ('tshirt', 'tank_top')
CROSS JOIN (VALUES ('4XL', '4X-Large', 2.00), ('5XL', '5X-Large', 4.00)) AS s(code, name, extra)
WHERE v.size_code = '3XL'
  AND NOT EXISTS (SELECT 1 FROM public.product_variants x
                  WHERE x.product_id = v.product_id AND x.color_name = v.color_name AND x.size_code = s.code)
ON CONFLICT DO NOTHING;

-- XS for Tank Tops
INSERT INTO public.product_variants (product_id, sku, color_name, color_hex, size_code, size_name,
                                     base_product_cost, platform_amount, customer_price, compare_at_price, variant_status)
SELECT v.product_id, regexp_replace(v.sku, '-S$', '') || '-XS', v.color_name, v.color_hex, 'XS', 'X-Small',
       v.base_product_cost, v.platform_amount, v.customer_price, v.compare_at_price, v.variant_status
FROM public.product_variants v
JOIN public.products p ON p.product_id = v.product_id AND p.product_type::text = 'tank_top'
WHERE v.size_code = 'S'
  AND NOT EXISTS (SELECT 1 FROM public.product_variants x
                  WHERE x.product_id = v.product_id AND x.color_name = v.color_name AND x.size_code = 'XS')
ON CONFLICT DO NOTHING;

-- ===== Real colors =====
-- Real colors per product type (from the supplier lists). Every T-Shirt style gets the T-Shirt colors.
-- New colors copy the prices of the product's Black variant in every size.
-- Colors not in the list are archived (kept for old orders, hidden from the shop).
-- Change prices or hide a color in admin > Products & Stock.
CREATE TEMP TABLE wanted_colors (product_type text, ord int, color_name text, color_hex text, code text);
INSERT INTO wanted_colors VALUES
  ('tshirt', 0, 'Black', '#111111', 'BLACK'),
  ('tshirt', 1, 'White', '#FFFFFF', 'WHITE'),
  ('tshirt', 2, 'Navy', '#1F2B45', 'NAVY'),
  ('tshirt', 3, 'Grey', '#9CA2AE', 'GREY'),
  ('tshirt', 4, 'Apricot', '#F4C7A0', 'APRICOT'),
  ('tshirt', 5, 'Blue', '#2464EA', 'BLUE'),
  ('tshirt', 6, 'Green', '#2F7D32', 'GREEN'),
  ('tshirt', 7, 'Rose Red', '#C2175B', 'ROSERED'),
  ('tshirt', 8, 'Orange', '#F97316', 'ORANGE'),
  ('tshirt', 9, 'Powder Blue', '#B2DEE7', 'POWDERBLUE'),
  ('tshirt', 10, 'Light Pink', '#F9BBD0', 'LIGHTPINK'),
  ('tshirt', 11, 'Maroon', '#7F1D1C', 'MAROON'),
  ('tshirt', 12, 'Sand', '#D6C3A5', 'SAND'),
  ('tshirt', 13, 'Natural', '#E7DFC8', 'NATURAL'),
  ('tshirt', 14, 'Chocolate', '#5C3317', 'CHOCOLATE'),
  ('tshirt', 15, 'Gold', '#D4A018', 'GOLD'),
  ('tshirt', 16, 'Red', '#D92727', 'RED'),
  ('tshirt', 17, 'Dark Heather', '#4C5564', 'DARKHEATHER'),
  ('tshirt', 18, 'Forest Green', '#15532E', 'FORESTGREEN'),
  ('tshirt', 19, 'Irish Green', '#009A44', 'IRISHGREEN'),
  ('tshirt', 20, 'Light Blue', '#85CFE8', 'LIGHTBLUE'),
  ('tshirt', 21, 'Military Green', '#4B5320', 'MILITARYGREEN'),
  ('tshirt', 22, 'Purple', '#7C23CD', 'PURPLE'),
  ('tshirt', 23, 'Royal Blue', '#4269E2', 'ROYALBLUE'),
  ('tshirt', 24, 'Sport Grey', '#B7B7B7', 'SPORTGREY'),
  ('tshirt', 25, 'Garnet', '#7E0804', 'GARNET'),
  ('tshirt', 26, 'Kiwi', '#8DB600', 'KIWI'),
  ('tshirt', 27, 'Charcoal', '#374550', 'CHARCOAL'),
  ('tshirt', 28, 'Graphite Heather', '#5C5D61', 'GRAPHITEHEATHER'),
  ('tshirt', 29, 'Midnight Navy', '#19196F', 'MIDNIGHTNAVY'),
  ('tshirt', 30, 'Ash', '#D7D3D0', 'ASH'),
  ('tshirt', 31, 'Yellow Haze', '#F3E5A8', 'YELLOWHAZE'),
  ('hoodie', 0, 'Black', '#111111', 'BLACK'),
  ('hoodie', 1, 'White', '#FFFFFF', 'WHITE'),
  ('hoodie', 2, 'Grey', '#9CA2AE', 'GREY'),
  ('hoodie', 3, 'Light Grey', '#D1D4DB', 'LIGHTGREY'),
  ('hoodie', 4, 'Dark Grey', '#555555', 'DARKGREY'),
  ('hoodie', 5, 'Charcoal', '#374550', 'CHARCOAL'),
  ('hoodie', 6, 'Sport Grey', '#B7B7B7', 'SPORTGREY'),
  ('hoodie', 7, 'Navy', '#1F2B45', 'NAVY'),
  ('hoodie', 8, 'Royal Blue', '#4269E2', 'ROYALBLUE'),
  ('hoodie', 9, 'Light Blue', '#85CFE8', 'LIGHTBLUE'),
  ('hoodie', 10, 'Purple', '#7C23CD', 'PURPLE'),
  ('hoodie', 11, 'Heliconia', '#E75480', 'HELICONIA'),
  ('hoodie', 12, 'Rose Red', '#C2175B', 'ROSERED'),
  ('hoodie', 13, 'Light Pink', '#F9BBD0', 'LIGHTPINK'),
  ('hoodie', 14, 'Red', '#D92727', 'RED'),
  ('hoodie', 15, 'Maroon', '#7F1D1C', 'MAROON'),
  ('hoodie', 16, 'Orange', '#F97316', 'ORANGE'),
  ('hoodie', 17, 'Daisy', '#F4D03E', 'DAISY'),
  ('hoodie', 18, 'Irish Green', '#009A44', 'IRISHGREEN'),
  ('hoodie', 19, 'Military Green', '#4B5320', 'MILITARYGREEN'),
  ('hoodie', 20, 'Sand', '#D6C3A5', 'SAND'),
  ('tank_top', 0, 'Black', '#111111', 'BLACK'),
  ('tank_top', 1, 'White', '#FFFFFF', 'WHITE'),
  ('tank_top', 2, 'Grey', '#9CA2AE', 'GREY'),
  ('tank_top', 3, 'Dark Grey', '#555555', 'DARKGREY'),
  ('tank_top', 4, 'Navy', '#1F2B45', 'NAVY'),
  ('tank_top', 5, 'Light Blue', '#85CFE8', 'LIGHTBLUE'),
  ('tank_top', 6, 'Purple', '#7C23CD', 'PURPLE'),
  ('tank_top', 7, 'Rose Red', '#C2175B', 'ROSERED'),
  ('tank_top', 8, 'Daisy', '#F4D03E', 'DAISY'),
  ('tank_top', 9, 'Apricot', '#F4C7A0', 'APRICOT'),
  ('tank_top', 10, 'Coffee', '#6E4E37', 'COFFEE'),
  ('sweatshirt', 0, 'Black', '#111111', 'BLACK'),
  ('sweatshirt', 1, 'White', '#FFFFFF', 'WHITE'),
  ('sweatshirt', 2, 'Grey', '#9CA2AE', 'GREY'),
  ('sweatshirt', 3, 'Sport Grey', '#B7B7B7', 'SPORTGREY'),
  ('sweatshirt', 4, 'Charcoal', '#374550', 'CHARCOAL'),
  ('sweatshirt', 5, 'Navy', '#1F2B45', 'NAVY'),
  ('sweatshirt', 6, 'Royal Blue', '#4269E2', 'ROYALBLUE'),
  ('sweatshirt', 7, 'Light Pink', '#F9BBD0', 'LIGHTPINK'),
  ('sweatshirt', 8, 'Rose Red', '#C2175B', 'ROSERED'),
  ('sweatshirt', 9, 'Red', '#D92727', 'RED'),
  ('sweatshirt', 10, 'Maroon', '#7F1D1C', 'MAROON'),
  ('sweatshirt', 11, 'Orange', '#F97316', 'ORANGE'),
  ('sweatshirt', 12, 'Apricot', '#F4C7A0', 'APRICOT'),
  ('sweatshirt', 13, 'Sand', '#D6C3A5', 'SAND'),
  ('sweatshirt', 14, 'Green', '#2F7D32', 'GREEN'),
  ('sweatshirt', 15, 'Military Green', '#4B5320', 'MILITARYGREEN'),
  ('sweatpants', 0, 'Black', '#111111', 'BLACK'),
  ('sweatpants', 1, 'Blue', '#2464EA', 'BLUE'),
  ('sweatpants', 2, 'Grey', '#9CA2AE', 'GREY'),
  ('sweatpants', 3, 'White', '#FFFFFF', 'WHITE'),
  ('long_sleeve', 0, 'Black', '#111111', 'BLACK'),
  ('long_sleeve', 1, 'White', '#FFFFFF', 'WHITE'),
  ('long_sleeve', 2, 'Grey', '#9CA2AE', 'GREY'),
  ('long_sleeve', 3, 'Athletic Heather', '#B3B4B6', 'ATHLETICHEATHER'),
  ('long_sleeve', 4, 'Dark Grey Heather', '#3F444A', 'DARKGREYHEATHER'),
  ('long_sleeve', 5, 'Navy', '#1F2B45', 'NAVY'),
  ('long_sleeve', 6, 'Purple', '#7C23CD', 'PURPLE'),
  ('long_sleeve', 7, 'Rose Red', '#C2175B', 'ROSERED'),
  ('long_sleeve', 8, 'Red', '#D92727', 'RED'),
  ('long_sleeve', 9, 'Apricot', '#F4C7A0', 'APRICOT');

-- 1) Archive colors that are not in the list for that product type
UPDATE public.product_variants v SET variant_status = 'archived'
FROM public.products p
WHERE p.product_id = v.product_id AND v.variant_status <> 'archived'
  AND NOT EXISTS (SELECT 1 FROM wanted_colors w WHERE w.product_type = p.product_type::text AND w.color_name = v.color_name);

-- 2) Colors already there: new shade, and show them again if they were archived
UPDATE public.product_variants v SET color_hex = w.color_hex,
       variant_status = CASE WHEN v.variant_status = 'archived' THEN 'active' ELSE v.variant_status END
FROM public.products p, wanted_colors w
WHERE p.product_id = v.product_id AND w.product_type = p.product_type::text AND w.color_name = v.color_name;

-- 3) Missing colors: copy every size of the Black variant
INSERT INTO public.product_variants (product_id, sku, color_name, color_hex, size_code, size_name,
                                     base_product_cost, platform_amount, customer_price, compare_at_price, variant_status)
SELECT b.product_id, p.product_code || '-' || w.code || '-' || b.size_code, w.color_name, w.color_hex, b.size_code, b.size_name,
       b.base_product_cost, b.platform_amount, b.customer_price, b.compare_at_price, 'active'
FROM public.product_variants b
JOIN public.products p ON p.product_id = b.product_id
JOIN wanted_colors w ON w.product_type = p.product_type::text
WHERE b.color_name = 'Black'
  AND NOT EXISTS (SELECT 1 FROM public.product_variants x
                  WHERE x.product_id = b.product_id AND x.color_name = w.color_name AND x.size_code = b.size_code)
ON CONFLICT DO NOTHING;

-- 4) Show the colors in the list order (Black first)
ALTER TABLE public.product_variants ADD COLUMN IF NOT EXISTS color_order int;
UPDATE public.product_variants v SET color_order = w.ord
FROM public.products p, wanted_colors w
WHERE p.product_id = v.product_id AND w.product_type = p.product_type::text AND w.color_name = v.color_name;
DROP TABLE wanted_colors;
