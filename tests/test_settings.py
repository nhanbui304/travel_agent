from travel_agent.config.settings import Settings


def test_load_reads_current_environment(monkeypatch):
	monkeypatch.setenv("TRIAL_WEEKLY_QUOTA", "7")
	assert Settings.load().weekly_quota == 7
	monkeypatch.setenv("TRIAL_WEEKLY_QUOTA", "3")
	assert Settings.load().weekly_quota == 3


def test_trial_serpapi_key_falls_back_to_serpapi_key(monkeypatch):
	monkeypatch.delenv("TRIAL_SERPAPI_API_KEY", raising=False)
	monkeypatch.setenv("SERPAPI_API_KEY", "shared-key")
	assert Settings.load().trial_serpapi_api_key == "shared-key"


def test_tavily_key_and_trial_fallback(monkeypatch):
	monkeypatch.delenv("TRIAL_TAVILY_API_KEY", raising=False)
	monkeypatch.setenv("TAVILY_API_KEY", "tvly-shared")
	loaded = Settings.load()
	assert loaded.tavily_api_key == "tvly-shared"
	assert loaded.trial_tavily_api_key == "tvly-shared"

	monkeypatch.setenv("TRIAL_TAVILY_API_KEY", "tvly-trial-only")
	loaded = Settings.load()
	assert loaded.tavily_api_key == "tvly-shared"
	assert loaded.trial_tavily_api_key == "tvly-trial-only"


def test_trial_available_requires_llm_and_tavily_not_serpapi():
	assert Settings(trial_llm_api_key="llm", trial_tavily_api_key="tvly").trial_available is True
	assert Settings(trial_llm_api_key="llm", trial_serpapi_api_key="serp").trial_available is False
	assert Settings(trial_tavily_api_key="tvly").trial_available is False


def test_open_access_flag(monkeypatch):
	monkeypatch.delenv("OPEN_ACCESS", raising=False)
	assert Settings.load().open_access is False
	monkeypatch.setenv("OPEN_ACCESS", "true")
	assert Settings.load().open_access is True
	monkeypatch.setenv("OPEN_ACCESS", "0")
	assert Settings.load().open_access is False


def test_settings_llm_defaults():
	cfg = Settings()
	assert cfg.llm_fallback_model == "gemma-4-31b-it"
	assert cfg.llm_extract_timeout == 45
	assert cfg.llm_plan_timeout == 60
	assert cfg.llm_fallback_timeout == 180
	assert cfg.llm_max_tokens == 8192


def test_settings_load_reads_fallback_env(monkeypatch):
	monkeypatch.setenv("LLM_FALLBACK_MODEL", "")
	assert Settings.load().llm_fallback_model == ""
	monkeypatch.setenv("LLM_FALLBACK_MODEL", "custom-fallback")
	assert Settings.load().llm_fallback_model == "custom-fallback"
	monkeypatch.delenv("LLM_FALLBACK_MODEL", raising=False)
	assert Settings.load().llm_fallback_model == "gemma-4-31b-it"
	monkeypatch.setenv("LLM_EXTRACT_TIMEOUT", "55")
	monkeypatch.setenv("LLM_PLAN_TIMEOUT", "75")
	monkeypatch.setenv("LLM_FALLBACK_TIMEOUT", "200")
	monkeypatch.setenv("LLM_MAX_TOKENS", "6144")
	loaded = Settings.load()
	assert loaded.llm_extract_timeout == 55
	assert loaded.llm_plan_timeout == 75
	assert loaded.llm_fallback_timeout == 200
	assert loaded.llm_max_tokens == 6144


def test_trip_retention_days_default_and_override(monkeypatch):
	monkeypatch.delenv("TRIP_RETENTION_DAYS", raising=False)
	assert Settings().trip_retention_days == 90
	assert Settings.load().trip_retention_days == 90
	monkeypatch.setenv("TRIP_RETENTION_DAYS", "30")
	assert Settings.load().trip_retention_days == 30
