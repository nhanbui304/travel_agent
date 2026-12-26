"""Free-trial quota: N runs per Google account per calendar week, plus a daily cap for the whole app.

Weeks start Monday 00:00 Vietnam time. A run is consumed before the workflow starts and
refunded if the workflow fails, so users are not charged for our errors.
"""

import threading
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Protocol
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
	from travel_agent.services.usage_service import DailyLimits

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


class ConsumeResult(str, Enum):
	OK = "ok"
	USER_LIMIT = "user_limit"
	DAY_LIMIT = "day_limit"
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

	def consume_global(self, day: str, daily_limit: int) -> ConsumeResult: ...

	def refund_global(self, day: str) -> None: ...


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

	def consume_global(self, day: str, daily_limit: int) -> ConsumeResult:
		with self._lock:
			if self._daily.get(day, 0) >= daily_limit:
				return ConsumeResult.GLOBAL_LIMIT
			self._daily[day] = self._daily.get(day, 0) + 1
			return ConsumeResult.OK

	def refund_global(self, day: str) -> None:
		with self._lock:
			if self._daily.get(day, 0) > 0:
				self._daily[day] -= 1


class SupabaseQuotaStore:
	"""Talks to Supabase's REST API (PostgREST) directly with httpx.

	Uses the SQL functions in docs/database/04_quota.sql so check-and-increment is atomic.
	"""

	def __init__(self, url: str, key: str, timeout: float = 10.0) -> None:
		import httpx

		headers = {"apikey": key, "Content-Type": "application/json"}
		# Legacy JWT keys also need a Bearer header; new sb_secret_ keys use apikey only.
		if key.count(".") == 2:
			headers["Authorization"] = f"Bearer {key}"
		self._client = httpx.Client(
			base_url=url.rstrip("/") + "/rest/v1", headers=headers, timeout=timeout
		)

	def user_count(self, email: str, week: str) -> int:
		response = self._client.get(
			"/trial_usage_weekly",
			params={"select": "count", "email": f"eq.{email}", "week": f"eq.{week}"},
		)
		response.raise_for_status()
		rows = response.json()
		return int(rows[0]["count"]) if rows else 0

	def consume(self, email, week, day, weekly_limit, daily_limit) -> ConsumeResult:
		response = self._client.post(
			"/rpc/consume_trial",
			json={
				"p_email": email,
				"p_week": week,
				"p_day": day,
				"p_weekly_limit": weekly_limit,
				"p_daily_limit": daily_limit,
			},
		)
		response.raise_for_status()
		return ConsumeResult(response.json())

	def refund(self, email, week, day) -> None:
		response = self._client.post(
			"/rpc/refund_trial", json={"p_email": email, "p_week": week, "p_day": day}
		)
		response.raise_for_status()

	def consume_global(self, day: str, daily_limit: int) -> ConsumeResult:
		# Reuse consume_trial RPC with a high weekly ceiling so only the daily global cap triggers.
		return self.consume("__open_access__", day, day, max(daily_limit + 1, 1_000_000), daily_limit)

	def refund_global(self, day: str) -> None:
		self.refund("__open_access__", day, day)


@dataclass
class QuotaService:
	store: QuotaStore
	weekly_limit: int
	daily_limit: int
	# How many plans one person gets in a day; daily_limit is for everybody together.
	days: "DailyLimits | None" = None

	def remaining(self, email: str, now: datetime | None = None) -> int:
		now = now or datetime.now(VN_TZ)
		used = self.store.user_count(_normalize(email), week_key(now))
		return max(self.weekly_limit - used, 0)

	def consume(self, email: str, now: datetime | None = None) -> ConsumeResult:
		now = now or datetime.now(VN_TZ)
		if self.days and not self.days.take("plan", email, now):
			return ConsumeResult.DAY_LIMIT
		taken = None
		try:
			taken = self.store.consume(
				_normalize(email), week_key(now), day_key(now), self.weekly_limit, self.daily_limit
			)
			return taken
		finally:
			if self.days and taken is not ConsumeResult.OK:
				self.days.give_back("plan", email, now)

	def refund(self, email: str, now: datetime | None = None) -> None:
		now = now or datetime.now(VN_TZ)
		if self.days:
			self.days.give_back("plan", email, now)
		self.store.refund(_normalize(email), week_key(now), day_key(now))

	def consume_global(self, now: datetime | None = None) -> ConsumeResult:
		now = now or datetime.now(VN_TZ)
		return self.store.consume_global(day_key(now), self.daily_limit)

	def refund_global(self, now: datetime | None = None) -> None:
		now = now or datetime.now(VN_TZ)
		self.store.refund_global(day_key(now))


def _normalize(email: str) -> str:
	return email.strip().lower()
