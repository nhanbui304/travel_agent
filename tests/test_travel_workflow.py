from datetime import date, time

from travel_agent.config.settings import Settings
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.services import travel_search_service
from travel_agent.services.web_content_service import extract_urls
from travel_agent.workflows import travel_graph
from travel_agent.workflows.travel_graph import TravelGraph, _planner_context


def test_flight_and_hotel_search_are_opt_in():
	preferences = TravelPreferences(
		destination="Hanoi",
		num_days=4,
		start_date=date(2026, 9, 11),
	)

	assert preferences.include_flights is False
	assert preferences.include_hotels is False


def test_serpapi_results_are_normalized_without_network(monkeypatch):
	class FakeSearch:
		def __init__(self, params):
			self.params = params

		def get_dict(self):
			return {
				"best_flights": [
					{
						"flights": [
							{
								"airline": "Vietnam Airlines",
								"flight_number": "VN123",
								"departure_airport": {"id": "SGN", "time": "2026-09-11 08:00"},
								"arrival_airport": {"id": "HAN", "time": "2026-09-11 10:10"},
							}
						],
						"price": 1500000,
					}
				]
			}

	monkeypatch.setattr(travel_search_service, "GoogleSearch", FakeSearch)
	service = travel_search_service.TravelSearchService("test-key")
	results = service.search_flights(
		"SGN",
		"HAN",
		date(2026, 9, 11),
		date(2026, 9, 15),
	)

	assert results[0].airline == "Vietnam Airlines"
	assert results[0].price == 1500000


def test_extract_urls_ignores_local_urls_and_limits_sources():
	text = "https://example.com/a https://localhost/private https://example.com/b https://example.com/c"

	assert extract_urls(text, limit=2) == [
		"https://example.com/a",
		"https://example.com/b",
	]


def test_planner_context_is_capped_for_small_models():
	context = _planner_context(
		{
			"research_results": "r" * 20000,
			"fetched_pages": [
				{"url": "https://example.com", "content": "p" * 10000}
			],
			"flight_results": [],
			"hotel_results": [],
		}
	)

	assert "r" * 10000 in context
	assert "r" * 10001 not in context
	assert "p" * 2000 in context
	assert "p" * 2001 not in context


def test_optimize_routes_skips_cleanly_without_ors_key():
	graph = object.__new__(TravelGraph)
	graph.config = Settings(ors_api_key="")
	itinerary = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Hà Nội",
				activities=[
					ItineraryActivity(1, "Tham quan Văn Miếu", start_time=time(8, 0), location="Văn Miếu"),
					ItineraryActivity(1, "Dạo Hồ Gươm", start_time=time(10, 0), location="Hồ Gươm"),
				],
			)
		]
	)
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))

	result = graph._optimize_routes({"preferences": prefs, "itinerary": itinerary})

	day = result["itinerary"].days[0]
	assert day.legs == []
	assert day.suggestion is None
	assert day.activities[0].lat is None


def test_optimize_routes_populates_legs_and_suggestion_with_mocked_ors(monkeypatch):
	class FakeRouting:
		def __init__(self, api_key):
			self.api_key = api_key

		def geocode(self, location, destination):
			return {
				"Ăn sáng": (21.01, 105.81),
				"Điểm xa": (21.09, 105.89),
				"Điểm gần": (21.02, 105.82),
				"Ăn trưa": (21.08, 105.88),
			}.get(location)

		def matrix(self, coords, transport):
			assert transport == "car"
			return (
				[
					[0, 1800, 300, 1000],
					[1800, 0, 1800, 300],
					[300, 300, 0, 1800],
					[1000, 300, 1800, 0],
				],
				[
					[0, 9000, 1500, 5000],
					[9000, 0, 9000, 1500],
					[1500, 1500, 0, 9000],
					[5000, 1500, 9000, 0],
				],
			)

	monkeypatch.setattr(travel_graph, "RoutingService", FakeRouting)
	graph = object.__new__(TravelGraph)
	graph.config = Settings(ors_api_key="test-ors")
	itinerary = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Hà Nội",
				activities=[
					ItineraryActivity(1, "Ăn sáng", start_time=time(7, 30), location="Ăn sáng", is_meal=True),
					ItineraryActivity(1, "Điểm xa", start_time=time(9, 0), location="Điểm xa"),
					ItineraryActivity(1, "Điểm gần", start_time=time(10, 30), location="Điểm gần"),
					ItineraryActivity(1, "Ăn trưa", start_time=time(12, 0), location="Ăn trưa", is_meal=True),
				],
			)
		]
	)
	prefs = TravelPreferences(
		destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1), transport="car"
	)

	result = graph._optimize_routes({"preferences": prefs, "itinerary": itinerary})
	day = result["itinerary"].days[0]

	assert len(day.legs) == 3
	assert day.legs[0].minutes == 30
	assert day.legs[0].km == 9.0
	assert day.suggestion is not None
	assert day.suggestion.order == [0, 2, 1, 3]
	assert day.suggestion.saved_minutes == 75
	assert day.duration_matrix is not None
	assert day.distance_matrix is not None


def test_optimize_routes_resets_coords_when_matrix_fails(monkeypatch):
	class FakeRouting:
		def __init__(self, api_key):
			self.api_key = api_key

		def geocode(self, location, destination):
			return (21.01, 105.81)

		def matrix(self, coords, transport):
			return None

	monkeypatch.setattr(travel_graph, "RoutingService", FakeRouting)
	graph = object.__new__(TravelGraph)
	graph.config = Settings(ors_api_key="test-ors")
	itinerary = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Hà Nội",
				activities=[
					ItineraryActivity(1, "Điểm A", start_time=time(8, 0), location="Điểm A"),
					ItineraryActivity(1, "Điểm B", start_time=time(10, 0), location="Điểm B"),
				],
			)
		]
	)
	prefs = TravelPreferences(destination="Hà Nội", num_days=1, start_date=date(2026, 9, 1))

	result = graph._optimize_routes({"preferences": prefs, "itinerary": itinerary})
	day = result["itinerary"].days[0]

	assert day.legs == []
	assert day.suggestion is None
	assert all(a.lat is None and a.lon is None for a in day.activities)
