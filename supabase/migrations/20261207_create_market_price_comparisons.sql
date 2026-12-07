BEGIN;

CREATE TABLE IF NOT EXISTS public.market_price_comparisons (
    season integer PRIMARY KEY CHECK (season BETWEEN 1900 AND 2200),
    market_pricing jsonb NOT NULL CHECK (jsonb_typeof(market_pricing) = 'object')
);

ALTER TABLE public.market_price_comparisons ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.market_price_comparisons FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON public.market_price_comparisons TO authenticated;
GRANT UPDATE (market_pricing) ON public.market_price_comparisons TO authenticated;

DROP POLICY IF EXISTS market_price_comparisons_admin ON public.market_price_comparisons;
CREATE POLICY market_price_comparisons_admin ON public.market_price_comparisons
    FOR ALL TO authenticated
    USING ((SELECT public.portal_is_admin()))
    WITH CHECK ((SELECT public.portal_is_admin()));

NOTIFY pgrst, 'reload schema';

COMMIT;
