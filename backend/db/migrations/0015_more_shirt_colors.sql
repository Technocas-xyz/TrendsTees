-- More shirt colors (like TeePublic): every product gets these colors in all its sizes,
-- at the same prices as its Black variant. Change or archive them in admin > Products & Stock.
INSERT INTO public.product_variants (product_id, sku, color_name, color_hex, size_code, size_name,
                                     base_product_cost, platform_amount, customer_price, compare_at_price, variant_status)
SELECT b.product_id, replace(b.sku, 'BLK', c.code), c.name, c.hex, b.size_code, b.size_name,
       b.base_product_cost, b.platform_amount, b.customer_price, b.compare_at_price, b.variant_status
FROM public.product_variants b
CROSS JOIN (VALUES
  ('RYL', 'Royal Blue',   '#2451A6'),
  ('LBL', 'Light Blue',   '#A9C8E8'),
  ('KGR', 'Kelly Green',  '#1E8C4E'),
  ('MIL', 'Military Green','#4B5A3A'),
  ('MRN', 'Maroon',       '#6D2232'),
  ('PRP', 'Purple',       '#5E3A8C'),
  ('ORG', 'Orange',       '#E86A24'),
  ('GLD', 'Gold',         '#F2B33D'),
  ('SND', 'Sand',         '#D8C8A8'),
  ('PNK', 'Pink',         '#F2A7C3'),
  ('CHR', 'Charcoal',     '#3A3C40'),
  ('MNT', 'Mint',         '#A8DCC8')
) AS c(code, name, hex)
WHERE b.color_name = 'Black' AND b.sku LIKE '%BLK%'
  AND NOT EXISTS (SELECT 1 FROM public.product_variants x
                  WHERE x.product_id = b.product_id AND x.color_name = c.name AND x.size_code = b.size_code)
ON CONFLICT DO NOTHING;

-- Average artwork color, used to pick a card shirt color that stands out (measured by the backend)
ALTER TABLE public.designs ADD COLUMN IF NOT EXISTS art_color varchar(7);
UPDATE public.designs SET art_tone_file_id = NULL WHERE art_color IS NULL;   -- measure again with the color
