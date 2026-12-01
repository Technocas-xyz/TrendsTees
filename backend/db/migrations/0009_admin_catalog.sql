-- Admin catalog: interest banners, collections from the database, featured designs and store settings.

-- Interest / niche banner image (uploaded in admin). Without one the storefront uses public/categories/<slug>.webp.
ALTER TABLE public.categories ADD COLUMN IF NOT EXISTS banner_file_id bigint REFERENCES public.files(file_id);

-- Collections: which designs belong to one
--   match_terms   = designs whose title or a tag contains ANY of these words
--   category_slug = designs in this interest (and its niches)
--   plus any designs picked by hand (collection_designs)
ALTER TABLE public.collections ADD COLUMN IF NOT EXISTS match_terms text[] NOT NULL DEFAULT '{}';
ALTER TABLE public.collections ADD COLUMN IF NOT EXISTS category_slug varchar(140);
ALTER TABLE public.collections ADD COLUMN IF NOT EXISTS show_on_home boolean NOT NULL DEFAULT true;
ALTER TABLE public.collections ADD COLUMN IF NOT EXISTS banner_alt varchar(200);
ALTER TABLE public.collections ALTER COLUMN created_by_user_id DROP NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_collection_designs ON public.collection_designs (collection_id, design_id);

INSERT INTO public.collections (collection_name, collection_slug, description, display_order, collection_status,
                                match_terms, category_slug, banner_alt)
SELECT v.name, v.slug, v.descr, v.ord, 'active', v.terms, v.cat, v.alt
FROM (VALUES
  ('Nature Collection', 'nature', 'Forests, mountains and wild animals: original nature graphic tees, designed in-house.', 1,
   ARRAY['nature','forest','mountain','animal'], NULL, 'Nature Collection: wilderness-inspired graphic tees. Shop Collection'),
  ('Anime Collection', 'anime', 'Iconic styles for anime fans, designed in-house by the PrintSteez team.', 2,
   ARRAY[]::text[], 'anime', 'Anime Collection: iconic styles for anime fans. Shop Collection'),
  ('Retro Collection', 'retro', 'Vintage vibes on modern tees: retro, 80s and 90s classics.', 3,
   ARRAY['retro','vintage','80s','90s','classic'], NULL, 'Retro Collection: vintage vibes, modern tees. Shop Collection')
) AS v(name, slug, descr, ord, terms, cat, alt)
WHERE NOT EXISTS (SELECT 1 FROM public.collections c WHERE lower(c.collection_slug) = v.slug);

-- Editor's Picks on the home page
ALTER TABLE public.designs ADD COLUMN IF NOT EXISTS is_featured boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS ix_designs_featured ON public.designs (is_featured) WHERE is_featured;

-- Store settings the admin can change (is_public = sent to the storefront by GET /settings)
INSERT INTO public.system_settings (setting_key, setting_value, value_type, description, is_public) VALUES
  ('free_shipping_threshold', '75', 'number', 'Standard shipping is free at or above this subtotal (USD)', true),
  ('standard_shipping_price', '5.99', 'number', 'Standard shipping price (USD)', true),
  ('standard_shipping_days', '{"min": 5, "max": 8}', 'json', 'Standard shipping time in business days', true),
  ('express_shipping_enabled', 'true', 'boolean', 'Offer Express shipping', true),
  ('express_shipping_price', '14.99', 'number', 'Express shipping price (USD)', true),
  ('express_shipping_days', '{"min": 2, "max": 3}', 'json', 'Express shipping time in business days', true),
  ('delivery_business_days', '{"min": 5, "max": 8}', 'json', 'Estimated delivery shown on the design page (printing + standard shipping)', true),
  ('announcement_text', '""', 'string', 'Top bar text (empty = default trust messages)', true),
  ('support_email', '""', 'string', 'Support email shown on the contact page and footer', true),
  ('support_phone', '""', 'string', 'Support phone (optional)', true),
  ('social_links', '{"instagram": "", "tiktok": "", "youtube": "", "x": "", "facebook": ""}', 'json', 'Social profile URLs (empty = icon hidden)', true),
  ('low_stock_threshold', '25', 'number', 'Inventory alert when a variant has this many units or fewer', false)
ON CONFLICT (setting_key) DO NOTHING;

-- One default stock location so inventory can be counted from the admin
INSERT INTO public.fulfillment_locations (partner_name, partner_code, facility_name, contact_email, country_code,
                                          state_region, city, timezone_name, supports_pod_products)
SELECT 'PrintSteez', 'main', 'Main warehouse', 'ops@printsteez.local', 'US', 'NY', 'New York', 'America/New_York', true
WHERE NOT EXISTS (SELECT 1 FROM public.fulfillment_locations);
