from datetime import date, datetime, time, timedelta, timezone
import json

import pytest

from travel_agent.config.settings import Settings
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.llm_schemas import PlanDraft, PlannedActivity, PlannedDay, ResearchFindings, ResearchPlace
from travel_agent.models.place import Place, normalize_name
from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.services import maps_search_service
from travel_agent.services.itinerary_service import (
	match_itinerary_places,
	match_place,
	parse_itinerary_text,
)
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.places_store import InMemoryPlacesStore, SupabasePlacesStore
from travel_agent.workflows import travel_graph
from travel_agent.workflows.travel_graph import TravelGraph
import httpx


def _make_place(
	idx: int,
	*,
	name: str | None = None,
	category: str = "sight",
	city: str = "Hà Nội",
	lat: float = 21.0285,
	lon: float = 105.8542,
	rating: float | None = 4.5,
	reviews: int | None = 1200,
	mentions: int = 0,
) -> Place:
	return Place(
		place_id=f"pid-{category}-{idx}",
		name=name or f"Địa điểm {category} {idx}",
		category=category,
		city=city,
		lat=lat + idx * 0.001,
		lon=lon + idx * 0.001,
		address=f"Số {idx} Phố Huế, {city}",
		rating=rating,
		reviews=reviews,
		mentions=mentions,
	)


# ---------- AC2: normalize_name ----------

def test_normalize_name_strips_diacritics_punctuation_and_collapses_spaces():
	assert normalize_name("Phở Bát Đàn!") == "pho bat dan"
	assert normalize_name("Đà Nẵng — Cầu Rồng (2026)") == "da nang cau rong 2026"
	assert normalize_name("  Văn   Miếu - Quốc Tử Giám  ") == "van mieu quoc tu giam"
	assert normalize_name("ĐỀN NGỌC SƠN") == "den ngoc son"
	assert normalize_name("...") == ""


# ---------- AC3: InMemoryPlacesStore ----------

def test_in_memory_places_store_fresh_expired_upsert_and_mentions():
	now = [datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)]
	store = InMemoryPlacesStore(clock=lambda: now[0])

	p1 = _make_place(1, name="Chùa Trấn Quốc", rating=4.6)
	store.upsert([p1])
	store.add_mentions([p1.place_id], "google_maps")

	# Upsert same place_id later updates fields and refreshes timestamp.
	now[0] += timedelta(days=10)
	p2 = _make_place(2, name="Hồ Hoàn Kiếm", rating=4.7)
	store.upsert([p2])
	now[0] += timedelta(days=1)
	p1_updated = _make_place(1, name="Chùa Trấn Quốc", rating=4.8)
	store.upsert([p1_updated])
	store.add_mentions([p1.place_id], "web", source_url="https://example.com/hn")

	fresh = store.fresh_places("Ha Noi", "sight", max_age_days=30)
	assert [p.place_id for p in fresh] == [p1.place_id, p2.place_id]
	assert fresh[0].rating == 4.8
	assert fresh[0].mentions == 2
	assert fresh[1].mentions == 0

	# Advance time so p2 expires (>30 days old) while p1 is still fresh (30 days old).
	now[0] += timedelta(days=30)
	still_fresh = store.fresh_places("Hà Nội", "sight", max_age_days=30)
	assert [p.place_id for p in still_fresh] == [p1.place_id]

	# Advance 1 more day: p1 also expires.
	now[0] += timedelta(days=1)
	assert store.fresh_places("Hà Nội", "sight", max_age_days=30) == []


# ---------- AC4: MapsSearchService ----------

def test_maps_search_parses_local_results_and_skips_missing_coords(monkeypatch):
	captured = {}

	class FakeSearch:
		def __init__(self, params):
			captured["params"] = params

		def get_dict(self):
			return {
				"local_results": [
					{
						"place_id": "ChIJ_valid_1",
						"title": "Phở Gia Truyền Bát Đàn",
						"gps_coordinates": {"latitude": 21.0332, "longitude": 105.8456},
						"rating": 4.4,
						"reviews": 5320,
						"address": "49 Bát Đàn, Hoàn Kiếm, Hà Nội",
						"price": "₫₫",
						"operating_hours": {"monday": "06:00–10:00"},
						"thumbnail": "https://img.example.com/pho.jpg",
					},
					{
						"place_id": "ChIJ_no_coords",
						"title": "Quán không có tọa độ",
						"rating": 4.9,
					},
					{
						"title": "Quán không có place_id",
						"gps_coordinates": {"latitude": 21.0, "longitude": 105.8},
					},
				]
			}

	monkeypatch.setattr(maps_search_service, "GoogleSearch", FakeSearch)
	service = MapsSearchService("fake-key")
	places = service.search_places("quán ăn ngon nổi tiếng Hà Nội", "Hà Nội", "food")

	assert captured["params"]["engine"] == "google_maps"
	assert captured["params"]["type"] == "search"
	assert captured["params"]["hl"] == "vi"
	assert captured["params"]["gl"] == "vn"
	assert len(places) == 1
	assert places[0].place_id == "ChIJ_valid_1"
	assert places[0].name == "Phở Gia Truyền Bát Đàn"
	assert places[0].lat == 21.0332
	assert places[0].lon == 105.8456
	assert places[0].rating == 4.4
	assert places[0].reviews == 5320
	assert places[0].hours == {"monday": "06:00–10:00"}

	MapsSearchService("fake-key", "SG").search_places("chicken rice", "Singapore", "food")
	assert captured["params"]["gl"] == "sg"


def test_maps_search_returns_empty_on_error(monkeypatch):
	class FailingSearch:
		def __init__(self, params):
			pass

		def get_dict(self):
			raise RuntimeError("boom")

	monkeypatch.setattr(maps_search_service, "GoogleSearch", FailingSearch)
	assert MapsSearchService("fake-key").search_places("q", "Hà Nội", "sight") == []


@pytest.mark.parametrize("error, raised", [
	("Google hasn't returned any results for this query.", None),
	("Your account has run out of searches.", maps_search_service.SearchesUsedUp),
	("Invalid API key fake-key", RuntimeError),
])
def test_maps_search_tells_the_answers_of_serpapi_apart(monkeypatch, caplog, error, raised):
	class Answer:
		def __init__(self, params):
			pass

		def get_dict(self):
			return {"error": error}

	monkeypatch.setattr(maps_search_service, "GoogleSearch", Answer)
	service = MapsSearchService("fake-key")
	if raised is None:
		assert service.search_places("q", "Hà Nội", "sight", raise_on_error=True) == []
		assert not caplog.records
	else:
		with pytest.raises(raised):
			service.search_places("q", "Hà Nội", "sight", raise_on_error=True)
		# The log says why, without the key.
		assert error.split()[0] in caplog.text and "fake-key" not in caplog.text


# ---------- AC5: collect_places node ----------

def test_collect_places_uses_store_when_enough_fresh_and_calls_serpapi_only_when_short(monkeypatch):
	store = InMemoryPlacesStore()
	# Pre-populate 15 fresh sights (enough -> should NOT call SerpAPI for sight).
	store.upsert([_make_place(i, category="sight", name=f"Thắng cảnh {i}") for i in range(15)])
	# Pre-populate only 2 food places (< 15 -> should call SerpAPI for food & cafe).
	store.upsert([_make_place(i, category="food", name=f"Quán cũ {i}") for i in range(2)])

	calls: list[tuple[str, str, str]] = []

	class FakeMapsSearch:
		def __init__(self, api_key, country="VN"):
			self.api_key = api_key

		def search_places(self, query, city, category):
			calls.append((query, city, category))
			if category == "food":
				return [_make_place(100, category="food", name="Bún chả Hương Liên")]
			if category == "cafe":
				return [_make_place(200, category="cafe", name="Cà phê Giảng")]
			return []

		def lookup_place(self, name, city, category, near=None):
			return None

	monkeypatch.setattr(travel_graph, "MapsSearchService", FakeMapsSearch)
	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="serp-key")
	graph.places_store = store

	prefs = TravelPreferences(destination="Hà Nội", num_days=2, start_date=date(2026, 9, 1))
	research = ResearchFindings(
		places=[
			ResearchPlace(
				name="Bún chả Hương Liên",
				kind="food",
				meals=["lunch"],
				source_url="https://food.example.com/ha-noi",
			),
			ResearchPlace(name="Cà phê Giảng", kind="cafe"),
		]
	)
	result = graph._collect_places({"preferences": prefs, "research": research})

	assert [c[2] for c in calls] == ["food", "cafe"]
	candidates = result["candidates"]
	by_name = {c.name: c for c in candidates}
	assert "Bún chả Hương Liên" in by_name
	assert "Cà phê Giảng" in by_name
	# 1 google_maps mention + 1 web mention (only when source_url is present)
	assert by_name["Bún chả Hương Liên"].mentions == 2
	assert by_name["Cà phê Giảng"].mentions == 1

	# Check stored web mention URLs and google_maps query source_url.
	web_mentions = [m for m in store._mentions if m[1] == "web"]
	url_by_pid = {pid: url for pid, _, url in web_mentions}
	assert url_by_pid[by_name["Bún chả Hương Liên"].place.place_id] == "https://food.example.com/ha-noi"
	assert by_name["Cà phê Giảng"].place.place_id not in url_by_pid

	gm_mentions = [m for m in store._mentions if m[1] == "google_maps"]
	gm_url_by_pid = {pid: url for pid, _, url in gm_mentions}
	assert gm_url_by_pid[by_name["Bún chả Hương Liên"].place.place_id] == "quán ăn ngon nổi tiếng Hà Nội"


def test_collect_places_without_serpapi_key_returns_empty_and_planning_still_runs():
	class FakeLLM:
		def __init__(self):
			self.prompts: list[str] = []
			self.used_fallback = False

		def run(self, prompt, schema, *, step, deadline, description="", instructions=()):
			self.prompts.append(prompt)
			return PlanDraft(
				days=[
					PlannedDay(
						day=1,
						title="Hà Nội",
						activities=[
							PlannedActivity(time="08:00", kind="visit", title="Tham quan Văn Miếu", place_name="Văn Miếu - Quốc Tử Giám")
						],
					)
				]
			)

	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="")
	graph.places_store = InMemoryPlacesStore()
	graph.llm = FakeLLM()

	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))
	collected = graph._collect_places({"preferences": prefs, "research": ResearchFindings()})
	assert collected == {"candidates": []}

	planned = graph._plan_itinerary(
		{
			"preferences": prefs,
			"research": ResearchFindings(),
			"candidates": collected["candidates"],
		}
	)
	assert len(planned["itinerary"].days) == 1
	assert "Danh sách địa điểm ứng viên" not in graph.llm.prompts[0]


def test_collect_places_handles_store_error_without_breaking_run():
	class BrokenStore:
		def fresh_places(self, city, category, max_age_days=30):
			raise ConnectionError("supabase down")

		def upsert(self, places):
			raise ConnectionError("supabase down")

		def add_mentions(self, place_ids, source, source_url=None):
			raise ConnectionError("supabase down")

	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="serp-key")
	graph.places_store = BrokenStore()
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))

	assert graph._collect_places({"preferences": prefs}) == {"candidates": []}


# ---------- AC7: matching + optimize_routes skips geocoding matched places ----------

def test_match_itinerary_places_exact_and_substring_and_ignores_short():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Hà Nội
08:00 Tham quan | Văn Miếu - Quốc Tử Giám
12:00 Ăn trưa | Bún chả Hương Liên
15:00 Dạo chơi | Hồ
"""
	)
	candidates = [
		_make_place(
			1,
			name="Văn Miếu - Quốc Tử Giám",
			lat=21.0276,
			lon=105.8355,
			rating=4.6,
			reviews=15000,
		),
		_make_place(
			2,
			category="food",
			name="Quán Bún Chả Hương Liên (Obama)",
			lat=21.0181,
			lon=105.8527,
			rating=4.2,
			reviews=8400,
		),
		_make_place(
			3,
			name="Hồ Hoàn Kiếm",
			lat=21.0287,
			lon=105.8524,
			rating=4.7,
			reviews=20000,
		),
	]

	match_itinerary_places(itinerary, candidates)
	acts = itinerary.days[0].activities

	assert acts[0].place_id == "pid-sight-1"
	assert (acts[0].lat, acts[0].lon) == (21.0276 + 0.001, 105.8355 + 0.001)
	assert acts[0].rating == 4.6
	assert acts[0].reviews == 15000

	assert acts[1].place_id == "pid-food-2"
	assert acts[1].rating == 4.2

	# "Hồ" normalizes to "ho" (len 2 < 6) -> must NOT match "Hồ Hoàn Kiếm".
	assert acts[2].place_id is None
	assert acts[2].lat is None


def test_optimize_routes_geocodes_only_activities_without_coords(monkeypatch):
	geocoded: list[str] = []

	class FakeRouting:
		def __init__(self, api_key, country="VN"):
			pass

		def geocode(self, location, destination):
			geocoded.append(location)
			return (21.05, 105.85)

		def matrix(self, coords, transport):
			return ([[0, 600], [600, 0]], [[0, 3000], [3000, 0]])

	monkeypatch.setattr(travel_graph, "RoutingService", FakeRouting)
	graph = object.__new__(TravelGraph)
	graph.config = Settings(ors_api_key="ors-key")

	itinerary = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Hà Nội",
				activities=[
					ItineraryActivity(
						1,
						"Văn Miếu",
						start_time=time(8, 0),
						location="Văn Miếu",
						lat=21.0276,
						lon=105.8355,
						place_id="pid-1",
					),
					ItineraryActivity(
						1,
						"Quán mới",
						start_time=time(10, 0),
						location="Quán mới",
					),
				],
			)
		]
	)
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))
	result = graph._optimize_routes({"preferences": prefs, "itinerary": itinerary})

	assert geocoded == ["Quán mới"]
	assert len(result["itinerary"].days[0].legs) == 1


def test_graph_routes_all_branches_through_collect_places_before_plan():
	graph = object.__new__(TravelGraph)
	compiled = graph._build_graph()
	edges = {(edge.source, edge.target) for edge in compiled.get_graph().edges}

	assert ("search_flights", "collect_places") in edges
	assert ("route_hotels", "collect_places") in edges
	assert ("search_hotels", "collect_places") in edges
	assert ("collect_places", "plan_itinerary") in edges
	assert ("search_flights", "plan_itinerary") not in edges
	assert ("route_hotels", "plan_itinerary") not in edges
	assert ("search_hotels", "plan_itinerary") not in edges


# ---------- Fix round 1: dedupe, upsert preservation, strict matching, mock transport ----------

def test_in_memory_store_dedupes_mentions_and_preserves_category_and_non_null_fields():
	store = InMemoryPlacesStore()
	original = Place(
		place_id="pid-keep",
		name="Hồ Tây",
		category="sight",
		city="Hà Nội",
		lat=21.05,
		lon=105.82,
		address="Tây Hồ, Hà Nội",
		rating=4.7,
		reviews=3000,
		price="Miễn phí",
	)
	store.upsert([original])

	# Re-upserting under another category with nulls must keep original category and fields.
	incoming = Place(
		place_id="pid-keep",
		name="Hồ Tây",
		category="cafe",
		city="Hà Nội",
		lat=21.05,
		lon=105.82,
		address="",
		rating=None,
		reviews=None,
		price=None,
	)
	store.upsert([incoming])

	# Duplicate mentions from the same (source, source_url) count once.
	store.add_mentions(["pid-keep"], "google_maps", source_url="điểm tham quan nổi tiếng Hà Nội")
	store.add_mentions(["pid-keep"], "google_maps", source_url="điểm tham quan nổi tiếng Hà Nội")
	store.add_mentions(["pid-keep"], "web", source_url="https://example.com/1")
	store.add_mentions(["pid-keep"], "web", source_url="https://example.com/1")
	store.add_mentions(["pid-keep"], "web", source_url="https://example.com/2")

	assert store.fresh_places("Hà Nội", "cafe") == []
	sights = store.fresh_places("Hà Nội", "sight")
	assert len(sights) == 1
	assert sights[0].category == "sight"
	assert sights[0].address == "Tây Hồ, Hà Nội"
	assert sights[0].rating == 4.7
	assert sights[0].reviews == 3000
	assert sights[0].price == "Miễn phí"
	assert sights[0].mentions == 3


def test_match_place_whole_word_length_token_and_bare_city_guards():
	candidates = [
		_make_place(1, name="Bún chả Hà Nội", category="food", city="Hà Nội"),
		_make_place(2, name="Văn Miếu - Quốc Tử Giám", category="sight", city="Hà Nội"),
		_make_place(3, name="Chợ đêm Nha Trang", category="sight", city="Nha Trang"),
		_make_place(4, name="Hoankiem Lake", category="sight", city="Hà Nội"),
	]

	assert match_place("Hà Nội", candidates, destination="Hà Nội") is None
	assert match_place("Nha Trang", candidates, destination="Nha Trang") is None
	assert match_place("Văn Miếu", candidates, destination="Hà Nội").place_id == "pid-sight-2"
	# Whole-word check: partial token inside a word must not match.
	assert match_place("Văn Miếuu", candidates, destination="Hà Nội") is None
	# Single token even with >= 8 chars must not match via containment.
	assert match_place("Hoankiem", candidates, destination="Hà Nội") is None


def test_collect_places_isolates_per_category_store_errors(monkeypatch):
	good_sight = _make_place(1, category="sight", name="Hồ Hoàn Kiếm")
	good_cafe = _make_place(2, category="cafe", name="Cà phê Giảng")

	class PartiallyBrokenStore:
		def fresh_places(self, city, category, max_age_days=30):
			if category == "food":
				raise ConnectionError("food query timeout")
			if category == "sight":
				return [good_sight] * 15
			return [good_cafe] * 15

		def upsert(self, places):
			pass

		def add_mentions(self, place_ids, source, source_url=None):
			pass

	class FakeMapsSearch:
		def __init__(self, api_key, country="VN"):
			pass

		def search_places(self, query, city, category):
			return [_make_place(300, category=category, name="Phở Thìn Lò Đúc")]

	monkeypatch.setattr(travel_graph, "MapsSearchService", FakeMapsSearch)
	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="serp-key")
	graph.places_store = PartiallyBrokenStore()
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))

	result = graph._collect_places({"preferences": prefs, "research": ResearchFindings()})
	names = {cand.name for cand in result["candidates"]}
	# The broken food category still gets SerpAPI results instead of being dropped.
	assert names == {"Hồ Hoàn Kiếm", "Cà phê Giảng", "Phở Thìn Lò Đúc"}


def test_collect_places_keeps_serpapi_results_when_saving_fails(monkeypatch):
	class DownStore:
		def fresh_places(self, city, category, max_age_days=30):
			return []

		def upsert(self, places):
			raise ConnectionError("supabase down")

		def add_mentions(self, place_ids, source, source_url=None):
			raise ConnectionError("supabase down")

	class FakeMapsSearch:
		def __init__(self, api_key, country="VN"):
			pass

		def search_places(self, query, city, category):
			return [_make_place({"sight": 1, "food": 2, "cafe": 3}[category], category=category, name=f"Địa điểm {category} số một")]

	monkeypatch.setattr(travel_graph, "MapsSearchService", FakeMapsSearch)
	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="serp-key")
	graph.places_store = DownStore()
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))

	result = graph._collect_places({"preferences": prefs, "research": ResearchFindings()})
	assert len(result["candidates"]) == 3


def test_supabase_places_store_request_shape_with_mock_transport():
	seen: list[httpx.Request] = []

	def handler(request: httpx.Request) -> httpx.Response:
		seen.append(request)
		path = request.url.path
		if path == "/rest/v1/rpc/upsert_places":
			return httpx.Response(204)
		if path == "/rest/v1/place_mentions":
			return httpx.Response(201)
		if path == "/rest/v1/places":
			return httpx.Response(
				200,
				json=[
					{
						"place_id": "pid-1",
						"name": "Chùa Trấn Quốc",
						"category": "sight",
						"lat": 21.0479,
						"lon": 105.8369,
						"address": "Thanh Niên, Hà Nội",
						"rating": 4.6,
						"reviews": 9800,
						"price": None,
						"hours": None,
						"thumbnail": None,
						"refreshed_at": "2026-05-01T00:00:00+00:00",
					}
				],
			)
		if path == "/rest/v1/rpc/place_mention_counts":
			return httpx.Response(200, json=[{"place_id": "pid-1", "mentions": 4}])
		return httpx.Response(404)

	store = SupabasePlacesStore(
		"https://demo.supabase.co",
		"header.payload.sig",
		transport=httpx.MockTransport(handler),
	)

	place = _make_place(1, name="Chùa Trấn Quốc")
	place.place_id = "pid-1"
	store.upsert([place])
	store.add_mentions(["pid-1", "pid-1"], "web", source_url=None)
	places = store.fresh_places("Hà Nội", "sight", max_age_days=30)

	assert len(seen) == 4
	# 1. upsert via RPC
	upsert_req = seen[0]
	assert upsert_req.method == "POST"
	assert upsert_req.url.path == "/rest/v1/rpc/upsert_places"
	assert upsert_req.headers["apikey"] == "header.payload.sig"
	assert upsert_req.headers["authorization"] == "Bearer header.payload.sig"
	upsert_body = json.loads(upsert_req.content)
	assert len(upsert_body["p_rows"]) == 1
	assert upsert_body["p_rows"][0]["place_id"] == "pid-1"

	# 2. add_mentions with ignore-duplicates & on_conflict
	mention_req = seen[1]
	assert mention_req.method == "POST"
	assert mention_req.url.path == "/rest/v1/place_mentions"
	assert mention_req.url.params["on_conflict"] == "place_id,source,source_url"
	assert mention_req.headers["prefer"] == "resolution=ignore-duplicates"
	assert json.loads(mention_req.content) == [
		{"place_id": "pid-1", "source": "web", "source_url": ""}
	]

	# 3. fresh_places GET with gte cutoff
	fresh_req = seen[2]
	assert fresh_req.method == "GET"
	assert fresh_req.url.path == "/rest/v1/places"
	assert fresh_req.url.params["city_norm"] == "eq.ha noi"
	assert fresh_req.url.params["category"] == "eq.sight"
	assert fresh_req.url.params["refreshed_at"].startswith("gte.")

	# 4. place_mention_counts RPC
	rpc_req = seen[3]
	assert rpc_req.method == "POST"
	assert rpc_req.url.path == "/rest/v1/rpc/place_mention_counts"
	assert json.loads(rpc_req.content) == {"p_ids": ["pid-1"]}
	assert len(places) == 1
	assert places[0].mentions == 4




# ---------- Off-list planned places are looked up on Google Maps ----------


def test_search_places_reads_single_place_results(monkeypatch):
	class FakeSearch:
		def __init__(self, params):
			pass

		def get_dict(self):
			return {
				"place_results": {
					"place_id": "pho-au-trieu",
					"title": "Phở Ấu Triệu",
					"gps_coordinates": {"latitude": 21.0287, "longitude": 105.8497},
					"rating": 4.4,
					"reviews": 900,
				}
			}

	monkeypatch.setattr(maps_search_service, "GoogleSearch", FakeSearch)
	places = MapsSearchService("k").search_places("Phở Ấu Triệu, Hà Nội", "Hà Nội", "food")
	assert [p.place_id for p in places] == ["pho-au-trieu"]


def test_lookup_place_rejects_results_far_from_city(monkeypatch):
	far = _make_place(1, name="Chùa Trấn Quốc", lat=9.60, lon=105.97)  # Sóc Trăng
	near = _make_place(2, name="Chùa Trấn Quốc", lat=21.048, lon=105.837)
	results = [far, near]
	monkeypatch.setattr(MapsSearchService, "search_places", lambda self, q, c, cat: results)
	service = MapsSearchService("k")
	assert service.lookup_place("Chùa Trấn Quốc", "Hà Nội", "sight", near=(21.03, 105.85)).place_id == near.place_id
	results.pop()
	assert service.lookup_place("Chùa Trấn Quốc", "Hà Nội", "sight", near=(21.03, 105.85)) is None


def test_resolve_unmatched_places_fills_coords_and_grows_catalog(monkeypatch):
	looked_up: list[tuple[str, str]] = []

	def fake_lookup(self, name, city, category, near=None, max_km=40.0):
		looked_up.append((name, category))
		if name == "Không tồn tại":
			return None
		return _make_place(len(looked_up) + 50, name=name, category=category, lat=21.03, lon=105.85)

	monkeypatch.setattr(MapsSearchService, "lookup_place", fake_lookup)
	matched = ItineraryActivity(day_number=1, title="Văn Miếu", location="Văn Miếu", lat=21.02, lon=105.83)
	pho = ItineraryActivity(day_number=1, title="Ăn sáng phở", location="Phở Ấu Triệu", is_meal=True)
	cafe = ItineraryActivity(day_number=1, title="Cà phê trứng", location="Giảng Cà Phê")
	missing = ItineraryActivity(day_number=1, title="Đi dạo", location="Không tồn tại")
	city_only = ItineraryActivity(day_number=1, title="Dạo phố", location="Hà Nội")
	itinerary = Itinerary(days=[ItineraryDay(day_number=1, activities=[matched, pho, cafe, missing, city_only])])

	store = InMemoryPlacesStore()
	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="serp-key")
	graph.places_store = store
	graph._resolve_unmatched_places(itinerary, "Hà Nội", [_make_place(1)])

	assert sorted(looked_up) == sorted([("Phở Ấu Triệu", "food"), ("Giảng Cà Phê", "cafe"), ("Không tồn tại", "sight")])
	assert pho.lat is not None and pho.place_id is not None and pho.rating == 4.5
	assert cafe.lat is not None
	assert missing.lat is None and city_only.lat is None
	assert matched.lat == 21.02  # already matched activities are left alone
	assert {p.name for p in store.fresh_places("Hà Nội", "food")} == {"Phở Ấu Triệu"}


def test_resolve_unmatched_places_skips_without_serpapi_key(monkeypatch):
	monkeypatch.setattr(MapsSearchService, "lookup_place", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call")))
	activity = ItineraryActivity(day_number=1, title="Phở", location="Phở Ấu Triệu", is_meal=True)
	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="")
	graph.places_store = InMemoryPlacesStore()
	graph._resolve_unmatched_places(Itinerary(days=[ItineraryDay(day_number=1, activities=[activity])]), "Hà Nội", [])
	assert activity.lat is None


# ---------- Task 1: Place.meals ----------

def test_upsert_unions_meals():
	store = InMemoryPlacesStore()
	p1 = _make_place(1, category="food", name="Phở Sáng")
	p1.meals = ["breakfast"]
	store.upsert([p1])

	p2 = _make_place(1, category="food", name="Phở Sáng")
	p2.meals = []
	store.upsert([p2])
	assert store.fresh_places("Hà Nội", "food")[0].meals == ["breakfast"]

	p3 = _make_place(1, category="food", name="Phở Sáng")
	p3.meals = ["lunch"]
	store.upsert([p3])
	assert store.fresh_places("Hà Nội", "food")[0].meals == ["breakfast", "lunch"]


def test_supabase_upsert_sends_meals():
	seen: list[httpx.Request] = []

	def handler(request: httpx.Request) -> httpx.Response:
		seen.append(request)
		return httpx.Response(204)

	store = SupabasePlacesStore(
		"https://demo.supabase.co",
		"sb_secret_test",
		transport=httpx.MockTransport(handler),
	)
	place = _make_place(1, category="food", name="Bánh Mì")
	place.meals = ["breakfast", "lunch"]
	store.upsert([place])

	assert len(seen) == 1
	body = json.loads(seen[0].content)
	assert body["p_rows"][0]["meals"] == ["breakfast", "lunch"]


def test_fresh_places_reads_meals():
	seen: list[httpx.Request] = []

	def handler(request: httpx.Request) -> httpx.Response:
		seen.append(request)
		if request.url.path == "/rest/v1/places":
			return httpx.Response(
				200,
				json=[
					{
						"place_id": "pid-1",
						"name": "Phở Bát Đàn",
						"category": "food",
						"lat": 21.0332,
						"lon": 105.8456,
						"address": "49 Bát Đàn",
						"rating": 4.4,
						"reviews": 5000,
						"price": None,
						"hours": None,
						"thumbnail": None,
						"meals": ["breakfast", "lunch"],
						"refreshed_at": "2026-05-01T00:00:00+00:00",
					}
				],
			)
		if request.url.path == "/rest/v1/rpc/place_mention_counts":
			return httpx.Response(200, json=[{"place_id": "pid-1", "mentions": 1}])
		return httpx.Response(404)

	store = SupabasePlacesStore(
		"https://demo.supabase.co",
		"sb_secret_test",
		transport=httpx.MockTransport(handler),
	)
	places = store.fresh_places("Hà Nội", "food", max_age_days=30)

	assert "meals" in seen[0].url.params["select"].split(",")
	assert len(places) == 1
	assert places[0].meals == ["breakfast", "lunch"]


def test_match_itinerary_places_copies_thumbnail_and_category():
	from travel_agent.services.itinerary_service import match_itinerary_places

	place = _make_place(1, category="sight", name="Hồ Gươm")
	place.thumbnail = "https://example.com/hg.jpg"
	activity = ItineraryActivity(day_number=1, title="Dạo Hồ Gươm", location="Hồ Gươm")
	it = Itinerary(days=[ItineraryDay(day_number=1, activities=[activity])])

	match_itinerary_places(it, [place], destination="Hà Nội")
	assert activity.place_id == place.place_id
	assert activity.thumbnail == "https://example.com/hg.jpg"
	assert activity.category == "sight"


def _found(place_id, category, lat, lon):
	return Place(place_id, place_id, category, "Singapore", lat, lon)


@pytest.mark.parametrize("sights", [[("Merlion", 1.287, 103.855)], []])
def test_places_of_the_same_name_far_away_are_neither_used_nor_saved(monkeypatch, sights):
	class FakeMaps:
		def __init__(self, api_key, country="VN"):
			pass

		def search_places(self, query, city, category):
			if category == "sight":
				return [_found(name, "sight", lat, lon) for name, lat, lon in sights]
			if category == "food":
				near = [_found("Lau Pa Sat", "food", 1.281, 103.85), _found("Zam Zam", "food", 1.302, 103.859)]
				return [_found("Cơm gà Singapore Quận 3", "food", 10.78, 106.68), *near]
			return []

	monkeypatch.setattr(travel_graph, "MapsSearchService", FakeMaps)
	graph = object.__new__(TravelGraph)
	graph.config, graph.places_store = Settings(serpapi_api_key="k"), InMemoryPlacesStore()
	prefs = TravelPreferences("Singapore", 2, date(2027, 1, 8), country="SG")
	names = {candidate.name for candidate in graph._collect_places({"preferences": prefs})["candidates"]}
	assert names == {"Lau Pa Sat", "Zam Zam", *(name for name, *_ in sights)}
	assert {place.name for place in graph.places_store.fresh_places("Singapore", "food")} == {"Lau Pa Sat", "Zam Zam"}


def test_enough_saved_places_are_not_searched_again_for_half_a_year():
	from travel_agent.services.place_search import stock_catalog

	class Maps:
		asked = 0

		def search_places(self, *_, **__):
			Maps.asked += 1
			return []

	now = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
	store = InMemoryPlacesStore(clock=lambda: now[0])
	number = 0
	for category in ("sight", "food", "cafe"):
		for _ in range(10):
			number += 1
			store.upsert([_make_place(number, category=category, name=f"Nơi {number}")])
	now[0] += timedelta(days=179)
	assert len(stock_catalog(store, Maps(), "Hà Nội")) == 30 and Maps.asked == 0
	now[0] += timedelta(days=2)
	stock_catalog(store, Maps(), "Hà Nội")
	assert Maps.asked == 3


def test_an_article_place_gets_its_position_from_open_data(open_data):
	import gzip
	import json

	rows = [["Phở Bát Đàn", "food", 21.0335, 105.8466, "49 Bát Đàn"], ["Văn Miếu", "sight", 21.0277, 105.8355, ""]]
	(open_data / "ha-noi.osm.json.gz").write_bytes(gzip.compress(json.dumps(rows).encode()))
	graph = object.__new__(TravelGraph)
	graph.config = Settings()
	graph.places_store = InMemoryPlacesStore()
	findings = ResearchFindings(
		places=[ResearchPlace(name=name, kind=kind, source_url="https://bao.vn/a") for name, kind in (
			("Phở Bát Đàn", "food"), ("Văn Miếu", "sight"), ("Quán Chưa Ai Biết", "food"),
		)]
	)  # fmt: skip
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))
	pho, temple, unknown = graph._collect_places({"preferences": prefs, "research": findings})["candidates"]
	assert (pho.place.lat, temple.place.lat, unknown.place) == (21.0335, 21.0277, None)
	assert pho.place.mentions == temple.place.mentions == 1
	assert graph.places_store.fresh_places("Hà Nội", "food") == []


# ---------- AC4-AC6: famous sights and low-SerpAPI collection ----------


def test_stock_catalog_joins_famous_sights_prefers_saved_and_skips_google_for_sights(open_data):
	import gzip
	from travel_agent.services.place_search import stock_catalog

	famous_rows = [[f"Thắng cảnh {i}", "sight", 21.02 + i * 0.001, 105.84, ""] for i in range(12)]
	famous_rows[0][0] = "Hồ Hoàn Kiếm"
	(open_data / "ha-noi.famous.json.gz").write_bytes(gzip.compress(json.dumps(famous_rows).encode()))

	store = InMemoryPlacesStore()
	saved_lake = _make_place(1, name="Hồ Hoàn Kiếm", category="sight", rating=4.8, reviews=25000)
	store.upsert([saved_lake])

	class CountingMaps:
		def __init__(self, country="VN"):
			self.country = country
			self.calls: list[str] = []

		def search_places(self, query, city, category):
			self.calls.append(category)
			return [_make_place(100 + len(self.calls), category=category, city=city, name=f"Mới {category}")]

	vn_maps = CountingMaps("VN")
	catalog = stock_catalog(store, vn_maps, "Hà Nội")
	assert vn_maps.calls == ["food", "cafe"]
	sights = [p for p in catalog if p.category == "sight"]
	assert len(sights) == 12
	lakes = [p for p in sights if normalize_name(p.name) == "ho hoan kiem"]
	assert len(lakes) == 1 and lakes[0].place_id == saved_lake.place_id and lakes[0].rating == 4.8

	# Abroad: famous sights are never joined and all 3 categories are searched.
	sg_maps = CountingMaps("SG")
	stock_catalog(InMemoryPlacesStore(), sg_maps, "Hà Nội", country="SG")
	assert sg_maps.calls == ["sight", "food", "cafe"]


def test_collect_places_vn_counts_searches_rematches_and_drops_unpositioned_when_enough(monkeypatch, open_data):
	import gzip

	famous_rows = [[f"Điểm nổi tiếng {i}", "sight", 21.02 + i * 0.001, 105.84, ""] for i in range(12)]
	famous_rows[0][0] = "Hồ Hoàn Kiếm"
	(open_data / "ha-noi.famous.json.gz").write_bytes(gzip.compress(json.dumps(famous_rows).encode()))
	open_food = [["Phở Bát Đàn", "food", 21.0335, 105.8466, "49 Bát Đàn"]]
	(open_data / "ha-noi.overture.json.gz").write_bytes(gzip.compress(json.dumps(open_food).encode()))

	search_calls: list[str] = []
	lookup_calls: list[str] = []

	class CountingMaps:
		def __init__(self, api_key, country="VN"):
			self.country = country

		def search_places(self, query, city, category):
			search_calls.append(category)
			if category == "food":
				return [
					_make_place(10, category="food", name="Bún chả Hương Liên"),
					*[_make_place(11 + i, category="food", name=f"Quán ngon {i}") for i in range(10)],
				]
			if category == "cafe":
				return [_make_place(30 + i, category="cafe", name=f"Quán cà phê {i}") for i in range(10)]
			return []

		def lookup_place(self, name, city, category, near=None):
			lookup_calls.append(name)
			return None

	monkeypatch.setattr(travel_graph, "MapsSearchService", CountingMaps)
	store = InMemoryPlacesStore()
	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="serp-key")
	graph.places_store = store

	prefs = TravelPreferences(destination="Hà Nội", num_days=2, start_date=date(2026, 9, 1))
	findings = ResearchFindings(
		places=[
			ResearchPlace(name="Hồ Hoàn Kiếm", kind="sight", source_url="https://bao.vn/1"),
			ResearchPlace(name="Phở Bát Đàn", kind="food", source_url="https://bao.vn/1"),
			ResearchPlace(name="Bún chả Hương Liên", kind="food", source_url="https://bao.vn/1"),
			ResearchPlace(name="Quán Không Có Vị Trí", kind="food", source_url="https://bao.vn/1"),
		]
	)
	first = graph._collect_places({"preferences": prefs, "research": findings})["candidates"]
	# Famous sights cover sight (>=10), so only food and cafe are searched once; zero per-name lookups.
	assert search_calls == ["food", "cafe"]
	assert lookup_calls == []
	by_name = {cand.name: cand for cand in first}
	assert by_name["Hồ Hoàn Kiếm"].place is not None and by_name["Hồ Hoàn Kiếm"].place.mentions == 1
	assert by_name["Phở Bát Đàn"].place is not None and by_name["Phở Bát Đàn"].place.place_id == ""
	assert by_name["Bún chả Hương Liên"].place.place_id == "pid-food-10"
	# Food has >= 10 positioned places, so unpositioned research names are dropped from candidates.
	assert "Quán Không Có Vị Trí" not in by_name

	# Second trip to the same town costs 0 SerpAPI searches.
	search_calls.clear()
	graph._collect_places({"preferences": prefs, "research": findings})
	assert search_calls == [] and lookup_calls == []


def test_collect_places_vn_skips_google_when_open_data_reaches_ten_and_survives_errors(monkeypatch, open_data):
	import gzip

	famous_rows = [[f"Thắng cảnh {i}", "sight", 21.02 + i * 0.001, 105.84, ""] for i in range(10)]
	open_food = [[f"Phở Ngon Số {i}", "food", 21.03 + i * 0.001, 105.84, ""] for i in range(10)]
	(open_data / "ha-noi.famous.json.gz").write_bytes(gzip.compress(json.dumps(famous_rows).encode()))
	(open_data / "ha-noi.overture.json.gz").write_bytes(gzip.compress(json.dumps(open_food).encode()))

	search_calls: list[str] = []

	class FailingMaps:
		def __init__(self, api_key, country="VN"):
			self.country = country

		def search_places(self, query, city, category):
			search_calls.append(category)
			raise maps_search_service.SearchesUsedUp

	monkeypatch.setattr(travel_graph, "MapsSearchService", FailingMaps)
	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="serp-key")
	graph.places_store = InMemoryPlacesStore()
	prefs = TravelPreferences(destination="Hà Nội", num_days=2, start_date=date(2026, 9, 1))
	findings = ResearchFindings(
		places=[
			*[ResearchPlace(name=f"Phở Ngon Số {i}", kind="food") for i in range(10)],
			ResearchPlace(name="Cà Phê Bí Ẩn", kind="cafe"),
		]
	)
	cands = graph._collect_places({"preferences": prefs, "research": findings})["candidates"]
	# Both sight (famous) and food (open data) already have 10 positioned places; only cafe asks Google.
	assert search_calls == ["cafe"]
	# SerpAPI failed, so cafe has < 10 positioned places and keeps the unpositioned cafe name so planning goes on.
	names = {cand.name for cand in cands}
	assert "Cà Phê Bí Ẩn" in names and "Phở Ngon Số 0" in names and "Thắng cảnh 0" in names


def test_resolve_unmatched_places_vn_uses_open_data_first_and_caps_google_at_three(monkeypatch, open_data):
	import gzip

	rows = [
		["Phở Bát Đàn", "food", 21.0335, 105.8466, "49 Bát Đàn"],
		["Chùa Trấn Quốc", "sight", 21.0479, 105.8369, ""],
	]
	(open_data / "ha-noi.osm.json.gz").write_bytes(gzip.compress(json.dumps(rows).encode()))

	looked_up: list[str] = []

	def fake_lookup(self, name, city, category, near=None, max_km=40.0):
		looked_up.append(name)
		return _make_place(len(looked_up) + 50, name=name, category=category, city=city, lat=21.03, lon=105.85)

	monkeypatch.setattr(MapsSearchService, "lookup_place", fake_lookup)
	acts = [
		ItineraryActivity(1, "Ăn sáng", location="Phở Bát Đàn", is_meal=True),
		ItineraryActivity(1, "Thăm chùa", location="Chùa Trấn Quốc"),
		*[ItineraryActivity(1, f"Điểm lạ {i}", location=f"Quán Lạ Số {i}") for i in range(1, 6)],
	]
	itinerary = Itinerary(days=[ItineraryDay(1, activities=acts)])
	graph = object.__new__(TravelGraph)
	graph.config = Settings(serpapi_api_key="serp-key")
	graph.places_store = InMemoryPlacesStore()
	graph._resolve_unmatched_places(itinerary, "Hà Nội", [_make_place(1)], country="VN")

	# Two resolved from open data (0 Google calls), and only the first 3 remaining asked Google.
	assert acts[0].lat == 21.0335 and acts[0].place_id is None
	assert acts[1].lat == 21.0479 and acts[1].place_id is None
	assert looked_up == ["Quán Lạ Số 1", "Quán Lạ Số 2", "Quán Lạ Số 3"]
	assert all(act.lat is not None for act in acts[2:5])
	assert all(act.lat is None for act in acts[5:])

	# Abroad keeps unlimited per-name lookups.
	looked_up.clear()
	sg_acts = [ItineraryActivity(1, f"Stop {i}", location=f"Spot {i}") for i in range(1, 6)]
	graph._resolve_unmatched_places(Itinerary(days=[ItineraryDay(1, activities=sg_acts)]), "Singapore", [], country="SG")
	assert len(looked_up) == 5
