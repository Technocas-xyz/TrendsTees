-- More products (Sweatshirt, Tank Top, Sweatpants) and sale prices ("Save 19%").
-- The new products start as DRAFT: customers don't see them until the admin sets prices and switches them to Active
-- (admin > Products & Stock). Switching a product to Active enables it on every published design.

ALTER TABLE public.products DROP CONSTRAINT IF EXISTS chk_products_type;
ALTER TABLE public.products ADD CONSTRAINT chk_products_type
  CHECK (product_type IN ('tshirt','hoodie','sweatshirt','tank_top','sweatpants','top','mug','tote_bag','dtf_transfer','other'));

-- Sale price: the regular price shown crossed out next to customer_price (empty = no sale)
ALTER TABLE public.product_variants ADD COLUMN IF NOT EXISTS compare_at_price numeric(10,2);
ALTER TABLE public.product_variants DROP CONSTRAINT IF EXISTS chk_variants_compare_at;
ALTER TABLE public.product_variants ADD CONSTRAINT chk_variants_compare_at
  CHECK (compare_at_price IS NULL OR compare_at_price > customer_price);

INSERT INTO public.products (product_code, product_type, product_name, product_slug, description,
                             needs_color, needs_size, production_days_min, production_days_max, product_status)
VALUES
  ('SWEAT001', 'sweatshirt', 'Classic Sweatshirt', 'classic-sweatshirt', 'Cozy crewneck sweatshirt, printed to order.', true, true, 3, 5, 'draft'),
  ('TANK001',  'tank_top',   'Classic Tank Top',   'classic-tank-top',   'Lightweight sleeveless tank, printed to order.', true, true, 2, 4, 'draft'),
  ('PANTS001', 'sweatpants', 'Classic Sweatpants', 'classic-sweatpants', 'Comfy jogger sweatpants with a print on the left leg.', true, true, 3, 5, 'draft')
ON CONFLICT DO NOTHING;

-- Print areas: front for tops, left leg for sweatpants
INSERT INTO public.product_print_areas (product_id, area_code, area_name, max_width_in, max_height_in, preview_x_percent, preview_y_percent)
SELECT p.product_id, v.code, v.name, v.w, v.h, v.x, v.y
FROM public.products p
JOIN (VALUES ('SWEAT001','front','Front',12,14,50,38), ('TANK001','front','Front',10,14,50,40),
             ('PANTS001','left_leg','Left leg',4,10,35,30)) AS v(product_code, code, name, w, h, x, y)
  ON v.product_code = p.product_code
ON CONFLICT DO NOTHING;

-- Variants: the same 5 colors x S-3XL as tees and hoodies. Prices are placeholders: set the real ones in the admin.
INSERT INTO public.product_variants (product_id, sku, color_name, color_hex, size_code, size_name,
                                     base_product_cost, platform_amount, customer_price, variant_status)
SELECT p.product_id, pr.prefix || '-' || c.code || '-' || s.size_code, c.color_name, c.color_hex, s.size_code, s.size_name,
       0, pr.base_price + s.extra, pr.base_price + s.extra, 'active'
FROM public.products p
JOIN (VALUES ('SWEAT001','SW',32.00), ('TANK001','TK',18.00), ('PANTS001','SP',36.00)) AS pr(product_code, prefix, base_price)
  ON pr.product_code = p.product_code
CROSS JOIN (VALUES ('BLK','Black','#000000'), ('WHT','White','#FFFFFF'), ('NVY','Navy','#1F2A44'),
                   ('GRY','Heather Grey','#9EA3A8'), ('RED','Red','#C8102E')) AS c(code, color_name, color_hex)
CROSS JOIN (VALUES ('S','Small',0.00), ('M','Medium',0.00), ('L','Large',0.00), ('XL','X-Large',0.00),
                   ('2XL','2X-Large',2.00), ('3XL','3X-Large',4.00)) AS s(size_code, size_name, extra)
ON CONFLICT DO NOTHING;

-- Size guide for the new products (typical sizes; check them against your blanks). Sweatpants: waist (flat) and inseam.
UPDATE public.system_settings
SET setting_value = setting_value || '{
  "sweatshirt": [{"size":"S","chest":20,"length":27},{"size":"M","chest":22,"length":28},{"size":"L","chest":24,"length":29},
                 {"size":"XL","chest":26,"length":30},{"size":"2XL","chest":28,"length":31},{"size":"3XL","chest":30,"length":32}],
  "tank_top":   [{"size":"S","chest":18,"length":27},{"size":"M","chest":20,"length":28},{"size":"L","chest":22,"length":29},
                 {"size":"XL","chest":24,"length":30},{"size":"2XL","chest":26,"length":31},{"size":"3XL","chest":28,"length":32}],
  "sweatpants": [{"size":"S","chest":14,"length":30},{"size":"M","chest":15,"length":30.5},{"size":"L","chest":16,"length":31},
                 {"size":"XL","chest":17,"length":31.5},{"size":"2XL","chest":18,"length":32},{"size":"3XL","chest":19,"length":32}]
}'::jsonb
WHERE setting_key = 'size_chart';
