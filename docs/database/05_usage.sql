-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again.
-- Counters for the free limits: plans, questions and travel searches a day, and SerpAPI searches a month.
-- The weekly limit stays in docs/database/04_quota.sql.

begin;

create table if not exists public.usage_counters (
	key text primary key,
	count int not null default 0,
	updated_at timestamptz not null default now()
);

-- Only the server (service_role key) may touch this table.
alter table public.usage_counters enable row level security;
revoke all on public.usage_counters from anon, authenticated;
grant select, insert, update, delete on public.usage_counters to service_role;

-- Counts one use, unless the limit is reached. True when it was counted.
create or replace function public.consume_usage(p_key text, p_limit int)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
	v_counted int;
begin
	insert into public.usage_counters (key) values (p_key) on conflict (key) do nothing;
	update public.usage_counters
		set count = count + 1, updated_at = now()
		where key = p_key and count < p_limit
		returning count into v_counted;
	return v_counted is not null;
end;
$$;

create or replace function public.refund_usage(p_key text)
returns void
language sql
security definer
set search_path = ''
as $$
	update public.usage_counters set count = greatest(count - 1, 0) where key = p_key;
$$;

revoke all on function public.consume_usage(text, int) from public, anon, authenticated;
revoke all on function public.refund_usage(text) from public, anon, authenticated;
grant execute on function public.consume_usage(text, int) to service_role;
grant execute on function public.refund_usage(text) to service_role;

commit;
