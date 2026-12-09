import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _get_setting(name: str, default: str) -> str:
	value = os.getenv(name)
	if value:
		return value
	try:
		import streamlit as st
		return str(st.secrets.get(name, default))
	except Exception:
		return default


def _get_bool(name: str, default: bool) -> bool:
	return _get_setting(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


@dataclass(frozen=True)
class Settings:
	# Default values for "bring your own key" mode.
	serpapi_api_key: str = _get_setting("SERPAPI_API_KEY", "")
	llm_api_key: str = _get_setting("LLM_API_KEY", "")
	llm_model: str = _get_setting("LLM_MODEL", "gemini-3.5-flash")
	llm_base_url: str = _get_setting("LLM_BASE_URL", GEMINI_OPENAI_BASE_URL)
	llm_max_tokens: int = int(_get_setting("LLM_MAX_TOKENS", "4096"))
	llm_timeout: float = float(_get_setting("LLM_TIMEOUT", "90"))
	ollama_model: str = _get_setting("OLLAMA_MODEL", "llama3.2:3b")
	google_calendar_timezone: str = _get_setting(
		"GOOGLE_CALENDAR_TIMEZONE", "Asia/Ho_Chi_Minh"
	)

	# Server-side keys used for the free trial. Never rendered in the UI.
	trial_llm_api_key: str = _get_setting("TRIAL_LLM_API_KEY", "")
	trial_llm_model: str = _get_setting("TRIAL_LLM_MODEL", "gemini-3.5-flash")
	trial_llm_base_url: str = _get_setting("TRIAL_LLM_BASE_URL", GEMINI_OPENAI_BASE_URL)
	trial_serpapi_api_key: str = _get_setting(
		"TRIAL_SERPAPI_API_KEY", _get_setting("SERPAPI_API_KEY", "")
	)

	# Trial quota.
	weekly_quota: int = int(_get_setting("TRIAL_WEEKLY_QUOTA", "5"))
	daily_global_cap: int = int(_get_setting("TRIAL_DAILY_GLOBAL_CAP", "10"))
	supabase_url: str = _get_setting("SUPABASE_URL", "")
	supabase_key: str = _get_setting("SUPABASE_SERVICE_KEY", "")

	# Flights, hotels and Google Calendar are still experimental.
	enable_experimental: bool = _get_bool("ENABLE_EXPERIMENTAL", False)

	@property
	def trial_available(self) -> bool:
		return bool(self.trial_llm_api_key and self.trial_serpapi_api_key)


settings = Settings()
