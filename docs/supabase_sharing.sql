-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again.
-- Sharing for the web app: who may open or edit a trip, version numbers, undo, live updates.

begin;

alter table public.trips
	add column if not exists version int not null default 1,
	add column if not exists link_access text not null default 'view',
	-- [{"email": "a@example.com", "role": "view" | "edit"}], emails in lower case.
	add column if not exists members jsonb not null default '[]'::jsonb;

alter table public.trips drop constraint if exists trips_link_access_check;
alter table public.trips add constraint trips_link_access_check check (link_access in ('none', 'view', 'edit'));

-- 'web' marks trips made in the web app, which checks who may edit.
alter table public.trips drop constraint if exists trips_source_check;
alter table public.trips add constraint trips_source_check check (source in ('generated', 'uploaded', 'web'));

-- What a trip looked like before each change, for undo.
create table if not exists public.trip_versions (
	trip_id uuid not null references public.trips(id) on delete cascade,
	version int not null,
	itinerary jsonb not null,
	saved_at timestamptz not null default now(),
	primary key (trip_id, version)
);

-- Only the server (service_role key) may touch this table.
alter table public.trip_versions enable row level security;
grant select, insert, update, delete on public.trip_versions to service_role;

create or replace function public.keep_trip_version()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
	if new.version = old.version and new.itinerary is not distinct from old.itinerary then
		return new;
	end if;
	if new.version = old.version then
		-- The Streamlit app saves without a version and does not check who is editing.
		if old.source = 'web' then
			raise exception 'This trip can only be edited in the web app';
		end if;
		new.version := old.version + 1;
	end if;
	insert into public.trip_versions (trip_id, version, itinerary)
	values (old.id, old.version, old.itinerary)
	on conflict (trip_id, version) do nothing;
	delete from public.trip_versions where trip_id = old.id and version < old.version - 20;
	return new;
end;
$$;

drop trigger if exists trips_keep_version on public.trips;
create trigger trips_keep_version before update of itinerary, version on public.trips
	for each row execute function public.keep_trip_version();

-- Tells open pages that something changed. They load the content through the API, which checks access.
create or replace function public.announce_trip_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
	if new.version is distinct from old.version
		or new.link_access is distinct from old.link_access
		or new.members is distinct from old.members then
		begin
			perform realtime.send(
				jsonb_build_object(
					'version', new.version,
					'access', new.link_access is distinct from old.link_access or new.members is distinct from old.members
				),
				'changed', 'trip:' || new.id, true
			);
		exception when others then
			-- Saving matters more than the announcement; pages also check on their own.
			raise warning 'trip change was not announced: %', sqlerrm;
		end;
	end if;
	return null;
end;
$$;

drop trigger if exists trips_announce_change on public.trips;
create trigger trips_announce_change after update on public.trips
	for each row execute function public.announce_trip_change();

revoke all on function public.keep_trip_version() from public, anon, authenticated;
revoke all on function public.announce_trip_change() from public, anon, authenticated;

-- Who may listen to a trip's channel, "trip:<id>". Same rule as role_of() in services/trip_access.py.
create or replace function public.can_view_trip_topic(p_topic text)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
	select exists (
		select 1
		from public.trips t, (select lower(coalesce(auth.jwt() ->> 'email', '')) as email) me
		where t.id = case
				when p_topic ~ '^trip:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
				then substr(p_topic, 6)::uuid
			end
			and (
				t.link_access <> 'none'
				or (
					me.email <> ''
					and (
						lower(t.owner_email) = me.email
						or t.members @> jsonb_build_array(jsonb_build_object('email', me.email))
					)
				)
			)
	);
$$;

revoke all on function public.can_view_trip_topic(text) from public;
grant execute on function public.can_view_trip_topic(text) to anon, authenticated;

drop policy if exists "trip viewers can listen" on realtime.messages;
create policy "trip viewers can listen" on realtime.messages
	for select to anon, authenticated
	using (extension in ('broadcast', 'presence') and public.can_view_trip_topic((select realtime.topic())));

-- Browsers may only say who is looking. Changes are announced by the database alone.
drop policy if exists "trip viewers can show they are here" on realtime.messages;
create policy "trip viewers can show they are here" on realtime.messages
	for insert to authenticated
	with check (extension = 'presence' and public.can_view_trip_topic((select realtime.topic())));

commit;
