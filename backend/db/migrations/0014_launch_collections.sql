-- Collections for the launch designs (designs come from the bulk import: printsteez_designs/designs.xlsx).
-- Each collection shows the designs of one niche; the niches are created by the import (--create-categories).
-- Retro (already exists) matches the word "retro" in titles and tags.
INSERT INTO public.collections (collection_name, collection_slug, description, display_order, collection_status,
                                match_terms, category_slug, banner_alt)
SELECT v.name, v.slug, v.descr, v.ord, 'active', ARRAY[]::text[], v.cat, v.name || '. Shop Collection'
FROM (VALUES
  ('Humor & Sarcasm', 'humor-sarcasm', 'Sarcastic one-liners, tired coffee cups and pure nonsense, for people who laugh through it.', 4, 'funny-humor-sarcasm'),
  ('Zodiac', 'zodiac', 'Every sign of the zodiac, from bossy Aries to soft-era Pisces.', 5, 'astrology-zodiac'),
  ('Mood & Personality', 'mood-personality', 'Introverts, overthinkers and main characters: designs for every mood.', 6, 'funny-mood-personality'),
  ('Cerebral Palsy Awareness', 'cerebral-palsy-awareness', 'Green-ribbon designs for Cerebral Palsy Awareness Month and every CP warrior.', 7, 'awareness-cerebral-palsy'),
  ('Popcorn Lovers', 'popcorn-lovers', 'Movie nights, snack squads and caramel cravings for true popcorn lovers.', 8, 'food-popcorn'),
  ('Pi Day', 'pi-day', 'Irrationally fun 3.14 designs for math nerds and pie lovers.', 9, 'education-science-pi-day'),
  ('Fantasy Creatures', 'fantasy-creatures', 'Dragons, spirit foxes, winged wolves and celestial stags.', 10, 'fantasy-mythical-creatures'),
  ('Women Empowerment', 'women-empowerment', 'Girl power, Women''s Day and Women''s History Month designs that celebrate strong women.', 11, 'women-empowerment'),
  ('Self Care', 'self-care', 'Gentle reminders for mental health, healing and growth: protect your peace.', 12, 'self-care')
) AS v(name, slug, descr, ord, cat)
WHERE NOT EXISTS (SELECT 1 FROM public.collections c WHERE lower(c.collection_slug) = v.slug);
