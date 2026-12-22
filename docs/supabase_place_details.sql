-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Photos, reviews and opening hours of a place, so each place costs SerpAPI credits only once.

create table if not exists place_details (
	place_id text primary key,
	data jsonb not null,
	fetched_at timestamptz not null default now()
);

-- Only the server (service_role key) may touch this table.
alter table place_details enable row level security;
grant select, insert, update, delete on place_details to service_role;
