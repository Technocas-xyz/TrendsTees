-- Fulfillment and artwork quality: dark-shirt artwork, placement range
-- Optional artwork used on dark shirt colors
ALTER TABLE public.designs ADD COLUMN dark_artwork_file_id bigint REFERENCES public.files(file_id);

-- Placement per design + product:
--   scale_percent       = print width as % of the product's print area width (50 to 120)
--   placement_y_percent = vertical offset in % of the mockup height (-50 to 50, 0 = top of the print area)
ALTER TABLE public.design_product_settings DROP CONSTRAINT chk_design_settings_percent;
UPDATE public.design_product_settings SET placement_y_percent = 0;
ALTER TABLE public.design_product_settings ADD CONSTRAINT chk_design_settings_percent
  CHECK (placement_x_percent BETWEEN 0 AND 100 AND placement_y_percent BETWEEN -50 AND 50
         AND scale_percent BETWEEN 50 AND 120);
