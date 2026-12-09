"""Free-trial quota: N runs per Google account per calendar week, plus a daily cap for the whole app.

Weeks start Monday 00:00 Vietnam time. A run is consumed before the workflow starts and
refunded if the workflow fails, so users are not charged for our errors.
"""

import threading
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


class ConsumeResult(str, Enum):
	OK = "ok"
	USER_LIMIT = "user_limit"
	GLOBAL_LIMIT = "global_limit"


def week_key(now: datetime) -> str:
	year, week, _ = now.astimezone(VN_TZ).isocalendar()
	return f"{year}-W{week:02d}"


def day_key(now: datetime) -> str:
	return now.astimezone(VN_TZ).date().isoformat()


class QuotaStore(Protocol):
	def user_count(self, email: str, week: str) -> int: ...

	def consume(
		self, email: str, week: str, day: str, weekly_limit: int, daily_limit: int
	) -> ConsumeResult: ...

	def refund(self, email: str, week: str, day: str) -> None: ...


class InMemoryQuotaStore:
	"""Process-local store for tests and local development. Resets when the app restarts."""

	def __init__(self) -> None:
		self._weekly: dict[tuple[str, str], int] = {}
		self._daily: dict[str, int] = {}
		self._lock = threading.Lock()

	def user_count(self, email: str, week: str) -> int:
		return self._weekly.get((email, week), 0)

	def consume(self, email, week, day, weekly_limit, daily_limit) -> ConsumeResult:
		with self._lock:
			if self._weekly.get((email, week), 0) >= weekly_limit:
				return ConsumeResult.USER_LIMIT
			if self._daily.get(day, 0) >= daily_limit:
				return ConsumeResult.GLOBAL_LIMIT
			self._weekly[(email, week)] = self._weekly.get((email, week), 0) + 1
			self._daily[day] = self._daily.get(day, 0) + 1
			return ConsumeResult.OK

	def refund(self, email, week, day) -> None:
		with self._lock:
			if self._weekly.get((email, week), 0) > 0:
				self._weekly[(email, week)] -= 1
			if self._daily.get(day, 0) > 0:
				self._daily[day] -= 1


class SupabaseQuotaStore:
	"""Uses the SQL functions in docs/supabase_quota.sql so check-and-increment is atomic."""

	def __init__(self, url: str, key: str) -> None:
		from supabase import create_client

		self._client = create_client(url, key)

	def user_count(self, email: str, week: str) -> int:
		rows = (
			self._client.table("trial_usage_weekly")
			.select("count")
			.eq("email", email)
			.eq("week", week)
			.execute()
			.data
		)
		return int(rows[0]["count"]) if rows else 0

	def consume(self, email, week, day, weekly_limit, daily_limit) -> ConsumeResult:
		result = self._client.rpc(
			"consume_trial",
			{
				"p_email": email,
				"p_week": week,
				"p_day": day,
				"p_weekly_limit": weekly_limit,
				"p_daily_limit": daily_limit,
			},
		).execute()
		return ConsumeResult(result.data)

	def refund(self, email, week, day) -> None:
		self._client.rpc(
			"refund_trial", {"p_email": email, "p_week": week, "p_day": day}
		).execute()


@dataclass
class QuotaService:
	store: QuotaStore
	weekly_limit: int
	daily_limit: int

	def remaining(self, email: str, now: datetime | None = None) -> int:
		now = now or datetime.now(VN_TZ)
		used = self.store.user_count(_normalize(email), week_key(now))
		return max(self.weekly_limit - used, 0)

	def consume(self, email: str, now: datetime | None = None) -> ConsumeResult:
		now = now or datetime.now(VN_TZ)
		return self.store.consume(
			_normalize(email), week_key(now), day_key(now), self.weekly_limit, self.daily_limit
		)

	def refund(self, email: str, now: datetime | None = None) -> None:
		now = now or datetime.now(VN_TZ)
		self.store.refund(_normalize(email), week_key(now), day_key(now))


def _normalize(email: str) -> str:
	return email.strip().lower()
