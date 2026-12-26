import os
from dataclasses import dataclass, field, replace

from dotenv import load_dotenv

load_dotenv()


def _get_setting(name: str, default: str) -> str:
	return os.getenv(name) or default


def _get_setting_allow_empty(name: str, default: str) -> str:
	"""Like _get_setting, but treats an explicitly empty value as disabled instead of missing."""
	return os.environ.get(name, default)


def _get_bool(name: str, default: bool) -> bool:
	return _get_setting(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
# Google counts the free calls of each model apart, so this one still answers when the first is used up.
DEFAULT_SECOND_MODEL = "gemini-3.1-flash-lite"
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
	llm_second_model: str = DEFAULT_SECOND_MODEL
	llm_fallback_model: str = DEFAULT_FALLBACK_MODEL
	llm_base_url: str = GEMINI_OPENAI_BASE_URL
	llm_max_tokens: int = 8192
	llm_timeout: float = 90
	llm_extract_timeout: float = 45
	llm_plan_timeout: float = 60
	llm_fallback_timeout: float = 180
	ollama_model: str = "llama3.2:3b"
	ors_api_key: str = ""

	# Server-side keys used for the free trial. Never rendered in the UI.
	trial_llm_api_key: str = ""
	trial_llm_model: str = DEFAULT_MODEL
	trial_llm_base_url: str = GEMINI_OPENAI_BASE_URL
	trial_tavily_api_key: str = ""
	trial_serpapi_api_key: str = ""

	# Trial quota.
	weekly_quota: int = 5
	daily_plans: int = 2
	daily_questions: int = 10
	daily_searches: int = 6
	# Messages on the home page: signed in, one visitor, and all visitors together.
	daily_drafts: int = 30
	daily_visitor_drafts: int = 10
	daily_visitors_drafts: int = 200
	# Invitation mails: from one person, to one address, and all together. A Gmail address may send about 500 a day.
	daily_invites: int = 20
	daily_invited: int = 5
	daily_all_invites: int = 300
	mail_address: str = ""
	mail_app_password: str = field(default="", repr=False)
	# Where links in mails lead. Never taken from a request, which could name another site.
	site_url: str = "https://didaydido.vercel.app"
	# SerpAPI searches of the whole app in a month; the free account has 250.
	monthly_searches: int = 240
	# Asks Google itself about parking. Google starts to charge after 1,000 questions in a month.
	google_places_api_key: str = field(default="", repr=False)
	monthly_google: int = 900
	daily_global_cap: int = 100
	trip_retention_days: int = 90
	supabase_url: str = ""
	supabase_key: str = ""

	# Dev/test mode: let any visitor use server keys without login (daily global cap still applies).
	open_access: bool = False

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
		"""Build settings from the environment."""
		tavily_api_key = _get_setting("TAVILY_API_KEY", "")
		serpapi_api_key = _get_setting("SERPAPI_API_KEY", "")
		return cls(
			tavily_api_key=tavily_api_key,
			serpapi_api_key=serpapi_api_key,
			llm_api_key=_get_setting("LLM_API_KEY", ""),
			llm_model=_get_setting("LLM_MODEL", DEFAULT_MODEL),
			llm_second_model=_get_setting_allow_empty("LLM_SECOND_MODEL", DEFAULT_SECOND_MODEL),
			llm_fallback_model=_get_setting_allow_empty("LLM_FALLBACK_MODEL", DEFAULT_FALLBACK_MODEL),
			llm_base_url=_get_setting("LLM_BASE_URL", GEMINI_OPENAI_BASE_URL),
			llm_max_tokens=int(_get_setting("LLM_MAX_TOKENS", "8192")),
			llm_timeout=float(_get_setting("LLM_TIMEOUT", "90")),
			llm_extract_timeout=float(_get_setting("LLM_EXTRACT_TIMEOUT", "45")),
			llm_plan_timeout=float(_get_setting("LLM_PLAN_TIMEOUT", "60")),
			llm_fallback_timeout=float(_get_setting("LLM_FALLBACK_TIMEOUT", "180")),
			ollama_model=_get_setting("OLLAMA_MODEL", "llama3.2:3b"),
			ors_api_key=_get_setting("ORS_API_KEY", ""),
			trial_llm_api_key=_get_setting("TRIAL_LLM_API_KEY", ""),
			trial_llm_model=_get_setting("TRIAL_LLM_MODEL", DEFAULT_MODEL),
			trial_llm_base_url=_get_setting("TRIAL_LLM_BASE_URL", GEMINI_OPENAI_BASE_URL),
			trial_tavily_api_key=_get_setting("TRIAL_TAVILY_API_KEY", tavily_api_key),
			trial_serpapi_api_key=_get_setting("TRIAL_SERPAPI_API_KEY", serpapi_api_key),
			weekly_quota=int(_get_setting("TRIAL_WEEKLY_QUOTA", "5")),
			daily_plans=int(_get_setting("TRIAL_DAILY_PLANS", "2")),
			daily_questions=int(_get_setting("TRIAL_DAILY_QUESTIONS", "10")),
			daily_searches=int(_get_setting("TRIAL_DAILY_SEARCHES", "6")),
			daily_drafts=int(_get_setting("TRIAL_DAILY_DRAFTS", "30")),
			daily_visitor_drafts=int(_get_setting("TRIAL_DAILY_VISITOR_DRAFTS", "10")),
			daily_visitors_drafts=int(_get_setting("TRIAL_DAILY_VISITORS_DRAFTS", "200")),
			mail_address=_get_setting("MAIL_ADDRESS", "").strip(),
			mail_app_password=_get_setting("MAIL_APP_PASSWORD", ""),
			site_url=_get_setting("SITE_URL", "https://didaydido.vercel.app").rstrip("/"),
			monthly_searches=int(_get_setting("SERPAPI_MONTHLY_CAP", "240")),
			google_places_api_key=_get_setting("GOOGLE_PLACES_API_KEY", ""),
			monthly_google=int(_get_setting("GOOGLE_PLACES_MONTHLY_CAP", "900")),
			daily_global_cap=int(_get_setting("TRIAL_DAILY_GLOBAL_CAP", "100")),
			trip_retention_days=int(_get_setting("TRIP_RETENTION_DAYS", "90")),
			supabase_url=_get_setting("SUPABASE_URL", ""),
			supabase_key=_get_setting("SUPABASE_SERVICE_KEY", ""),
			open_access=_get_bool("OPEN_ACCESS", False),
		)


# Snapshot for the LangGraph dev server and for defaults. The API loads its own.
settings = Settings.load()
