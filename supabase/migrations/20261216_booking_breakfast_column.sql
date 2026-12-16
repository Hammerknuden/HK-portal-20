-- Ensure the booking form's optional breakfast-discount flag is available.
-- Does not change prices, dates, room assignments or existing discount values.
-- Older rows receive the existing/default behaviour (false).
begin;
set local lock_timeout = '5s';
alter table public.hk_dtb
    add column if not exists breakfast_discount_exempt boolean not null default false;
comment on column public.hk_dtb.breakfast_discount_exempt is
    'True når bookingrabatten kun gælder værelset og ikke morgenmad.';
notify pgrst, 'reload schema';
commit;
