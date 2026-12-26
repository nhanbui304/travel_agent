-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again.
-- Places people saved with the heart. Needs docs/database/01_places.sql.

begin;

create table if not exists public.favourite_places (
	email text not null,
	place_id text not null references public.places(place_id) on delete cascade,
	created_at timestamptz not null default now(),
	primary key (email, place_id)
);

create index if not exists idx_favourite_places_place_id on public.favourite_places (place_id);

-- Only the server (service_role key) may touch this table.
alter table public.favourite_places enable row level security;
revoke all on public.favourite_places from anon, authenticated;
grant select, insert, update, delete on public.favourite_places to service_role;

-- How many people saved each place, and never who.
create or replace function public.favourite_counts(p_ids text[])
returns table(place_id text, people bigint)
language sql
stable
security definer
set search_path = ''
as $$
	select f.place_id, count(*)::bigint as people
	from public.favourite_places f
	where f.place_id = any(p_ids)
	group by f.place_id;
$$;

revoke all on function public.favourite_counts(text[]) from public, anon, authenticated;
grant execute on function public.favourite_counts(text[]) to service_role;

commit;
