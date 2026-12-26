-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Places catalog fetched from Google Maps (SerpAPI) and cross-source mention counts.

create table if not exists places (
	place_id text primary key,
	name text not null,
	name_norm text not null,
	city_norm text not null,
	category text not null check (category in ('food', 'cafe', 'sight')),
	lat double precision,
	lon double precision,
	address text,
	rating real,
	reviews int,
	price text,
	hours jsonb,
	thumbnail text,
	refreshed_at timestamptz not null default now()
);

create index if not exists idx_places_city_category on places (city_norm, category);

create table if not exists place_mentions (
	id bigserial primary key,
	place_id text references places(place_id) on delete cascade,
	source text not null check (source in ('google_maps', 'web', 'tour_upload', 'chat')),
	source_url text not null default '',
	created_at timestamptz default now()
);

-- Idempotent migration if place_mentions was created before source_url became not null/unique.
alter table place_mentions alter column source_url set default '';
update place_mentions set source_url = '' where source_url is null;
alter table place_mentions alter column source_url set not null;
delete from place_mentions a
using place_mentions b
where a.id > b.id
	and a.place_id = b.place_id
	and a.source = b.source
	and a.source_url = b.source_url;

create index if not exists idx_place_mentions_place_id on place_mentions (place_id);
create unique index if not exists idx_place_mentions_unique
	on place_mentions (place_id, source, source_url);

-- Only the server (service_role key) may touch these tables.
alter table places enable row level security;
alter table place_mentions enable row level security;

create or replace function place_mention_counts(p_ids text[])
returns table(place_id text, mentions bigint)
language sql
security definer
-- Pin the search path so a security definer function cannot be hijacked by objects
-- created in another schema.
set search_path = public, pg_temp
as $$
	select pm.place_id, count(*)::bigint as mentions
	from public.place_mentions pm
	where pm.place_id = any(p_ids)
	group by pm.place_id;
$$;

create or replace function upsert_places(p_rows jsonb)
returns void
language sql
security definer
-- Pin the search path so a security definer function cannot be hijacked by objects
-- created in another schema.
set search_path = public, pg_temp
as $$
	insert into public.places (
		place_id, name, name_norm, city_norm, category,
		lat, lon, address, rating, reviews, price, hours, thumbnail, refreshed_at
	)
	select
		r.place_id, r.name, r.name_norm, r.city_norm, r.category,
		r.lat, r.lon, r.address, r.rating, r.reviews, r.price, r.hours, r.thumbnail,
		coalesce(r.refreshed_at, now())
	from jsonb_to_recordset(p_rows) as r(
		place_id text,
		name text,
		name_norm text,
		city_norm text,
		category text,
		lat double precision,
		lon double precision,
		address text,
		rating real,
		reviews int,
		price text,
		hours jsonb,
		thumbnail text,
		refreshed_at timestamptz
	)
	on conflict (place_id) do update set
		name = coalesce(nullif(excluded.name, ''), places.name),
		name_norm = coalesce(nullif(excluded.name_norm, ''), places.name_norm),
		city_norm = coalesce(nullif(excluded.city_norm, ''), places.city_norm),
		category = places.category,
		lat = coalesce(excluded.lat, places.lat),
		lon = coalesce(excluded.lon, places.lon),
		address = coalesce(nullif(excluded.address, ''), places.address),
		rating = coalesce(excluded.rating, places.rating),
		reviews = coalesce(excluded.reviews, places.reviews),
		price = coalesce(excluded.price, places.price),
		hours = coalesce(excluded.hours, places.hours),
		thumbnail = coalesce(excluded.thumbnail, places.thumbnail),
		refreshed_at = coalesce(excluded.refreshed_at, now());
$$;

revoke all on function place_mention_counts(text[]) from public, anon, authenticated;
revoke all on function upsert_places(jsonb) from public, anon, authenticated;

-- Newer Supabase projects do not grant table access to service_role by default.
grant select, insert, update, delete on places, place_mentions to service_role;
grant usage, select on sequence place_mentions_id_seq to service_role;
grant execute on function place_mention_counts(text[]) to service_role;
grant execute on function upsert_places(jsonb) to service_role;
