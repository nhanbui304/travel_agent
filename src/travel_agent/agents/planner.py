from textwrap import dedent

from agno.agent import Agent

from travel_agent.agents.llm import create_chat_model
from travel_agent.config.settings import Settings, settings


def create_planner(config: Settings = settings) -> Agent:
	return Agent(
		name="Planner",
		role="Generates a draft itinerary from travel research",
		model=create_chat_model(config),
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
			"Write 3-5 concrete activities per day in natural Vietnamese, starting each line with a 24-hour time like 08:00 or 14:30 (no SA/CH/AM/PM).",
			"Do not copy source typos, mix languages, or output separate URL/note lines.",
		],
		add_datetime_to_context=True,
	)
