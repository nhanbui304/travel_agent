-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Free-trial quota tables and atomic consume/refund functions.

create table if not exists trial_usage_weekly (
	email text not null,
	week text not null,
	count int not null default 0,
	primary key (email, week)
);

create table if not exists trial_usage_daily (
	day text primary key,
	count int not null default 0
);

-- Only the server (service_role key) may touch these tables.
alter table trial_usage_weekly enable row level security;
alter table trial_usage_daily enable row level security;

create or replace function consume_trial(
	p_email text, p_week text, p_day text, p_weekly_limit int, p_daily_limit int
) returns text
language plpgsql
security definer
as $$
declare
	v_user int;
	v_day int;
begin
	insert into trial_usage_weekly (email, week) values (p_email, p_week)
		on conflict do nothing;
	insert into trial_usage_daily (day) values (p_day)
		on conflict do nothing;

	select count into v_user from trial_usage_weekly
		where email = p_email and week = p_week for update;
	select count into v_day from trial_usage_daily
		where day = p_day for update;

	if v_user >= p_weekly_limit then
		return 'user_limit';
	end if;
	if v_day >= p_daily_limit then
		return 'global_limit';
	end if;

	update trial_usage_weekly set count = count + 1 where email = p_email and week = p_week;
	update trial_usage_daily set count = count + 1 where day = p_day;
	return 'ok';
end;
$$;

create or replace function refund_trial(p_email text, p_week text, p_day text)
returns void
language sql
security definer
as $$
	update trial_usage_weekly set count = greatest(count - 1, 0)
		where email = p_email and week = p_week;
	update trial_usage_daily set count = greatest(count - 1, 0)
		where day = p_day;
$$;

revoke all on function consume_trial(text, text, text, int, int) from public, anon, authenticated;
revoke all on function refund_trial(text, text, text) from public, anon, authenticated;

-- Newer Supabase projects do not grant table access to service_role by default.
grant select, insert, update on trial_usage_weekly, trial_usage_daily to service_role;
grant execute on function consume_trial(text, text, text, int, int) to service_role;
grant execute on function refund_trial(text, text, text) to service_role;
