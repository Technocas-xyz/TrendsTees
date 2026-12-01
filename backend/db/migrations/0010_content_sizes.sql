-- Site content the admin can edit (admin > Content): size charts, home hero banner, About text, FAQ.
-- Empty values mean "use the built-in version" on the website.
INSERT INTO public.system_settings (setting_key, setting_value, value_type, description, is_public) VALUES
  ('size_chart', '{
     "tshirt": [{"size":"S","chest":18,"length":28},{"size":"M","chest":20,"length":29},{"size":"L","chest":22,"length":30},
                {"size":"XL","chest":24,"length":31},{"size":"2XL","chest":26,"length":32},{"size":"3XL","chest":28,"length":33}],
     "hoodie": [{"size":"S","chest":20,"length":27},{"size":"M","chest":22,"length":28},{"size":"L","chest":24,"length":29},
                {"size":"XL","chest":26,"length":30},{"size":"2XL","chest":28,"length":31},{"size":"3XL","chest":30,"length":32}]
   }', 'json', 'Size guide per product type: chest width and body length in inches (measured flat). Typical unisex sizes: check them against your blank shirts.', true),
  ('hero_banner', '{}', 'json', 'Home page banner: uploaded image, alt text and link (empty = the built-in banner)', true),
  ('about_text', '""', 'string', 'About page text (empty = the built-in text). A blank line starts a new paragraph.', true),
  ('faq_items', '[]', 'json', 'FAQ questions and answers (empty = the built-in FAQ)', true)
ON CONFLICT (setting_key) DO NOTHING;
