from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging

from tavily import TavilyClient

from travel_agent.agents.llm import StructuredLLM
from travel_agent.models.llm_schemas import ResearchFindings
from travel_agent.prompts.researcher_prompts import (
	EXTRACT_DESCRIPTION,
	EXTRACT_INSTRUCTIONS,
	build_extract_prompt,
)

logger = logging.getLogger(__name__)

TAVILY_QUERIES: tuple[str, ...] = (
	"địa điểm tham quan nổi tiếng nhất {destination}",
	"quán ăn ngon đặc sản {destination} ăn sáng ăn trưa ăn tối",
	"kinh nghiệm du lịch {destination} {num_days} ngày lịch trình",
)
_MAX_CONTENT_CHARS = 1200
_MAX_PLACES = 30
_MAX_TIPS = 5


@dataclass
class SourceSnippet:
	title: str
	url: str
	content: str


def search_sources(
	destination: str,
	num_days: int,
	api_key: str,
	client_factory=TavilyClient,
) -> list[SourceSnippet]:
	if not api_key:
		return []

	client = client_factory(api_key=api_key)
	queries = [template.format(destination=destination, num_days=num_days) for template in TAVILY_QUERIES]

	def run_query(query: str) -> list[dict]:
		try:
			response = client.search(query, search_depth="basic", max_results=5)
			return list(response.get("results") or []) if isinstance(response, dict) else []
		except Exception as exc:
			logger.warning("Tavily search query failed: %s", type(exc).__name__)
			return []

	with ThreadPoolExecutor(max_workers=len(queries)) as pool:
		batches = list(pool.map(run_query, queries))

	snippets: list[SourceSnippet] = []
	seen_urls: set[str] = set()
	for items in batches:
		for item in items:
			if not isinstance(item, dict):
				continue
			url = str(item.get("url") or "").strip()
			if url and url in seen_urls:
				continue
			if url:
				seen_urls.add(url)
			snippets.append(
				SourceSnippet(
					title=str(item.get("title") or "").strip(),
					url=url,
					content=str(item.get("content") or "").strip()[:_MAX_CONTENT_CHARS],
				)
			)
	return snippets


def extract_findings(
	llm: StructuredLLM,
	destination: str,
	num_days: int,
	snippets: list[SourceSnippet],
) -> ResearchFindings:
	if not snippets:
		return ResearchFindings()

	snippets_text = "\n\n".join(
		f"[{idx}] {snippet.title}\nURL: {snippet.url}\n{snippet.content}"
		for idx, snippet in enumerate(snippets, start=1)
	)
	prompt = build_extract_prompt(destination, num_days, snippets_text)
	findings = llm.run(
		prompt,
		ResearchFindings,
		step="nghiên cứu",
		deadline=llm.config.llm_extract_timeout,
		description=EXTRACT_DESCRIPTION,
		instructions=EXTRACT_INSTRUCTIONS,
	)
	clean_places = [place for place in findings.places if place.name.strip()][:_MAX_PLACES]
	clean_tips = [tip.strip() for tip in findings.tips if tip.strip()][:_MAX_TIPS]
	return ResearchFindings(places=clean_places, tips=clean_tips)
