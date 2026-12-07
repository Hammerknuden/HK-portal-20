BEGIN;

ALTER TABLE public.high_season ADD COLUMN IF NOT EXISTS market_pricing jsonb;
GRANT UPDATE (market_pricing) ON public.high_season TO authenticated;

COMMIT;
