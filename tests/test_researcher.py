from agno.tools.serpapi import SerpApiTools
from agno.tools.tavily import TavilyTools

from travel_agent.agents.researcher import create_researcher
from travel_agent.config.settings import Settings


def test_researcher_uses_tavily_tools_with_configured_key():
	cfg = Settings(
		tavily_api_key="tvly-test-key",
		serpapi_api_key="serp-unused-for-research",
		llm_api_key="llm-test-key",
	)
	agent = create_researcher(cfg)

	assert agent.tools is not None
	assert any(isinstance(tool, TavilyTools) for tool in agent.tools)
	assert not any(isinstance(tool, SerpApiTools) for tool in agent.tools)

	tavily_tool = next(tool for tool in agent.tools if isinstance(tool, TavilyTools))
	assert tavily_tool.api_key == "tvly-test-key"
	assert "web_search_using_tavily" in tavily_tool.functions


def test_researcher_instructions_reference_tavily_tool_and_urls():
	cfg = Settings(tavily_api_key="tvly-test-key", llm_api_key="llm-test-key")
	agent = create_researcher(cfg)
	joined = "\n".join(agent.instructions)

	assert "web_search_using_tavily" in joined
	assert "search_google" not in joined
	assert "URL" in joined
