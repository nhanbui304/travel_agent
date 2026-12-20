import pytest

from travel_agent.config.settings import Settings
from travel_agent.models.llm_schemas import ResearchFindings, ResearchPlace
from travel_agent.services.research_service import (
	SourceSnippet,
	extract_findings,
	search_sources,
)


def test_search_sources_runs_three_queries_and_dedupes():
	recorded_queries = []

	class FakeTavily:
		def __init__(self, api_key):
			self.api_key = api_key

		def search(self, query, search_depth="basic", max_results=5):
			assert search_depth == "basic"
			assert max_results == 5
			recorded_queries.append(query)
			return {
				"results": [
					{"title": "Bài 1", "url": "https://example.com/same", "content": "a" * 2000},
					{"title": "Bài 2", "url": f"https://example.com/{len(recorded_queries)}", "content": "ok"},
				]
			}

	snippets = search_sources("Vũng Tàu", 3, "tvly-key", client_factory=FakeTavily)

	assert len(recorded_queries) == 3
	assert all("Vũng Tàu" in q for q in recorded_queries)
	urls = [s.url for s in snippets]
	assert urls.count("https://example.com/same") == 1
	assert len(urls) == 4
	assert len(snippets[0].content) == 1200


def test_search_sources_skips_failing_query():
	call_count = 0

	class PartialTavily:
		def __init__(self, api_key):
			pass

		def search(self, query, search_depth="basic", max_results=5):
			nonlocal call_count
			call_count += 1
			if call_count == 1:
				raise RuntimeError("network error")
			return {"results": [{"title": "T", "url": f"https://example.com/{hash(query)}", "content": "c"}]}

	snippets = search_sources("Đà Lạt", 2, "tvly-key", client_factory=PartialTavily)

	assert len(snippets) == 2


def test_search_sources_without_key_returns_empty():
	def fail_factory(api_key):
		raise AssertionError("should not construct client")

	assert search_sources("Hà Nội", 2, "", client_factory=fail_factory) == []


def test_extract_findings_skips_llm_when_no_snippets():
	class FailLLM:
		config = Settings()

		def run(self, *args, **kwargs):
			raise AssertionError("LLM must not be called")

	findings = extract_findings(FailLLM(), "Hà Nội", 2, [])
	assert findings == ResearchFindings()


def test_extract_findings_calls_llm_once_with_snippets():
	calls = []
	places = [
		ResearchPlace(name="" if i in (2, 5) else f"Place {i}", kind="sight")
		for i in range(35)
	]

	class FakeLLM:
		config = Settings(llm_extract_timeout=45)

		def run(self, prompt, schema, *, step, deadline, description="", instructions=()):
			calls.append((prompt, schema, step, deadline, description, instructions))
			return ResearchFindings(places=places, tips=[f"Tip {i}" for i in range(8)])

	snippets = [
		SourceSnippet(title="S1", url="https://example.com/1", content="Bánh khọt Gốc Vú Sữa"),
		SourceSnippet(title="S2", url="https://example.com/2", content="Bạch Dinh"),
	]
	findings = extract_findings(FakeLLM(), "Vũng Tàu", 3, snippets)

	assert len(calls) == 1
	prompt, schema, step, deadline, _, instructions = calls[0]
	assert schema is ResearchFindings
	assert step == "nghiên cứu"
	assert deadline == 45
	assert "https://example.com/1" in prompt
	assert "https://example.com/2" in prompt
	assert any("breakfast" in line.lower() for line in instructions)
	assert len(findings.places) == 30
	assert all(p.name.strip() for p in findings.places)
	assert len(findings.tips) == 5
