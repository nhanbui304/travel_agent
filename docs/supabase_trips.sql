-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Saved trips for shareable ?trip=<uuid> links and future chat messages.

create table if not exists trips (
	id uuid primary key default gen_random_uuid(),
	created_at timestamptz not null default now(),
	updated_at timestamptz not null default now(),
	last_opened_at timestamptz not null default now(),
	source text not null default 'generated' check (source in ('generated', 'uploaded')),
	owner_email text,
	request jsonb not null,
	itinerary jsonb not null
);

create index if not exists idx_trips_last_opened_at on trips (last_opened_at);

create table if not exists trip_messages (
	id bigint generated always as identity primary key,
	trip_id uuid not null references trips(id) on delete cascade,
	role text not null check (role in ('user', 'assistant')),
	content text not null,
	created_at timestamptz not null default now()
);

create index if not exists idx_trip_messages_trip_id on trip_messages (trip_id);

-- Only the server (service_role key) may touch these tables.
alter table trips enable row level security;
alter table trip_messages enable row level security;

create or replace function purge_stale_trips(p_days int)
returns int
language sql
security definer
-- Pin the search path so a security definer function cannot be hijacked by objects
-- created in another schema.
set search_path = public, pg_temp
as $$
	with deleted as (
		delete from public.trips
		where last_opened_at < now() - make_interval(days => p_days)
		returning 1
	)
	select count(*)::int from deleted;
$$;

revoke all on function purge_stale_trips(int) from public, anon, authenticated;

-- Newer Supabase projects do not grant table access to service_role by default.
grant select, insert, update, delete on trips, trip_messages to service_role;
grant usage, select on sequence trip_messages_id_seq to service_role;
grant execute on function purge_stale_trips(int) to service_role;
