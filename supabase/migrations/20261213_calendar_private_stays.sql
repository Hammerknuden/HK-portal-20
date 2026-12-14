-- Run as postgres after enable_portal_roles.sql. No booking rows are created.
begin;
set local lock_timeout = '5s';

create table public.calendar_private_stays (
    id bigint generated always as identity primary key check (id > 0),
    room_number integer not null default 6 check (room_number between 1 and 7),
    checkin_date date not null,
    checkout_date date not null check (checkout_date > checkin_date),
    name text not null default '',
    notes text not null default '',
    updated_at timestamptz not null default clock_timestamp()
);
create index on public.calendar_private_stays (room_number, checkin_date, checkout_date);
alter table public.calendar_private_stays enable row level security;
revoke all on public.calendar_private_stays from public, anon, authenticated;
grant select, insert, update, delete on public.calendar_private_stays to authenticated, service_role;
grant usage, select on sequence public.calendar_private_stays_id_seq to authenticated, service_role;
create policy private_stays_members on public.calendar_private_stays
    for all to authenticated using ((select public.portal_is_active()))
    with check ((select public.portal_is_active()));

-- Serialize both kinds of writes on the SAME lock, including legacy writers,
-- room swaps and optimizer/calendar RPCs. Existing RPCs take this lock too.
-- A conflicting concurrent transaction may be aborted; it cannot double-book.
create function public.calendar_occupancy_lock() returns trigger
language plpgsql security definer set search_path = pg_catalog
set lock_timeout = '5s'
as $$
begin
    lock table public.hk_dtb in share row exclusive mode;
    return null;
end;
$$;
revoke all on function public.calendar_occupancy_lock() from public, anon, authenticated;
create trigger private_stays_lock before insert or update or delete
    on public.calendar_private_stays for each statement execute function public.calendar_occupancy_lock();
create trigger booking_private_stays_lock before insert or update or delete
    on public.hk_dtb for each statement execute function public.calendar_occupancy_lock();

create function public.calendar_private_stamp() returns trigger
language plpgsql set search_path = pg_catalog
as $$
begin
    new.updated_at := clock_timestamp();
    return new;
end;
$$;
revoke all on function public.calendar_private_stamp() from public, anon, authenticated;
create trigger private_stays_stamp before update on public.calendar_private_stays
    for each row execute function public.calendar_private_stamp();

-- Check the final statement result, so multi-row moves remain atomic.
-- SECURITY DEFINER makes every conflicting row visible despite caller RLS.
create function public.calendar_private_conflicts() returns trigger
language plpgsql security definer set search_path = pg_catalog
as $$
begin
    if exists (
        select 1 from public.calendar_private_stays a
        join public.calendar_private_stays b on a.id < b.id and a.room_number = b.room_number
            and a.checkin_date < b.checkout_date and b.checkin_date < a.checkout_date
    ) then
        raise exception 'Værelset er optaget af et andet privat ophold (pvt).';
    end if;
    if exists (
        select 1 from public.calendar_private_stays p
        join public.hk_dtb b on b.room_number::integer = p.room_number
            and b.checkin_date < p.checkout_date and b.checkout_date > p.checkin_date
        where not exists (
            select 1 from public.hk_dtb c
            where regexp_replace(lower(coalesce(c.web, '')), '[^a-z0-9]', '', 'g') = 'cansl'
              and (c.id = b.id or (
                  c.season is not distinct from b.season
                  and trim(coalesce(c.booking_number::text, '')) <> ''
                  and regexp_replace(trim(c.booking_number::text), '\.0+$', '') =
                      regexp_replace(trim(b.booking_number::text), '\.0+$', '')
              ))
        )
    ) then
        raise exception 'Værelset er optaget: en booking og et privat ophold (pvt) overlapper.';
    end if;
    return null;
end;
$$;
revoke all on function public.calendar_private_conflicts() from public, anon, authenticated;
create trigger private_stays_conflicts after insert or update or delete
    on public.calendar_private_stays for each statement execute function public.calendar_private_conflicts();
create trigger booking_private_stays_conflicts after insert or update or delete
    on public.hk_dtb for each statement execute function public.calendar_private_conflicts();

notify pgrst, 'reload schema';
commit;
