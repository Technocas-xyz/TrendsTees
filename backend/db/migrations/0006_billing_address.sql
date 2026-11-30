-- Separate billing address saved with the checkout (copied to order_addresses as 'billing')
ALTER TABLE public.checkout_sessions ADD COLUMN billing_address_json jsonb;
