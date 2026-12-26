from datetime import date

import pytest

from travel_agent.config.settings import Settings
from travel_agent.models.llm_schemas import (
	PlanDraft,
	PlannedActivity,
	PlannedDay,
	ResearchFindings,
	ResearchPlace,
)
from travel_agent.models.place import Place
from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.services.places_store import InMemoryPlacesStore
from travel_agent.services.plan_builder import Candidate
from travel_agent.services.research_service import SourceSnippet
from travel_agent.workflows import travel_graph
from travel_agent.workflows.travel_graph import TravelGraph

FALLBACK_NOTICE = "Gemini Lite đã hết lượt, đang dùng Gemma (chậm hơn)"


class ScriptedLLM:
	def __init__(self, responses, *, fallback_after: bool = False):
		self.responses = list(responses)
		self.calls = []
		self.used_fallback = False
		self.json_mode = False
		self._fallback_after = fallback_after
		self.reset_called = False

	def reset(self):
		self.reset_called = True
		self.used_fallback = False
		self.json_mode = False

	def run(self, prompt, schema, *, step, deadline, description="", instructions=()):
		self.calls.append({"prompt": prompt, "schema": schema, "step": step, "deadline": deadline})
		if self._fallback_after:
			self.used_fallback = True
		item = self.responses.pop(0)
		if isinstance(item, Exception):
			raise item
		return item


def _make_place(pid: str, name: str, category: str = "food", lat: float = 10.34, lon: float = 107.08) -> Place:
	return Place(
		place_id=pid,
		name=name,
		category=category,
		city="Vũng Tàu",
		lat=lat,
		lon=lon,
		rating=4.5,
		reviews=1200,
	)


def _make_graph(llm, *, serpapi_key: str = "serp-key", tavily_key: str = "tvly-key", store=None):
	graph = object.__new__(TravelGraph)
	graph.config = Settings(
		llm_api_key="llm-key",
		tavily_api_key=tavily_key,
		serpapi_api_key=serpapi_key,
		ors_api_key="",
	)
	graph.places_store = store if store is not None else InMemoryPlacesStore()
	graph.llm = llm
	graph.graph = graph._build_graph()
	return graph


def test_full_run_makes_two_llm_calls(monkeypatch):
	p1 = _make_place("pid-bk", "Bánh Khọt Gốc Vú Sữa", "food", lat=10.345, lon=107.082)
	p2 = _make_place("pid-bd", "Bạch Dinh", "sight", lat=10.348, lon=107.075)
	store = InMemoryPlacesStore()
	store.upsert([p1, p2])

	class FakeMaps:
		def __init__(self, api_key, country="VN"):
			pass

		def search_places(self, query, city, category):
			if category == "food":
				return [p1]
			if category == "sight":
				return [p2]
			return []

		def lookup_place(self, name, city, category, near=None):
			return None

	monkeypatch.setattr(travel_graph, "MapsSearchService", FakeMaps)
	monkeypatch.setattr(
		travel_graph,
		"search_sources",
		lambda dest, days, key: [SourceSnippet(title="S", url="https://example.com/vt", content="Bánh Khọt Gốc Vú Sữa")],
	)

	findings = ResearchFindings(
		places=[
			ResearchPlace(
				name="Bánh Khọt Gốc Vú Sữa",
				kind="food",
				meals=["breakfast"],
				dish="bánh khọt",
				source_url="https://example.com/vt",
			),
			ResearchPlace(name="Bạch Dinh", kind="sight", source_url="https://example.com/vt"),
		],
		tips=["Đi sớm"],
	)
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Khám phá Vũng Tàu",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng bánh khọt", place_ref="P1"),
					PlannedActivity(time="09:00", kind="visit", title="Thăm Bạch Dinh", place_ref="P2"),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa"),
					PlannedActivity(time="18:30", kind="dinner", title="Ăn tối"),
				],
			)
		]
	)

	llm = ScriptedLLM([findings, draft])
	llm.config = Settings(llm_extract_timeout=45, llm_plan_timeout=60)
	graph = _make_graph(llm, store=store)
	prefs = TravelPreferences(destination="Vũng Tàu", num_days=1, start_date=date(2026, 9, 1))

	itinerary = graph.invoke({"preferences": prefs, "flight_results": [], "hotel_results": []})

	assert llm.reset_called is True
	assert [c["step"] for c in llm.calls] == ["nghiên cứu", "lập lịch"]
	breakfast = next(a for a in itinerary.days[0].activities if a.title == "Ăn sáng bánh khọt")
	assert breakfast.place_id == "pid-bk"
	assert breakfast.lat == 10.345
	assert breakfast.lon == 107.082
	assert breakfast.is_meal is True


def test_invalid_draft_retried_once_then_error():
	wrong = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng")],
			)
		]
	)
	right = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng")],
			),
			PlannedDay(
				day=2,
				title="D2",
				activities=[PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng")],
			),
		]
	)
	prefs = TravelPreferences(destination="Vũng Tàu", num_days=2, start_date=date(2026, 9, 1))

	llm_fail = ScriptedLLM([wrong, wrong])
	graph_fail = _make_graph(llm_fail)
	with pytest.raises(ValueError, match="không trả về lịch trình hợp lệ"):
		graph_fail._plan_itinerary({"preferences": prefs, "research": ResearchFindings(), "candidates": []})
	assert len(llm_fail.calls) == 2

	llm_ok = ScriptedLLM([wrong, right])
	graph_ok = _make_graph(llm_ok)
	result = graph_ok._plan_itinerary({"preferences": prefs, "research": ResearchFindings(), "candidates": []})
	assert len(result["itinerary"].days) == 2
	assert len(llm_ok.calls) == 2


def test_research_place_looked_up_and_mentioned(monkeypatch):
	store = InMemoryPlacesStore()
	lookup_calls = []
	looked_up = Place(
		place_id="pid-new",
		name="Tian Tian Hainanese Chicken Rice",
		category="food",
		city="Singapore",
		lat=1.2804,
		lon=103.8448,
		rating=4.5,
		reviews=1200,
	)

	class FakeMaps:
		def __init__(self, api_key, country="VN"):
			self.country = country

		def search_places(self, query, city, category):
			return []

		def lookup_place(self, name, city, category, near=None):
			lookup_calls.append((name, city, category, near))
			return looked_up

	monkeypatch.setattr(travel_graph, "MapsSearchService", FakeMaps)
	graph = _make_graph(ScriptedLLM([]), store=store)
	prefs = TravelPreferences(destination="Singapore", num_days=1, start_date=date(2026, 9, 1), country="SG")
	findings = ResearchFindings(
		places=[
			ResearchPlace(
				name="Tian Tian Hainanese Chicken Rice",
				kind="food",
				meals=["breakfast"],
				source_url="https://blog.example.com/sg",
			)
		]
	)

	result = graph._collect_places({"preferences": prefs, "research": findings})

	assert len(lookup_calls) == 1
	assert lookup_calls[0][0] == "Tian Tian Hainanese Chicken Rice"
	assert result["candidates"][0].place.place_id == "pid-new"
	assert [p.place_id for p in store.fresh_places("Singapore", "food")] == ["pid-new"]
	assert ("pid-new", "web", "https://blog.example.com/sg") in store._mentions


def test_no_serpapi_no_tavily_still_plans(monkeypatch):
	monkeypatch.setattr(travel_graph, "search_sources", lambda dest, days, key: [])
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Hà Nội",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng phở", place_name="Phở Bát Đàn"),
					PlannedActivity(time="09:00", kind="visit", title="Thăm Văn Miếu", place_name="Văn Miếu"),
				],
			)
		]
	)
	llm = ScriptedLLM([draft])
	llm.config = Settings(llm_extract_timeout=45, llm_plan_timeout=60)
	graph = _make_graph(llm, serpapi_key="", tavily_key="")
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))

	itinerary = graph.invoke({"preferences": prefs, "flight_results": [], "hotel_results": []})

	assert [c["step"] for c in llm.calls] == ["lập lịch"]
	breakfast = next(a for a in itinerary.days[0].activities if a.title == "Ăn sáng phở")
	visit = next(a for a in itinerary.days[0].activities if a.title == "Thăm Văn Miếu")
	assert breakfast.location == "Phở Bát Đàn"
	assert breakfast.lat is None
	assert visit.location == "Văn Miếu"
	assert visit.lat is None


def test_fallback_notice_added():
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng")],
			)
		]
	)
	llm = ScriptedLLM([draft], fallback_after=True)
	graph = _make_graph(llm)
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))

	result = graph._plan_itinerary({"preferences": prefs, "research": ResearchFindings(), "candidates": []})
	assert FALLBACK_NOTICE in result["itinerary"].notices


def test_graph_has_no_fetch_sources_node():
	graph = object.__new__(TravelGraph)
	compiled = graph._build_graph()
	node_names = set(compiled.get_graph().nodes)
	assert "fetch_sources" not in node_names
	assert "research" in node_names
	assert "collect_places" in node_names
	assert "plan_itinerary" in node_names


def test_langgraph_entry_research_resets_llm(monkeypatch):
	from travel_agent.workflows import langgraph_entry

	seen = []

	class FakeLLM:
		def __init__(self):
			self.used_fallback = True
			self.json_mode = True

		def reset(self):
			seen.append("reset")
			self.used_fallback = False
			self.json_mode = False

	class FakeCore:
		def __init__(self):
			self.llm = FakeLLM()

		def _research(self, state):
			seen.append(("research", self.llm.used_fallback, self.llm.json_mode))
			return {"research": ResearchFindings()}

	monkeypatch.setattr(langgraph_entry, "_core", FakeCore())
	result = langgraph_entry.research({"destination": "Hà Nội", "num_days": 2, "start_date": "2026-09-01"})

	assert result == {"research": ResearchFindings()}
	assert seen == ["reset", ("research", False, False)]


def test_research_llm_failure_still_plans_from_catalog(monkeypatch):
	monkeypatch.setattr(
		travel_graph,
		"search_sources",
		lambda dest, days, key: [SourceSnippet(title="S", url="https://example.com/x", content="c")],
	)
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Ngày 1",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng", place_name="Bánh mì Phượng"),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa"),
					PlannedActivity(time="18:30", kind="dinner", title="Ăn tối"),
				],
			)
		]
	)
	llm = ScriptedLLM([RuntimeError("Bước nghiên cứu lỗi khi gọi LLM: HTTP 503: UNAVAILABLE"), draft])
	llm.config = Settings()
	graph = _make_graph(llm, serpapi_key="")
	prefs = TravelPreferences(destination="Hội An", num_days=1, start_date=date(2026, 9, 1))

	itinerary = graph.invoke({"preferences": prefs, "flight_results": [], "hotel_results": []})

	assert [c["step"] for c in llm.calls] == ["nghiên cứu", "lập lịch"]
	assert len(itinerary.days) == 1
	assert travel_graph.RESEARCH_SKIPPED_NOTICE in itinerary.notices


def test_plan_llm_failure_still_raises(monkeypatch):
	monkeypatch.setattr(travel_graph, "search_sources", lambda dest, days, key: [])
	llm = ScriptedLLM([RuntimeError("Bước lập lịch lỗi khi gọi LLM: HTTP 503")])
	llm.config = Settings()
	graph = _make_graph(llm, serpapi_key="")
	prefs = TravelPreferences(destination="Hội An", num_days=1, start_date=date(2026, 9, 1))
	with pytest.raises(RuntimeError, match="lập lịch"):
		graph.invoke({"preferences": prefs, "flight_results": [], "hotel_results": []})


def test_plan_itinerary_excludes_far_candidate_from_prompt_and_builds_options():
	city_a = _make_place("p-a", "Bãi Trước", "sight", lat=10.345, lon=107.078)
	city_a.thumbnail = "https://example.com/bt.jpg"
	city_b = _make_place("p-b", "Bạch Dinh", "sight", lat=10.348, lon=107.072)
	city_c = _make_place("p-c", "Bãi Sau", "sight", lat=10.338, lon=107.092)
	far_place = _make_place("p-far", "Hồ Đá Xanh", "sight", lat=10.585, lon=107.250)
	far_place.thumbnail = "https://example.com/hdx.jpg"

	from travel_agent.services.plan_builder import Candidate

	cands = [
		Candidate(ref="P1", name="Bãi Trước", kind="sight", place=city_a),
		Candidate(ref="P2", name="Bạch Dinh", kind="sight", place=city_b),
		Candidate(ref="P3", name="Bãi Sau", kind="sight", place=city_c),
		Candidate(ref="P4", name="Hồ Đá Xanh", kind="sight", place=far_place),
	]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Bãi Trước",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng"),
					PlannedActivity(time="09:00", kind="visit", title="Thăm Bãi Trước", place_ref="P1"),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa"),
					PlannedActivity(time="18:30", kind="dinner", title="Ăn tối"),
				],
			)
		]
	)
	llm = ScriptedLLM([draft])
	graph = _make_graph(llm, serpapi_key="")
	prefs = TravelPreferences(destination="Vũng Tàu", num_days=1, start_date=date(2026, 9, 1))

	result = graph._plan_itinerary({"preferences": prefs, "research": ResearchFindings(), "candidates": cands})
	prompt = llm.calls[0]["prompt"]
	assert "Hồ Đá Xanh" not in prompt
	assert "khu A" in prompt
	it = result["itinerary"]
	bt = next(a for a in it.days[0].activities if a.place_id == "p-a")
	assert bt.thumbnail == "https://example.com/bt.jpg"
	assert bt.category == "sight"
	assert it.options[0].name == "Hồ Đá Xanh"
	assert it.options[0].thumbnail == "https://example.com/hdx.jpg"


def test_plan_itinerary_far_candidate_named_in_notes_stays_schedulable(monkeypatch):
	city_a = _make_place("p-a", "Bãi Trước", "sight", lat=10.345, lon=107.078)
	city_b = _make_place("p-b", "Bạch Dinh", "sight", lat=10.348, lon=107.072)
	city_c = _make_place("p-c", "Bãi Sau", "sight", lat=10.338, lon=107.092)
	far_place = _make_place("p-far", "Hồ Đá Xanh", "sight", lat=10.585, lon=107.250)

	class FakeMaps:
		def __init__(self, api_key, country="VN"):
			pass

		def search_places(self, query, city, category):
			if category == "sight":
				return [city_a, city_b, city_c, far_place]
			return []

		def lookup_place(self, name, city, category, near=None):
			return None

	monkeypatch.setattr(travel_graph, "MapsSearchService", FakeMaps)
	monkeypatch.setattr(travel_graph, "search_sources", lambda dest, days, key: [])
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Hồ Đá Xanh",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng"),
					PlannedActivity(time="09:00", kind="visit", title="Hồ Đá Xanh", place_ref="P4"),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa"),
					PlannedActivity(time="18:30", kind="dinner", title="Ăn tối"),
				],
			)
		]
	)
	llm = ScriptedLLM([draft])
	graph = _make_graph(llm, serpapi_key="serp-key")
	prefs = TravelPreferences(destination="Vũng Tàu", num_days=1, start_date=date(2026, 9, 1))

	itinerary = graph.invoke(
		{
			"preferences": prefs,
			"notes": "Đi Vũng Tàu nhưng nhất định ghé Hồ Đá Xanh",
			"flight_results": [],
			"hotel_results": [],
		}
	)
	plan_call = next(c for c in llm.calls if c["step"] == "lập lịch")
	assert "Hồ Đá Xanh" in plan_call["prompt"]
	assert any(a.place_id == "p-far" for a in itinerary.days[0].activities)


def test_a_new_trip_has_near_places_on_one_day():
	near, far = 107.08, 107.16
	places = [
		_make_place(f"p{n}", f"Điểm {n}", "sight", lon=lon + n / 1000)
		for n, lon in enumerate((near, far, near, far, near, far, near, far))
	]
	candidates = [Candidate(p.place_id, p.name, "sight", place=p) for p in places]
	clocks = ("09:00", "10:30", "14:00", "16:00")
	draft = PlanDraft(days=[
		PlannedDay(day=day, title="Cả hai nơi", activities=[
			PlannedActivity(time=clock, kind="visit", title=f"Thăm {(day - 1) * 4 + n}", place_ref=f"p{(day - 1) * 4 + n}")
			for n, clock in enumerate(clocks)
		])
		for day in (1, 2)
	])
	graph = _make_graph(ScriptedLLM([draft]))
	prefs = TravelPreferences(destination="Vũng Tàu", num_days=2, start_date=date(2026, 12, 21))
	itinerary = graph._plan_itinerary({"preferences": prefs, "research": ResearchFindings(), "candidates": candidates})["itinerary"]
	for day in itinerary.days:
		seen = [stop for stop in day.activities if not stop.is_meal]
		assert len({round(stop.lon, 1) for stop in seen}) == 1
		assert all(stop.description.startswith(stop.start_time.strftime("%H:%M")) for stop in seen)
		assert day.title in itinerary.raw_text and day.title != "Cả hai nơi"
