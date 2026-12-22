-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again.
-- What goes with a trip beside its plan: bookings, other costs and the packing list.
-- Kept apart from the itinerary, so people who may only view a trip never receive it.

begin;

create table if not exists public.trip_extras (
	id uuid primary key default gen_random_uuid(),
	trip_id uuid not null references public.trips(id) on delete cascade,
	kind text not null check (kind in ('flight', 'ride', 'stay', 'meal', 'ticket', 'other', 'expense', 'packing')),
	-- The fields of each kind are checked by the API, in src/travel_agent/api/extras.py.
	data jsonb not null,
	created_at timestamptz not null default now(),
	updated_at timestamptz not null default now()
);

create index if not exists idx_trip_extras_trip_id on public.trip_extras (trip_id, created_at);

-- Only the server (service_role key) may touch this table.
alter table public.trip_extras enable row level security;
revoke all on public.trip_extras from anon, authenticated;
grant select, insert, update, delete on public.trip_extras to service_role;

-- Tells open pages to load the list again. The message holds nothing of what changed.
create or replace function public.announce_trip_extras()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
	begin
		perform realtime.send(
			jsonb_build_object('extras', true),
			'changed', 'trip:' || coalesce(new.trip_id, old.trip_id), true
		);
	exception when others then
		-- Saving matters more than the announcement; pages also check on their own.
		raise warning 'trip extras change was not announced: %', sqlerrm;
	end;
	return null;
end;
$$;

revoke all on function public.announce_trip_extras() from public, anon, authenticated;

create or replace trigger trip_extras_announce_change after insert or update or delete on public.trip_extras
	for each row execute function public.announce_trip_extras();

commit;
