"""Shared FastAPI dependencies."""

from functools import lru_cache
import os
import re
from typing import Annotated

from fastapi import Depends, Header, HTTPException

from travel_agent.api.auth import (
	AuthUnavailable,
	InvalidToken,
	JwksKeySource,
	User,
	verify_token,
)
from travel_agent.config.settings import OwnKeys, Settings
from travel_agent.services.invite_mail import GmailMailer, Mailer
from travel_agent.services.favourites_store import FavouritesStore, SupabaseFavourites
from travel_agent.services.place_details_store import PlaceDetailsStore, SupabasePlaceDetailsStore
from travel_agent.services.places_store import PlacesStore, SupabasePlacesStore
from travel_agent.services.quota_service import QuotaService, SupabaseQuotaStore
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_extras import SupabaseTripExtras, TripExtrasStore
from travel_agent.services.trip_jobs import JobStore, SupabaseJobStore
from travel_agent.services.trip_store import SupabaseTripStore, TripStore
from travel_agent.services.usage_service import DailyLimits, InMemoryUsage, shared_usage

TRIP_UNAVAILABLE = "Chưa tải được chuyến đi, thử lại sau."
PLACES_UNAVAILABLE = "Chưa tải được thông tin địa điểm, thử lại sau."
PLANNING_UNAVAILABLE = "Chưa lập lịch được lúc này, thử lại sau."
AUTH_UNAVAILABLE = "Chưa kiểm tra được đăng nhập, thử lại sau."


@lru_cache(maxsize=1)
def get_settings() -> Settings:
	return Settings.load()


@lru_cache(maxsize=1)
def _supabase_trip_store(url: str, key: str) -> SupabaseTripStore:
	return SupabaseTripStore(url, key)


@lru_cache(maxsize=1)
def _jwks_key_source(url: str) -> JwksKeySource:
	return JwksKeySource(url)


@lru_cache(maxsize=1)
def _supabase_places_store(url: str, key: str) -> SupabasePlacesStore:
	return SupabasePlacesStore(url, key)


@lru_cache(maxsize=1)
def _supabase_details_store(url: str, key: str) -> SupabasePlaceDetailsStore:
	return SupabasePlaceDetailsStore(url, key)


@lru_cache(maxsize=1)
def _supabase_job_store(url: str, key: str) -> SupabaseJobStore:
	return SupabaseJobStore(url, key)


@lru_cache(maxsize=1)
def _supabase_extras_store(url: str, key: str) -> SupabaseTripExtras:
	return SupabaseTripExtras(url, key)


@lru_cache(maxsize=1)
def _supabase_favourites_store(url: str, key: str) -> SupabaseFavourites:
	return SupabaseFavourites(url, key)


@lru_cache(maxsize=1)
def _supabase_quota_store(url: str, key: str) -> SupabaseQuotaStore:
	return SupabaseQuotaStore(url, key)


class _Routing:
	"""A new RoutingService per request: one timeout switches an instance off for good."""

	def matrix(self, coords, transport):
		return RoutingService(get_settings().ors_api_key).matrix(coords, transport)


@lru_cache(maxsize=1)
def get_travel_times() -> TravelTimes:
	return TravelTimes(_Routing())


def clear_caches() -> None:
	_supabase_trip_store.cache_clear()
	_jwks_key_source.cache_clear()
	_supabase_places_store.cache_clear()
	_supabase_details_store.cache_clear()
	_supabase_job_store.cache_clear()
	_supabase_quota_store.cache_clear()
	shared_usage.cache_clear()
	_supabase_extras_store.cache_clear()
	_supabase_favourites_store.cache_clear()


def get_trip_store() -> TripStore:
	cfg = get_settings()
	if not cfg.supabase_url or not cfg.supabase_key:
		raise HTTPException(503, TRIP_UNAVAILABLE)
	return _supabase_trip_store(cfg.supabase_url, cfg.supabase_key)


def get_extras_store() -> TripExtrasStore:
	cfg = get_settings()
	if not cfg.supabase_url or not cfg.supabase_key:
		raise HTTPException(503, TRIP_UNAVAILABLE)
	return _supabase_extras_store(cfg.supabase_url, cfg.supabase_key)


def get_job_store() -> JobStore:
	cfg = get_settings()
	if not cfg.supabase_url or not cfg.supabase_key or not cfg.trial_available:
		raise HTTPException(503, PLANNING_UNAVAILABLE)
	return _supabase_job_store(cfg.supabase_url, cfg.supabase_key)


def get_limits() -> DailyLimits:
	cfg = get_settings()
	# Without a database there is nothing saved to protect either.
	known = cfg.supabase_url and cfg.supabase_key
	store = shared_usage(cfg.supabase_url, cfg.supabase_key) if known else InMemoryUsage()
	return DailyLimits(store, {
		"plan": cfg.daily_plans,
		"chat": cfg.daily_questions,
		"search": cfg.daily_searches,
		"draft": cfg.daily_drafts,
		"visitor": cfg.daily_visitor_drafts,
		"visitors": cfg.daily_visitors_drafts,
		"invite": cfg.daily_invites,
		"invited": cfg.daily_invited,
		"invites": cfg.daily_all_invites,
	})


def get_mailer() -> Mailer | None:
	"""None: the app has no address to send from, and people send the link themselves."""
	cfg = get_settings()
	if not cfg.mail_address or not cfg.mail_app_password:
		return None
	return GmailMailer(cfg.mail_address, cfg.mail_app_password)


def get_quota() -> QuotaService:
	cfg = get_settings()
	if not cfg.supabase_url or not cfg.supabase_key:
		raise HTTPException(503, PLANNING_UNAVAILABLE)
	store = _supabase_quota_store(cfg.supabase_url, cfg.supabase_key)
	return QuotaService(store, cfg.weekly_quota, cfg.daily_global_cap, get_limits())


def get_places_store() -> PlacesStore:
	cfg = get_settings()
	if not cfg.supabase_url or not cfg.supabase_key:
		raise HTTPException(503, PLACES_UNAVAILABLE)
	return _supabase_places_store(cfg.supabase_url, cfg.supabase_key)


def get_favourites_store() -> FavouritesStore:
	cfg = get_settings()
	if not cfg.supabase_url or not cfg.supabase_key:
		raise HTTPException(503, PLACES_UNAVAILABLE)
	return _supabase_favourites_store(cfg.supabase_url, cfg.supabase_key)


def get_details_store() -> PlaceDetailsStore:
	cfg = get_settings()
	if not cfg.supabase_url or not cfg.supabase_key:
		raise HTTPException(503, PLACES_UNAVAILABLE)
	return _supabase_details_store(cfg.supabase_url, cfg.supabase_key)


def live_details_allowed() -> bool:
	"""Off unless switched on, because each new place costs SerpAPI credits."""
	return os.getenv("LIVE_PLACE_DETAILS", "").strip().lower() in {"1", "true", "yes", "on"}


def get_own_keys(
	x_gemini_key: Annotated[str, Header()] = "",
	x_tavily_key: Annotated[str, Header()] = "",
	x_serpapi_key: Annotated[str, Header()] = "",
) -> OwnKeys:
	keys = [key.strip() for key in (x_gemini_key, x_tavily_key, x_serpapi_key)]
	if any(key and not re.fullmatch(r"[\w.-]{10,200}", key, re.ASCII) for key in keys):
		raise HTTPException(422, "Key riêng không đúng dạng. Bạn kiểm tra lại ở trang Key riêng nhé.")
	return OwnKeys(*keys)


def friendly_ai_error(error: Exception, keys: OwnKeys = OwnKeys()) -> str:
	from travel_agent.agents.llm import classify_error

	kind = classify_error(str(error))
	if kind == "quota":
		whose = "Key Gemini của bạn" if keys.gemini else "Gemini"
		return f"{whose} đã hết lượt miễn phí lúc này. Bạn thử lại sau nhé."
	if kind == "client" and keys.gemini:
		return "Gemini không nhận key riêng của bạn. Bạn kiểm tra lại ở trang Key riêng nhé."
	return "Gemini đang quá tải hoặc trả lời quá chậm. Bạn thử lại sau ít phút nhé."


def get_issuer() -> str:
	return get_settings().supabase_url.rstrip("/") + "/auth/v1"


def get_key_source() -> JwksKeySource:
	if not get_settings().supabase_url:
		raise HTTPException(503, AUTH_UNAVAILABLE)
	return _jwks_key_source(get_issuer() + "/.well-known/jwks.json")


def optional_user(
	issuer: Annotated[str, Depends(get_issuer)],
	keys: Annotated[JwksKeySource, Depends(get_key_source)],
	authorization: Annotated[str | None, Header()] = None,
) -> User | None:
	if not authorization:
		return None
	scheme, _, token = authorization.partition(" ")
	try:
		if scheme.lower() != "bearer" or not token.strip():
			raise InvalidToken()
		token = token.strip()
		return verify_token(token, signing_key=keys.signing_key(token), issuer=issuer)
	except InvalidToken as error:
		raise HTTPException(401, "Phiên đăng nhập không hợp lệ, hãy đăng nhập lại.") from error
	except AuthUnavailable as error:
		raise HTTPException(503, AUTH_UNAVAILABLE) from error


def require_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
	if user is None:
		raise HTTPException(401, "Bạn cần đăng nhập.")
	return user
