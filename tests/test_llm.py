from travel_agent.agents.llm import create_chat_model
from travel_agent.config.settings import Settings


def test_chat_model_retries_provider_errors_with_backoff():
	model = create_chat_model(Settings(llm_api_key="test-key"))

	assert model.retries == 3
	assert model.exponential_backoff is True
	assert model.max_retries == 0
