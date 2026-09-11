from datetime import date

from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.services import travel_search_service
from travel_agent.services.web_content_service import extract_urls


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
