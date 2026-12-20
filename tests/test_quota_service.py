from datetime import datetime, timezone

from travel_agent.services.quota_service import (
	ConsumeResult,
	InMemoryQuotaStore,
	QuotaService,
	week_key,
)


def _service(weekly=5, daily=10):
	return QuotaService(InMemoryQuotaStore(), weekly_limit=weekly, daily_limit=daily)


MONDAY = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)  # 10:00 Mon in Vietnam


def test_user_gets_weekly_limit_then_blocked():
	service = _service(weekly=5)
	for _ in range(5):
		assert service.consume("a@gmail.com", MONDAY) is ConsumeResult.OK
	assert service.consume("a@gmail.com", MONDAY) is ConsumeResult.USER_LIMIT
	assert service.remaining("a@gmail.com", MONDAY) == 0


def test_email_is_case_insensitive():
	service = _service(weekly=1)
	assert service.consume("A@Gmail.com", MONDAY) is ConsumeResult.OK
	assert service.consume("a@gmail.com", MONDAY) is ConsumeResult.USER_LIMIT


def test_daily_global_cap_applies_across_users():
	service = _service(weekly=5, daily=2)
	assert service.consume("a@gmail.com", MONDAY) is ConsumeResult.OK
	assert service.consume("b@gmail.com", MONDAY) is ConsumeResult.OK
	assert service.consume("c@gmail.com", MONDAY) is ConsumeResult.GLOBAL_LIMIT
	assert service.remaining("c@gmail.com", MONDAY) == 5


def test_refund_restores_both_counters():
	service = _service(weekly=1, daily=1)
	assert service.consume("a@gmail.com", MONDAY) is ConsumeResult.OK
	service.refund("a@gmail.com", MONDAY)
	assert service.remaining("a@gmail.com", MONDAY) == 1
	assert service.consume("b@gmail.com", MONDAY) is ConsumeResult.OK


def test_week_resets_on_monday_vietnam_time():
	# Sunday 23:30 and Monday 00:30 in Vietnam fall in different weeks.
	sunday_night = datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc)
	monday_morning = datetime(2026, 12, 13, 17, 30, tzinfo=timezone.utc)
	assert week_key(sunday_night) != week_key(monday_morning)
	service = _service(weekly=1)
	assert service.consume("a@gmail.com", sunday_night) is ConsumeResult.OK
	assert service.consume("a@gmail.com", monday_morning) is ConsumeResult.OK


def test_global_only_consume_enforces_daily_cap_not_weekly_limit():
	service = _service(weekly=1, daily=3)
	assert service.consume_global(MONDAY) is ConsumeResult.OK
	assert service.consume_global(MONDAY) is ConsumeResult.OK
	assert service.consume_global(MONDAY) is ConsumeResult.OK
	assert service.consume_global(MONDAY) is ConsumeResult.GLOBAL_LIMIT
	# Per-user weekly counters were untouched.
	assert service.remaining("a@gmail.com", MONDAY) == 1


def test_global_only_refund_restores_daily_counter():
	service = _service(weekly=1, daily=1)
	assert service.consume_global(MONDAY) is ConsumeResult.OK
	assert service.consume_global(MONDAY) is ConsumeResult.GLOBAL_LIMIT
	service.refund_global(MONDAY)
	assert service.consume_global(MONDAY) is ConsumeResult.OK
