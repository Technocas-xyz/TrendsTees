-- Main colors of each artwork (JSON [["#rrggbb", share], ...]), measured by the backend.
-- The shop offers only shirt colors the artwork shows well on, and shows the best one first.
ALTER TABLE public.designs ADD COLUMN IF NOT EXISTS art_palette text;
UPDATE public.designs SET art_tone_file_id = NULL WHERE art_palette IS NULL;   -- measure again
