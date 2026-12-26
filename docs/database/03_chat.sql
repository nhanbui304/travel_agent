-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Phase C+D migration: meal tags on places and button payloads on trip_messages.

alter table places add column if not exists meals text[] not null default '{}';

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
		lat, lon, address, rating, reviews, price, hours, thumbnail, meals, refreshed_at
	)
	select
		r.place_id, r.name, r.name_norm, r.city_norm, r.category,
		r.lat, r.lon, r.address, r.rating, r.reviews, r.price, r.hours, r.thumbnail,
		coalesce(r.meals, '{}'),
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
		meals text[],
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
		meals = (
			select coalesce(array_agg(distinct m), '{}')
			from unnest(places.meals || coalesce(excluded.meals, '{}')) m
		),
		refreshed_at = coalesce(excluded.refreshed_at, now());
$$;

alter table trip_messages add column if not exists payload jsonb;

revoke all on function upsert_places(jsonb) from public, anon, authenticated;

-- Newer Supabase projects do not grant table access to service_role by default.
grant select, insert, update on trip_messages to service_role;
grant execute on function upsert_places(jsonb) to service_role;
