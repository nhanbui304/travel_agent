from textwrap import dedent

from agno.agent import Agent
from agno.models.openai import OpenAIChat

from travel_agent.config.settings import Settings, settings


def create_planner(config: Settings = settings) -> Agent:
	return Agent(
		name="Planner",
		role="Generates a draft itinerary from travel research",
		model=OpenAIChat(
			id=config.llm_model,
			api_key=config.llm_api_key,
			base_url=config.llm_base_url,
			max_completion_tokens=config.llm_max_tokens,
			reasoning_effort="none",
			timeout=config.llm_timeout,
			max_retries=1,
		),
		# Local development option:
		# from agno.models.ollama import Ollama
		# model=Ollama(id=settings.ollama_model),
		description=dedent(
			"""\
			You are a senior travel planner. Create a practical itinerary from
			the destination, duration, and research results.
			"""
		),
		instructions=[
			"Use one heading in the exact form '### Ngày N: Tiêu đề' for each day.",
			"Put every activity with a specific time on its own line.",
			"Use times such as '10:00 SA Tham quan ...' whenever the schedule is known.",
			"Include source URLs where possible and never invent facts or availability.",
		],
		add_datetime_to_context=True,
	)
