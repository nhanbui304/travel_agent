import os
from dataclasses import dataclass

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


def _get_bool(name: str, default: bool) -> bool:
	return _get_setting(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_MODEL = "gemini-3.5-flash"


@dataclass(frozen=True)
class Settings:
	# Default values for "bring your own key" mode.
	tavily_api_key: str = ""
	# SerpAPI is only used for experimental flights/hotels search.
	serpapi_api_key: str = ""
	llm_api_key: str = ""
	llm_model: str = DEFAULT_MODEL
	llm_base_url: str = GEMINI_OPENAI_BASE_URL
	llm_max_tokens: int = 4096
	llm_timeout: float = 90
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
	daily_global_cap: int = 10
	supabase_url: str = ""
	supabase_key: str = ""

	# Dev/test mode: let any visitor use server keys without login (daily global cap still applies).
	open_access: bool = False

	# Flights, hotels and Google Calendar are still experimental.
	enable_experimental: bool = False

	@property
	def trial_available(self) -> bool:
		return bool(self.trial_llm_api_key and self.trial_tavily_api_key)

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
			llm_base_url=_get_setting("LLM_BASE_URL", GEMINI_OPENAI_BASE_URL),
			llm_max_tokens=int(_get_setting("LLM_MAX_TOKENS", "4096")),
			llm_timeout=float(_get_setting("LLM_TIMEOUT", "90")),
			ollama_model=_get_setting("OLLAMA_MODEL", "llama3.2:3b"),
			google_calendar_timezone=_get_setting("GOOGLE_CALENDAR_TIMEZONE", "Asia/Ho_Chi_Minh"),
			ors_api_key=_get_setting("ORS_API_KEY", ""),
			trial_llm_api_key=_get_setting("TRIAL_LLM_API_KEY", ""),
			trial_llm_model=_get_setting("TRIAL_LLM_MODEL", DEFAULT_MODEL),
			trial_llm_base_url=_get_setting("TRIAL_LLM_BASE_URL", GEMINI_OPENAI_BASE_URL),
			trial_tavily_api_key=_get_setting("TRIAL_TAVILY_API_KEY", tavily_api_key),
			trial_serpapi_api_key=_get_setting("TRIAL_SERPAPI_API_KEY", serpapi_api_key),
			weekly_quota=int(_get_setting("TRIAL_WEEKLY_QUOTA", "5")),
			daily_global_cap=int(_get_setting("TRIAL_DAILY_GLOBAL_CAP", "10")),
			supabase_url=_get_setting("SUPABASE_URL", ""),
			supabase_key=_get_setting("SUPABASE_SERVICE_KEY", ""),
			open_access=_get_bool("OPEN_ACCESS", False),
			enable_experimental=_get_bool("ENABLE_EXPERIMENTAL", False),
		)


# Snapshot for non-UI callers (CLI, LangGraph dev server, defaults). The Streamlit app
# calls Settings.load() on every rerun so secret changes apply without a reboot.
settings = Settings.load()
