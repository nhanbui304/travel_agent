"""Counters for free use: what one person did today, and the SerpAPI searches of the whole app this month."""

from datetime import datetime
from functools import lru_cache
import logging
import threading
from typing import Literal, Protocol

from travel_agent.config.settings import Settings
from travel_agent.services.quota_service import VN_TZ, day_key

logger = logging.getLogger(__name__)

# draft: messages on the home page. visitor and visitors: the same without signing in, one person and all together.
# invite: mails one person sends. invited: mails one address gets. invites: all mails together.
Kind = Literal["plan", "chat", "search", "draft", "visitor", "visitors", "invite", "invited", "invites"]


class UsageStore(Protocol):
	def consume(self, key: str, limit: int) -> bool:
		"""Counts one use, unless the limit is reached."""
		...

	def refund(self, key: str) -> None: ...

	def count(self, key: str) -> int: ...


class InMemoryUsage:
	def __init__(self) -> None:
		self._counts: dict[str, int] = {}
		self._lock = threading.Lock()

	def consume(self, key: str, limit: int) -> bool:
		with self._lock:
			if self._counts.get(key, 0) >= limit:
				return False
			self._counts[key] = self._counts.get(key, 0) + 1
			return True

	def refund(self, key: str) -> None:
		with self._lock:
			self._counts[key] = max(0, self._counts.get(key, 0) - 1)

	def count(self, key: str) -> int:
		return self._counts.get(key, 0)


class SupabaseUsage:
	"""Uses the SQL functions in docs/database/05_usage.sql, so that check and count are one step."""

	def __init__(self, url: str, key: str, timeout: float = 5.0, transport=None) -> None:
		import httpx

		headers = {"apikey": key, "Content-Type": "application/json"}
		# Legacy JWT keys also need a Bearer header; new sb_secret_ keys use apikey only.
		if key.count(".") == 2:
			headers["Authorization"] = f"Bearer {key}"
		self._client = httpx.Client(
			base_url=url.rstrip("/") + "/rest/v1", headers=headers, timeout=timeout, transport=transport
		)

	def consume(self, key: str, limit: int) -> bool:
		response = self._client.post("/rpc/consume_usage", json={"p_key": key, "p_limit": limit})
		response.raise_for_status()
		return response.json() is True

	def refund(self, key: str) -> None:
		self._client.post("/rpc/refund_usage", json={"p_key": key}).raise_for_status()

	def count(self, key: str) -> int:
		response = self._client.get("/usage_counters", params={"select": "count", "key": f"eq.{key}"})
		response.raise_for_status()
		rows = response.json()
		return int(rows[0]["count"]) if rows else 0


class DailyLimits:
	"""What one person may do for free in a day. When the counters are down, people may go on."""

	def __init__(self, store: UsageStore, limits: dict[Kind, int]) -> None:
		self.store, self.limits = store, limits

	def _key(self, kind: Kind, email: str, now: datetime | None) -> str:
		return f"{kind}:{email.strip().lower()}:{day_key(now or datetime.now(VN_TZ))}"

	def take(self, kind: Kind, email: str, now: datetime | None = None, *, must_count: bool = False) -> bool:
		"""must_count: raise when the counters are down, for what people may do without signing in."""
		try:
			return self.store.consume(self._key(kind, email, now), self.limits[kind])
		except Exception as error:
			logger.warning("usage count failed: %s", type(error).__name__)
			if must_count:
				raise
			return True

	def give_back(self, kind: Kind, email: str, now: datetime | None = None) -> None:
		try:
			self.store.refund(self._key(kind, email, now))
		except Exception as error:
			logger.warning("usage refund failed: %s", type(error).__name__)

	def left(self, kind: Kind, email: str, now: datetime | None = None) -> int:
		try:
			return max(0, self.limits[kind] - self.store.count(self._key(kind, email, now)))
		except Exception as error:
			logger.warning("usage read failed: %s", type(error).__name__)
			return self.limits[kind]


@lru_cache(maxsize=1)
def shared_usage(url: str, key: str) -> SupabaseUsage:
	return SupabaseUsage(url, key)


def may_search(api_key: str) -> bool:
	"""Counts one SerpAPI search. False once the app has used up its share of the month.

	Every search goes through here, so no new caller can forget it. People's own keys are not counted.
	"""
	cfg = Settings.load()
	if api_key not in (cfg.serpapi_api_key, cfg.trial_serpapi_api_key):
		return True
	if not cfg.supabase_url or not cfg.supabase_key:
		return True
	try:
		month = day_key(datetime.now(VN_TZ))[:7]
		allowed = shared_usage(cfg.supabase_url, cfg.supabase_key).consume(f"serpapi:{month}", cfg.monthly_searches)
	except Exception as error:
		logger.warning("search count failed: %s", type(error).__name__)
		return True
	if not allowed:
		logger.warning("the SerpAPI searches of this month are used up")
	return allowed


def may_ask_google() -> bool:
	"""Counts one question to Google Places. Unlike SerpAPI it costs money past the free share, so no count means no."""
	cfg = Settings.load()
	if not cfg.supabase_url or not cfg.supabase_key:
		return False
	try:
		month = day_key(datetime.now(VN_TZ))[:7]
		return shared_usage(cfg.supabase_url, cfg.supabase_key).consume(f"google_places:{month}", cfg.monthly_google)
	except Exception as error:
		logger.warning("Google count failed: %s", type(error).__name__)
		return False
