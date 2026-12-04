-- Size ranges per product type (smallest to largest size the blanks come in):
--   T-Shirt (every style) S-5XL · Tank Top XS-5XL · Hoodie S-3XL · Sweatshirt S-3XL · Sweatpants S-3XL
-- New sizes copy every color of the nearest size: 4XL = 3XL price + 2, 5XL = 3XL price + 4, XS = S price.
-- Change the prices in admin > Products & Stock > Prices.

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

-- Size guide: add 4XL / 5XL to the admin size chart where that product type already has a 3XL row
-- (3XL + 2 in chest, + 1 in length per size: check them in admin > Content > Size chart)
UPDATE public.system_settings s
SET setting_value = (
  SELECT jsonb_object_agg(k, CASE
      WHEN k IN ('tshirt', 'tank_top') AND rows @> '[{"size":"3XL"}]' THEN rows
        || CASE WHEN rows @> '[{"size":"4XL"}]' THEN '[]'::jsonb ELSE jsonb_build_array(jsonb_build_object('size','4XL','chest',
             COALESCE((SELECT (r->>'chest')::numeric FROM jsonb_array_elements(rows) r WHERE r->>'size'='3XL'),0)+2,'length',
             COALESCE((SELECT (r->>'length')::numeric FROM jsonb_array_elements(rows) r WHERE r->>'size'='3XL'),0)+1)) END
        || CASE WHEN rows @> '[{"size":"5XL"}]' THEN '[]'::jsonb ELSE jsonb_build_array(jsonb_build_object('size','5XL','chest',
             COALESCE((SELECT (r->>'chest')::numeric FROM jsonb_array_elements(rows) r WHERE r->>'size'='3XL'),0)+4,'length',
             COALESCE((SELECT (r->>'length')::numeric FROM jsonb_array_elements(rows) r WHERE r->>'size'='3XL'),0)+2)) END
      ELSE rows END)
  FROM jsonb_each(s.setting_value::jsonb) AS e(k, rows))
WHERE s.setting_key = 'size_chart' AND s.setting_value::jsonb <> '{}'::jsonb;
