from agno.models.openai import OpenAIChat

from travel_agent.config.settings import Settings

# Agno adds these internal keys to tool definitions. OpenAI ignores them, but strict
# OpenAI-compatible endpoints (e.g. Gemini) reject the request with HTTP 400.
_INTERNAL_TOOL_KEYS = ("requires_confirmation", "external_execution", "approval_type")


class CompatibleOpenAIChat(OpenAIChat):
	def get_request_params(self, *args, **kwargs):
		params = super().get_request_params(*args, **kwargs)
		for tool in params.get("tools") or []:
			function = tool.get("function") if isinstance(tool, dict) else None
			if isinstance(function, dict):
				for key in _INTERNAL_TOOL_KEYS:
					function.pop(key, None)
		return params


def create_chat_model(config: Settings) -> OpenAIChat:
	return CompatibleOpenAIChat(
		id=config.llm_model,
		api_key=config.llm_api_key,
		base_url=config.llm_base_url,
		max_completion_tokens=config.llm_max_tokens,
		reasoning_effort="none",
		timeout=config.llm_timeout,
		# Gemini often answers 503 "high demand" or times out for a moment. Agno retries
		# provider errors with backoff (5s, 10s, 20s); the OpenAI client's own retry is off
		# so the two layers do not multiply.
		max_retries=0,
		retries=3,
		delay_between_retries=5,
		exponential_backoff=True,
	)
