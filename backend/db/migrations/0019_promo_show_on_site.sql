-- Promo codes the admin wants announced on the store (deals bar); STEEZ10 is shown by default
ALTER TABLE public.promo_codes ADD COLUMN IF NOT EXISTS show_on_site boolean NOT NULL DEFAULT false;
UPDATE public.promo_codes SET show_on_site = true WHERE code = 'STEEZ10';
