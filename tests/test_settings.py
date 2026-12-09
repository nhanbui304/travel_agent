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
