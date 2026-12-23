"""Hotels and flights from Google, with answers in the shape of SerpAPI's documentation."""

from datetime import date, timedelta
import gzip
import json

from fastapi.testclient import TestClient
import pytest

from travel_agent.api import deps
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.config.settings import Settings
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.trip_request import TripRequest
from travel_agent.services import travel_search_service
from travel_agent.services.trip_store import InMemoryTripStore

OWNER, VIEWER = "owner@x.com", "viewer@x.com"
SOON = date.today() + timedelta(days=30)
LATER = SOON + timedelta(days=2)

HOTEL = {
	"type": "hotel", "name": "TanaDewa", "link": "https://www.tanadewa.example/",
	"gps_coordinates": {"latitude": 1.31, "longitude": 103.86},
	"check_in_time": "3:00 PM", "check_out_time": "12:00 PM",
	"rate_per_night": {"lowest": "1.500.000 đ", "extracted_lowest": 1500000},
	"total_rate": {"lowest": "3.000.000 đ", "extracted_lowest": 3000000},
	"extracted_hotel_class": 5, "overall_rating": 4.7, "reviews": 6589,
	"images": [{"thumbnail": "https://lh3.googleusercontent.com/a=s287-w287-h192-n-k-no-v1"}],
	"amenities": ["Hồ bơi", "Wi-Fi"],
}
AD = {"name": "Quảng cáo", "extracted_price": 104}


def leg(number, start, end, frm, to, airline="ANA"):
	return {
		"departure_airport": {"name": frm, "id": frm, "time": start},
		"arrival_airport": {"name": to, "id": to, "time": end},
		"airline": airline, "airline_logo": "https://www.gstatic.com/flights/airline_logos/70px/NH.png",
		"flight_number": number, "duration": 100,
	}


TWO_LEGS = {
	"flights": [
		leg("NH 962", "2023-10-03 15:10", "2023-10-03 19:35", "PEK", "HND"),
		leg("UA 126", "2023-10-03 21:05", "2023-10-04 06:10", "HND", "LAX", "United"),
	],
	"layovers": [{"duration": 90, "name": "Haneda", "id": "HND"}],
	"total_duration": 795, "price": 2512000, "type": "Round trip", "departure_token": "W1si",
}
DIRECT = {"flights": [leg("VN 655", "2023-10-03 09:20", "2023-10-03 12:25", "SGN", "SIN")], "total_duration": 125, "price": 1800000}


@pytest.fixture
def google(monkeypatch):
	class Google:
		answer: dict = {}
		asked: list[dict] = []

		def __init__(self, params):
			Google.asked.append(params)

		def get_dict(self):
			if isinstance(Google.answer, Exception):
				raise Google.answer
			return Google.answer

	Google.asked = []
	monkeypatch.setattr(travel_search_service, "GoogleSearch", Google)
	return Google


@pytest.fixture
def api(google):
	trips = InMemoryTripStore()
	who = {"email": OWNER}
	app.dependency_overrides |= {
		deps.get_trip_store: lambda: trips,
		deps.optional_user: lambda: User("id", who["email"]) if who["email"] else None,
		deps.get_settings: lambda: Settings(trial_serpapi_api_key="k"),
	}
	trip_id = trips.create(
		TripRequest("Singapore", 3, SOON, country="SG", currency="SGD"), Itinerary(days=[ItineraryDay(day_number=1)]), "web", OWNER
	)
	trips.set_sharing(trip_id, "view", {VIEWER: "view"})
	http = TestClient(app)

	def call(what, body, email=OWNER, **headers):
		who["email"] = email
		return http.post(f"/api/trips/{trip_id}/{what}", json=body, headers=headers)

	yield call
	app.dependency_overrides.clear()


STAY = {"check_in": SOON.isoformat(), "check_out": LATER.isoformat(), "people": 2}
FLIGHT = {"departure": "SGN", "arrival": "SIN", "leave": SOON.isoformat(), "back": LATER.isoformat(), "people": 2}


def test_hotels(api, google):
	google.answer = {"ads": [AD], "properties": [HOTEL, {"name": "Không giá"}, {}]}
	found = api("stays", {**STAY, "area": "gần Orchard"}).json()["stays"]
	assert found == [
		{
			"name": "TanaDewa", "lat": 1.31, "lon": 103.86, "rating": 4.7, "reviews": 6589, "stars": 5,
			"per_night": 1500000, "total": 3000000, "currency": "VND", "check_in_time": "15:00", "check_out_time": "12:00",
			"thumbnail": "https://lh3.googleusercontent.com/a=s287-w287-h192-n-k-no-v1",
			"link": "https://www.tanadewa.example/", "amenities": ["Hồ bơi", "Wi-Fi"],
		},
		{"name": "Không giá", "currency": "VND", "amenities": []},
	]
	asked = google.asked[0]
	assert asked["q"] == "khách sạn gần Orchard Singapore"
	assert (asked["check_in_date"], asked["check_out_date"], asked["adults"]) == (STAY["check_in"], STAY["check_out"], 2)
	assert (asked["currency"], asked["api_key"]) == ("VND", "k")


@pytest.mark.parametrize("text,clock", [
	("3:00 PM", "15:00"), ("12:00 AM", "00:00"), ("12:00 PM", "12:00"), ("14:00", "14:00"), ("2:00 CH", "14:00"),
	("9:30 SA", "09:30"), ("sáng", None), (None, None), ("25:00", None),
])
def test_clocks(text, clock):
	assert travel_search_service.clock(text) == clock


def test_flights_there_and_back(api, google):
	google.answer = {"best_flights": [TWO_LEGS], "other_flights": [DIRECT, {"flights": []}]}
	found = api("flights", FLIGHT).json()["flights"]
	assert found[0] == {
		"numbers": ["NH 962", "UA 126"], "airlines": ["ANA", "United"],
		"logo": "https://www.gstatic.com/flights/airline_logos/70px/NH.png",
		"from_place": "PEK", "to_place": "LAX", "start_date": "2023-10-03", "start_time": "15:10",
		"end_date": "2023-10-04", "end_time": "06:10", "minutes": 795, "via": ["HND"],
		"price": 2512000, "currency": "VND", "token": "W1si",
	}
	assert (found[1]["numbers"], found[1]["via"], len(found)) == (["VN 655"], [], 2)
	asked = google.asked[0]
	assert (asked["type"], asked["return_date"], asked["departure_id"], asked["arrival_id"]) == ("1", FLIGHT["back"], "SGN", "SIN")
	assert "departure_token" not in asked

	# The way back for the flight that was chosen.
	api("flights", {**FLIGHT, "token": "W1si"})
	assert google.asked[1] == {**asked, "departure_token": "W1si"}


def test_one_way(api, google):
	google.answer = {"best_flights": [DIRECT]}
	assert api("flights", {**FLIGHT, "back": None}).status_code == 200
	assert google.asked[0]["type"] == "2" and "return_date" not in google.asked[0]


@pytest.mark.parametrize("what,body", [
	("stays", {**STAY, "check_out": STAY["check_in"]}),
	("stays", {**STAY, "check_in": "2020-01-01"}),
	("stays", {**STAY, "check_out": (SOON + timedelta(days=31)).isoformat()}),
	("stays", {**STAY, "people": 0}),
	("flights", {**FLIGHT, "departure": "Sài Gòn"}),
	("flights", {**FLIGHT, "arrival": "SGN"}),
	("flights", {**FLIGHT, "back": (SOON - timedelta(days=1)).isoformat()}),
	("flights", {**FLIGHT, "people": 10}),
])
def test_what_is_not_searched(api, google, what, body):
	assert api(what, body).status_code == 422
	assert google.asked == []


@pytest.mark.parametrize("email,status", [(VIEWER, 403), (None, 401)])
def test_only_for_people_who_may_edit(api, google, email, status):
	assert api("stays", STAY, email).status_code == status
	assert api("flights", FLIGHT, email).status_code == status
	assert google.asked == []


def test_nothing_found_is_not_a_failure(api, google):
	google.answer = {"error": "Google Hotels hasn't returned any results for this query."}
	assert api("stays", STAY).json() == {"stays": []}


@pytest.mark.parametrize("answer", [{"error": "Invalid API key. key=secret"}, RuntimeError("secret"), "text"])
def test_failures_say_nothing_about_the_key(api, google, answer, caplog):
	google.answer = answer
	failed = api("flights", FLIGHT)
	assert failed.status_code == 503
	assert "secret" not in failed.text + caplog.text


def test_own_key_and_no_key(api, google):
	google.answer = {"properties": []}
	api("stays", STAY, **{"X-SerpApi-Key": "my-own-key-123"})
	assert google.asked[0]["api_key"] == "my-own-key-123"
	app.dependency_overrides[deps.get_settings] = Settings
	assert api("stays", STAY).status_code == 503
	assert len(google.asked) == 1


def test_stays_from_open_data_cost_nothing(google, open_data):
	rows = [["Xa Hotel", "hotel", 12.0, 108.5, "", ""], ["Gần Homestay", "homestay", 11.94, 108.44, "2 Yersin", "+84912345678"]]
	(open_data / "da-lat.osm.json.gz").write_bytes(gzip.compress(b"[]"))
	(open_data / "da-lat.stays.json.gz").write_bytes(gzip.compress(json.dumps(rows).encode()))
	trips, who = InMemoryTripStore(), {"email": OWNER}
	app.dependency_overrides |= {
		deps.get_trip_store: lambda: trips,
		deps.optional_user: lambda: User("id", who["email"]) if who["email"] else None,
		deps.get_settings: Settings,
	}
	stops = [ItineraryActivity(1, title="Chợ", lat=11.943, lon=108.437), ItineraryActivity(1, title="Nghỉ")]
	trip = trips.create(TripRequest("Đà Lạt", 1, SOON), Itinerary(days=[ItineraryDay(day_number=1, activities=stops)]), "web", OWNER)
	trips.set_sharing(trip, "view", {VIEWER: "view"})
	try:
		http = TestClient(app)
		found = http.get(f"/api/trips/{trip}/open-stays")
		assert [stay["name"] for stay in found.json()["stays"]] == ["Gần Homestay", "Xa Hotel"]
		assert google.asked == []
		for who["email"], status in ((VIEWER, 403), (None, 401)):
			assert http.get(f"/api/trips/{trip}/open-stays").status_code == status
	finally:
		app.dependency_overrides.clear()
