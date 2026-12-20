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
