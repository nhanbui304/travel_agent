-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again.
-- Trips being made in the web app. Each call to the server does one step, so none runs too long.

begin;

create table if not exists public.trip_jobs (
	id uuid primary key default gen_random_uuid(),
	created_at timestamptz not null default now(),
	owner_email text not null,
	step text not null,
	state jsonb not null,
	-- Goes up every time a call starts working, so a call that took too long cannot save over a newer one.
	claims int not null default 0,
	-- How often the current step was started.
	tries int not null default 0,
	busy_until timestamptz
);

create index if not exists idx_trip_jobs_owner_email on public.trip_jobs (owner_email);
create index if not exists idx_trip_jobs_created_at on public.trip_jobs (created_at);

-- For the "my trips" page.
create index if not exists idx_trips_owner_email on public.trips (owner_email);
create index if not exists idx_trips_members on public.trips using gin (members jsonb_path_ops);

-- Only the server (service_role key) may touch this table.
alter table public.trip_jobs enable row level security;
revoke all on public.trip_jobs from anon, authenticated;
grant select, insert, update, delete on public.trip_jobs to service_role;

commit;
