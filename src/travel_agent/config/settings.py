import os
from dataclasses import dataclass, field, replace

from dotenv import load_dotenv

load_dotenv()


def _get_setting(name: str, default: str) -> str:
	"""Read a setting: Streamlit secrets first (they can change while the app runs), then env."""
	try:
		import streamlit as st

		value = st.secrets.get(name)
		if value not in (None, ""):
			return str(value)
	except Exception:
		pass
	return os.getenv(name) or default


def _get_setting_allow_empty(name: str, default: str) -> str:
	"""Like _get_setting, but treats an explicitly empty value as disabled instead of missing."""
	try:
		import streamlit as st

		if name in st.secrets and st.secrets.get(name) is not None:
			return str(st.secrets.get(name))
	except Exception:
		pass
	if name in os.environ:
		return os.environ[name]
	return default


def _get_bool(name: str, default: bool) -> bool:
	return _get_setting(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_FALLBACK_MODEL = "gemma-4-31b-it"


@dataclass(frozen=True)
class OwnKeys:
	"""Keys a person sends along with a request. Never stored or logged."""

	gemini: str = field(default="", repr=False)
	tavily: str = field(default="", repr=False)
	serpapi: str = field(default="", repr=False)

	@property
	def complete(self) -> bool:
		"""Enough to make a trip without the shared keys."""
		return bool(self.gemini and self.tavily)


@dataclass(frozen=True)
class Settings:
	# Default values for "bring your own key" mode.
	tavily_api_key: str = ""
	# SerpAPI is only used for experimental flights/hotels search.
	serpapi_api_key: str = ""
	llm_api_key: str = ""
	llm_model: str = DEFAULT_MODEL
	llm_fallback_model: str = DEFAULT_FALLBACK_MODEL
	llm_base_url: str = GEMINI_OPENAI_BASE_URL
	llm_max_tokens: int = 8192
	llm_timeout: float = 90
	llm_extract_timeout: float = 45
	llm_plan_timeout: float = 60
	llm_fallback_timeout: float = 180
	ollama_model: str = "llama3.2:3b"
	google_calendar_timezone: str = "Asia/Ho_Chi_Minh"
	ors_api_key: str = ""

	# Server-side keys used for the free trial. Never rendered in the UI.
	trial_llm_api_key: str = ""
	trial_llm_model: str = DEFAULT_MODEL
	trial_llm_base_url: str = GEMINI_OPENAI_BASE_URL
	trial_tavily_api_key: str = ""
	trial_serpapi_api_key: str = ""

	# Trial quota.
	weekly_quota: int = 5
	daily_global_cap: int = 100
	trip_retention_days: int = 90
	supabase_url: str = ""
	supabase_key: str = ""

	# Dev/test mode: let any visitor use server keys without login (daily global cap still applies).
	open_access: bool = False

	# Flights, hotels and Google Calendar are still experimental.
	enable_experimental: bool = False

	@property
	def trial_available(self) -> bool:
		return bool(self.trial_llm_api_key and self.trial_tavily_api_key)

	def for_trial(self) -> "Settings":
		"""The same settings, using the server's shared keys."""
		return replace(
			self,
			tavily_api_key=self.trial_tavily_api_key,
			serpapi_api_key=self.trial_serpapi_api_key or self.serpapi_api_key,
			llm_api_key=self.trial_llm_api_key,
			llm_model=self.trial_llm_model,
			llm_base_url=self.trial_llm_base_url,
		)

	def with_keys(self, keys: OwnKeys) -> "Settings":
		"""The shared keys, except where this person brought their own."""
		shared = self.for_trial()
		if keys.gemini:
			# A fixed address, so a request cannot make the server call somewhere else.
			shared = replace(
				shared, llm_api_key=keys.gemini, llm_model=DEFAULT_MODEL, llm_base_url=GEMINI_OPENAI_BASE_URL
			)
		if keys.tavily:
			shared = replace(shared, tavily_api_key=keys.tavily)
		if keys.serpapi or keys.complete:
			# Trips made with own keys are unlimited, so they must not use up the shared SerpAPI credits.
			shared = replace(shared, serpapi_api_key=keys.serpapi)
		return shared

	@classmethod
	def load(cls) -> "Settings":
		"""Build settings from the current secrets/env. Cheap; call it on every app rerun."""
		tavily_api_key = _get_setting("TAVILY_API_KEY", "")
		serpapi_api_key = _get_setting("SERPAPI_API_KEY", "")
		return cls(
			tavily_api_key=tavily_api_key,
			serpapi_api_key=serpapi_api_key,
			llm_api_key=_get_setting("LLM_API_KEY", ""),
			llm_model=_get_setting("LLM_MODEL", DEFAULT_MODEL),
			llm_fallback_model=_get_setting_allow_empty("LLM_FALLBACK_MODEL", DEFAULT_FALLBACK_MODEL),
			llm_base_url=_get_setting("LLM_BASE_URL", GEMINI_OPENAI_BASE_URL),
			llm_max_tokens=int(_get_setting("LLM_MAX_TOKENS", "8192")),
			llm_timeout=float(_get_setting("LLM_TIMEOUT", "90")),
			llm_extract_timeout=float(_get_setting("LLM_EXTRACT_TIMEOUT", "45")),
			llm_plan_timeout=float(_get_setting("LLM_PLAN_TIMEOUT", "60")),
			llm_fallback_timeout=float(_get_setting("LLM_FALLBACK_TIMEOUT", "180")),
			ollama_model=_get_setting("OLLAMA_MODEL", "llama3.2:3b"),
			google_calendar_timezone=_get_setting("GOOGLE_CALENDAR_TIMEZONE", "Asia/Ho_Chi_Minh"),
			ors_api_key=_get_setting("ORS_API_KEY", ""),
			trial_llm_api_key=_get_setting("TRIAL_LLM_API_KEY", ""),
			trial_llm_model=_get_setting("TRIAL_LLM_MODEL", DEFAULT_MODEL),
			trial_llm_base_url=_get_setting("TRIAL_LLM_BASE_URL", GEMINI_OPENAI_BASE_URL),
			trial_tavily_api_key=_get_setting("TRIAL_TAVILY_API_KEY", tavily_api_key),
			trial_serpapi_api_key=_get_setting("TRIAL_SERPAPI_API_KEY", serpapi_api_key),
			weekly_quota=int(_get_setting("TRIAL_WEEKLY_QUOTA", "5")),
			daily_global_cap=int(_get_setting("TRIAL_DAILY_GLOBAL_CAP", "100")),
			trip_retention_days=int(_get_setting("TRIP_RETENTION_DAYS", "90")),
			supabase_url=_get_setting("SUPABASE_URL", ""),
			supabase_key=_get_setting("SUPABASE_SERVICE_KEY", ""),
			open_access=_get_bool("OPEN_ACCESS", False),
			enable_experimental=_get_bool("ENABLE_EXPERIMENTAL", False),
		)


# Snapshot for non-UI callers (CLI, LangGraph dev server, defaults). The Streamlit app
# calls Settings.load() on every rerun so secret changes apply without a reboot.
settings = Settings.load()
