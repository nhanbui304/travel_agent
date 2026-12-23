"""Bookings, other costs and the packing list of a trip: who may see them, and what is accepted."""

from datetime import date
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from travel_agent.api import deps
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.models.itinerary import Itinerary, ItineraryDay
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.trip_extras import InMemoryTripExtras, SupabaseTripExtras
from travel_agent.services.trip_store import InMemoryTripStore, SupabaseTripStore

OWNER, EDITOR, VIEWER, STRANGER = "owner@x.com", "editor@x.com", "viewer@x.com", "stranger@x.com"

HOTEL = {
	"kind": "stay", "title": "Hotel Gracery", "start_date": "2027-01-05", "start_time": "15:00",
	"end_date": "2027-01-07", "end_time": "11:00", "code": "HG-2231", "amount": 320.5, "currency": "SGD",
	"address": "1 Bay Road", "link": "https://example.com/b/1", "note": "Hai giường",
	"pending": True, "lat": 1.31, "lon": 103.86,
}


class App:
	def __init__(self):
		self.trips, self.extras = InMemoryTripStore(), InMemoryTripExtras()
		self.http = TestClient(app)

	def trip(self, link="view", currency="SGD"):
		request = TripRequest("Singapore", 3, date(2027, 1, 5), country="SG", currency=currency)
		trip_id = self.trips.create(request, Itinerary(days=[ItineraryDay(day_number=1)]), "web", OWNER)
		self.trips.set_sharing(trip_id, link, {EDITOR: "edit", VIEWER: "view"})
		return trip_id

	def call(self, who, method, path, body=None):
		app.dependency_overrides[deps.optional_user] = lambda: User("id", who) if who else None
		return self.http.request(method, f"/api/trips/{path}", json=body)

	def add(self, trip_id, *items, who=OWNER):
		return self.call(who, "POST", f"{trip_id}/extras", {"items": list(items)})


@pytest.fixture
def api():
	made = App()
	app.dependency_overrides |= {
		deps.get_trip_store: lambda: made.trips,
		deps.get_extras_store: lambda: made.extras,
	}
	yield made
	app.dependency_overrides.clear()


def test_a_booking_is_kept_and_read_back_whole(api):
	trip_id = api.trip()
	added = api.add(trip_id, HOTEL)
	assert added.status_code == 201
	item = added.json()["items"][0]
	assert {**HOTEL, "id": item["id"]} == item
	read = api.call(EDITOR, "GET", f"{trip_id}/extras").json()
	assert read == {"items": [item], "people": 2}


@pytest.mark.parametrize("link,who,status", [
	("view", VIEWER, 403), ("view", STRANGER, 403), ("view", None, 401),
	("none", STRANGER, 403), ("edit", None, 401), ("edit", STRANGER, 200), ("view", EDITOR, 200),
])
def test_only_people_who_may_edit_see_or_change_them(api, link, who, status):
	trip_id = api.trip(link)
	item = api.add(trip_id, HOTEL).json()["items"][0]
	calls = [
		("GET", "extras", None),
		("PUT", f"extras/{item['id']}", {**HOTEL, "code": "NEW"}),
		("PUT", "people", {"people": 3}),
		("DELETE", f"extras/{item['id']}", None),
	]
	for method, path, body in calls:
		answer = api.call(who, method, f"{trip_id}/{path}", body)
		assert answer.status_code == status, path
		if status != 200:
			assert "HG-2231" not in answer.text
	if status != 200:
		assert api.add(trip_id, HOTEL, who=who).status_code == status
		assert api.call(OWNER, "GET", f"{trip_id}/extras").json()["items"] == [item]


def test_the_trip_itself_never_holds_a_booking(api):
	trip_id = api.trip()
	api.add(trip_id, HOTEL)
	for who in (OWNER, VIEWER, None):
		assert "Gracery" not in api.call(who, "GET", trip_id).text
	copy = api.call(VIEWER, "POST", f"{trip_id}/copy").json()["id"]
	assert api.call(VIEWER, "GET", f"{copy}/extras").json()["items"] == []


def test_a_booking_is_only_found_under_its_own_trip(api):
	mine, other = api.trip(), api.trip()
	item = api.add(other, HOTEL).json()["items"][0]
	assert api.call(OWNER, "PUT", f"{mine}/extras/{item['id']}", HOTEL).status_code == 404
	assert api.call(OWNER, "DELETE", f"{mine}/extras/{item['id']}").status_code == 404
	assert api.call(OWNER, "GET", f"{other}/extras").json()["items"] == [item]
	assert api.call(OWNER, "DELETE", f"{other}/extras/nonsense").status_code == 404


def test_changing_replaces_everything_and_a_deleted_one_says_so(api):
	trip_id = api.trip()
	item = api.add(trip_id, HOTEL).json()["items"][0]
	meal = {"kind": "meal", "title": "Lau Pa Sat", "stop_id": "abc"}
	changed = api.call(OWNER, "PUT", f"{trip_id}/extras/{item['id']}", meal).json()
	assert changed == {"id": item["id"], **meal}
	assert api.call(OWNER, "DELETE", f"{trip_id}/extras/{item['id']}").status_code == 200
	gone = api.call(OWNER, "PUT", f"{trip_id}/extras/{item['id']}", meal)
	assert gone.status_code == 404 and "vừa bị xóa" in gone.json()["detail"]


@pytest.mark.parametrize("wrong", [
	{"title": "  "}, {"title": "x" * 201}, {"kind": "yacht"}, {"amount": -1}, {"amount": 1_000_000_001},
	{"currency": "USD"}, {"link": "javascript:alert(1)"}, {"end_date": "2027-01-04"}, {"end_date": "2027-01-07", "start_date": None},
	{"stop_id": "abc"}, {"note": "x" * 2001}, {"owner_email": "a@x.com"},
])
def test_what_is_refused(api, wrong):
	trip_id = api.trip()
	assert api.add(trip_id, {**HOTEL, **wrong}).status_code == 422
	assert api.call(OWNER, "GET", f"{trip_id}/extras").json()["items"] == []


def test_times_on_one_day(api):
	trip_id = api.trip()
	day = {"start_date": "2027-01-05", "start_time": "19:00", "end_time": "18:00"}
	assert api.add(trip_id, {"kind": "meal", "title": "Tối", **day}).status_code == 422
	# Flying east over the date line lands before it took off, by the clocks on the ticket.
	assert api.add(trip_id, {"kind": "flight", "title": "VN98", **day}).status_code == 201


def test_vnd_is_accepted_on_every_trip(api):
	trip_id = api.trip()
	assert api.add(trip_id, {"kind": "expense", "title": "Taxi", "amount": 200000, "currency": "VND"}).status_code == 201
	on_day = api.add(trip_id, {"kind": "expense", "title": "Taxi", "amount": 200000, "start_date": "2027-01-11"})
	assert on_day.json()["items"][0]["start_date"] == "2027-01-11"


def test_packing_list_in_one_go_and_the_limit(api):
	trip_id = api.trip()
	things = [{"kind": "packing", "title": f"Áo {n}", "group": "Quần áo", "done": False} for n in range(60)]
	assert [i["title"] for i in api.add(trip_id, *things).json()["items"]] == [t["title"] for t in things]
	for _ in range(4):
		assert api.add(trip_id, *things).status_code == 201
	full = api.add(trip_id, things[0])
	assert full.status_code == 422 and "300" in full.json()["detail"]
	assert api.add(trip_id).status_code == 422


@pytest.mark.parametrize("people,status", [(1, 200), (50, 200), (0, 422), (51, 422)])
def test_number_of_people(api, people, status):
	trip_id = api.trip()
	assert api.call(OWNER, "PUT", f"{trip_id}/people", {"people": people}).status_code == status
	assert api.call(OWNER, "GET", f"{trip_id}/extras").json()["people"] == (people if status == 200 else 2)


def test_a_missing_table_says_so_without_breaking_the_trip(api):
	class Down:
		def read(self, trip_id):
			raise httpx.ConnectError("no")

	app.dependency_overrides[deps.get_extras_store] = Down
	trip_id = api.trip()
	assert api.call(OWNER, "GET", f"{trip_id}/extras").status_code == 503
	assert api.call(OWNER, "GET", trip_id).status_code == 200


def test_supabase_rows():
	seen = []

	def answer(request: httpx.Request) -> httpx.Response:
		seen.append(request)
		rows = [{"id": "i1", "kind": "meal", "data": {"title": "Phở"}}]
		return httpx.Response(200, json=rows if request.method != "PATCH" else [])

	store = SupabaseTripExtras("https://x.supabase.co", "k", transport=httpx.MockTransport(answer))
	assert store.read("t1") == [{"id": "i1", "kind": "meal", "title": "Phở"}]
	assert store.add("t1", [{"kind": "meal", "title": "Phở"}]) == [{"id": "i1", "kind": "meal", "title": "Phở"}]
	assert json.loads(seen[1].content) == [{"trip_id": "t1", "kind": "meal", "data": {"title": "Phở"}}]
	assert store.replace("t1", "i1", {"kind": "meal", "title": "Bún"}) is False
	assert store.delete("t1", "i1") is True
	for request in seen[2:]:
		assert dict(request.url.params)["trip_id"] == "eq.t1" and dict(request.url.params)["id"] == "eq.i1"


def test_supabase_people_keeps_the_rest_of_the_request():
	sent = []

	def answer(request: httpx.Request) -> httpx.Response:
		if request.method == "PATCH":
			sent.append(json.loads(request.content))
		return httpx.Response(200, json=[{"request": {"destination": "Huế", "adults": 2}}])

	SupabaseTripStore("https://x.supabase.co", "k", transport=httpx.MockTransport(answer)).set_people("t1", 5)
	assert sent == [{"request": {"destination": "Huế", "adults": 5}}]
