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
	except (ImportError, FileNotFoundError, KeyError):
		return default


@dataclass(frozen=True)
class Settings:
	serpapi_api_key: str = _get_setting("SERPAPI_API_KEY", "")
	llm_api_key: str = _get_setting("LLM_API_KEY", "")
	llm_model: str = _get_setting(
		"LLM_MODEL", "nvidia/nemotron-3.5-lightning:free"
	)
	llm_base_url: str = _get_setting(
		"LLM_BASE_URL", "https://openrouter.ai/api/v1"
	)
	llm_max_tokens: int = int(_get_setting("LLM_MAX_TOKENS", "4096"))
	llm_timeout: float = float(_get_setting("LLM_TIMEOUT", "90"))
	ollama_model: str = _get_setting("OLLAMA_MODEL", "llama3.2:3b")
	google_calendar_timezone: str = _get_setting(
		"GOOGLE_CALENDAR_TIMEZONE", "Asia/Ho_Chi_Minh"
	)


settings = Settings()
