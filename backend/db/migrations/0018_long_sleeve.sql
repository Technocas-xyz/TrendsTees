-- Long Sleeve T-Shirt: new product type, live right away.
-- Sizes XS-3XL (2XL +$2, 3XL +$4), price from $25 (T-Shirt + $5): change prices in admin > Products & Stock.
-- 10 colors from the supplier list. Enabled on every design that has a T-Shirt.
ALTER TABLE public.product_variants ADD COLUMN IF NOT EXISTS color_order int;   -- also added by seed 0105

ALTER TABLE public.products DROP CONSTRAINT IF EXISTS chk_products_type;
ALTER TABLE public.products ADD CONSTRAINT chk_products_type
  CHECK (product_type IN ('tshirt','hoodie','sweatshirt','tank_top','sweatpants','long_sleeve','top','mug','tote_bag','dtf_transfer','other'));

INSERT INTO public.products (product_code, product_type, product_name, product_slug, description,
                             needs_color, needs_size, production_days_min, production_days_max, product_status)
VALUES ('LONG001', 'long_sleeve', 'Classic Long Sleeve', 'classic-long-sleeve',
        'Soft long sleeve tee with ribbed cuffs, printed to order.', true, true, 2, 4, 'active')
ON CONFLICT DO NOTHING;

INSERT INTO public.product_print_areas (product_id, area_code, area_name, max_width_in, max_height_in, preview_x_percent, preview_y_percent)
SELECT product_id, 'front', 'Front', 12, 14, 50, 40 FROM public.products WHERE product_code = 'LONG001'
ON CONFLICT DO NOTHING;

INSERT INTO public.product_variants (product_id, sku, color_name, color_hex, size_code, size_name,
                                     base_product_cost, platform_amount, customer_price, variant_status, color_order)
SELECT p.product_id, 'LONG001-' || c.code || '-' || s.size_code, c.color_name, c.color_hex, s.size_code, s.size_name,
       0, 25.00 + s.extra, 25.00 + s.extra, 'active', c.ord
FROM public.products p
CROSS JOIN (VALUES (0,'BLACK','Black','#111111'), (1,'WHITE','White','#FFFFFF'), (2,'GREY','Grey','#9CA2AE'),
                   (3,'ATHHEA','Athletic Heather','#B3B4B6'), (4,'DGHEA','Dark Grey Heather','#3F444A'),
                   (5,'NAVY','Navy','#1F2B45'), (6,'PURPLE','Purple','#7C23CD'), (7,'ROSE','Rose Red','#C2175B'),
                   (8,'RED','Red','#D92727'), (9,'APRICOT','Apricot','#F4C7A0')) AS c(ord, code, color_name, color_hex)
CROSS JOIN (VALUES ('XS','X-Small',0.00), ('S','Small',0.00), ('M','Medium',0.00), ('L','Large',0.00),
                   ('XL','X-Large',0.00), ('2XL','2X-Large',2.00), ('3XL','3X-Large',4.00)) AS s(size_code, size_name, extra)
WHERE p.product_code = 'LONG001'
ON CONFLICT DO NOTHING;

-- On every design that already has a T-Shirt
INSERT INTO public.design_product_settings (design_id, product_id, print_area_id, is_enabled,
                                           placement_x_percent, placement_y_percent, scale_percent, mockup_status)
SELECT DISTINCT ON (s.design_id) s.design_id, p.product_id, pa.print_area_id, s.is_enabled,
       s.placement_x_percent, s.placement_y_percent, s.scale_percent, 'pending'
FROM public.design_product_settings s
JOIN public.products t ON t.product_id = s.product_id AND t.product_type = 'tshirt'
JOIN public.products p ON p.product_code = 'LONG001'
JOIN public.product_print_areas pa ON pa.product_id = p.product_id AND pa.area_code = 'front'
ORDER BY s.design_id, t.product_id
ON CONFLICT DO NOTHING;

-- Size guide (typical long sleeve sizes; check them against your blanks)
UPDATE public.system_settings
SET setting_value = setting_value || '{
  "long_sleeve": [{"size":"XS","chest":17,"length":27},{"size":"S","chest":18,"length":28},{"size":"M","chest":20,"length":29},
                  {"size":"L","chest":22,"length":30},{"size":"XL","chest":24,"length":31},{"size":"2XL","chest":26,"length":32},
                  {"size":"3XL","chest":28,"length":33}]
}'::jsonb
WHERE setting_key = 'size_chart';
