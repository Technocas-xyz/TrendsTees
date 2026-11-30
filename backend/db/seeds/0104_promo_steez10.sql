-- Seed: STEEZ10 = 10% off, no end date, no limits
INSERT INTO public.promo_codes (code, description, discount_type, discount_value, status)
SELECT 'STEEZ10', '10% off your order', 'percent', 10, 'active'
WHERE NOT EXISTS (SELECT 1 FROM public.promo_codes WHERE code = 'STEEZ10');
