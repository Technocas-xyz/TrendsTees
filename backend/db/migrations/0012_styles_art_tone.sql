-- T-Shirt styles (Classic, Heavyweight, Extra-Soft, Streetwear, Premium, V-Neck, Vintage, Active)
-- and which shirt colors suit each design.
--
-- A style is its own product with product_type 'tshirt' (Classic = the existing T-Shirt). Cart, orders,
-- stock and prices keep working per product. The design page shows the style buttons under "Style".

ALTER TABLE public.products ADD COLUMN IF NOT EXISTS style_name varchar(60);
ALTER TABLE public.products ADD COLUMN IF NOT EXISTS style_description varchar(200);
ALTER TABLE public.products ADD COLUMN IF NOT EXISTS style_order smallint NOT NULL DEFAULT 0;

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

-- Artwork tone: light / dark / mixed, measured from the artwork image by the backend.
--   light artwork (mostly white)  -> white and light shirt colors are hidden
--   dark artwork  (mostly black)  -> black and navy shirt colors are hidden
-- art_tone_override (set in admin > Designs) wins over the measured tone: 'all' shows every color.
ALTER TABLE public.designs ADD COLUMN IF NOT EXISTS art_tone varchar(10);
ALTER TABLE public.designs ADD COLUMN IF NOT EXISTS art_tone_file_id bigint;
ALTER TABLE public.designs ADD COLUMN IF NOT EXISTS art_tone_override varchar(10);
ALTER TABLE public.designs DROP CONSTRAINT IF EXISTS chk_designs_art_tone_override;
ALTER TABLE public.designs ADD CONSTRAINT chk_designs_art_tone_override
  CHECK (art_tone_override IS NULL OR art_tone_override IN ('light','dark','all'));
