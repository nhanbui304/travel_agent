import copy
import json
import os
import subprocess
import sys
from datetime import date

from fastapi.testclient import TestClient
import httpx
import pytest

from travel_agent.api import deps, places as places_api
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.models.place import Place
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.place_details import PlaceDetails, PlaceDetailsError
from travel_agent.services.place_details_store import InMemoryPlaceDetailsStore, SupabasePlaceDetailsStore
from travel_agent.services.places_store import InMemoryPlacesStore, SupabasePlacesStore
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_codec import request_to_dict

LIGHTHOUSE = Place(
	place_id="p1", name="Hải đăng Vũng Tàu", category="sight", city="Vũng Tàu", lat=10.33, lon=107.07,
	address="Núi Nhỏ", rating=4.5, reviews=900, hours={"thứ hai": "07:00–17:00"},
)


PHOTO = "https://lh3.googleusercontent.com/x=w4284-h5712"


class NoRouting:
	def matrix(self, coords, transport):
		return None


class Broken:
	def __getattr__(self, name):
		def fail(*args, **kwargs):
			raise RuntimeError("secret-host")

		return fail


@pytest.fixture
def details():
	return InMemoryPlaceDetailsStore()


@pytest.fixture
def client(details):
	store = InMemoryPlacesStore()
	store.upsert([LIGHTHOUSE])
	travel = TravelTimes(NoRouting())
	app.dependency_overrides |= {
		deps.get_places_store: lambda: store,
		deps.get_details_store: lambda: details,
		deps.get_travel_times: lambda: travel,
		deps.live_details_allowed: lambda: False,
		deps.optional_user: lambda: User("id", "me@x.com"),
	}
	yield TestClient(app)
	app.dependency_overrides.clear()


def body(op, stops=2):
	return {
		"request": request_to_dict(TripRequest("Vũng Tàu", 1, date(2026, 12, 21))),
		"itinerary": {
			"start_date": "2026-12-21",
			"days": [
				{
					"day_number": 1,
					"activities": [
						{"id": f"s{i}", "title": f"S{i}", "start_time": f"{8 + i % 12:02d}:00"} for i in range(stops)
					],
				}
			],
		},
		"op": op,
	}


def edit(client, op, **kwargs):
	return client.post("/api/plan/edit", json=body(op, **kwargs))


def test_move_returns_trip_and_advice(client):
	data = edit(client, {"type": "move", "id": "s1", "day": 1, "index": 0}).json()
	assert [a["id"] for a in data["itinerary"]["days"][0]["activities"]] == ["s1", "s0"]
	assert data["advice"]["verdict"] in ("good", "ok", "bad")
	assert "matrix" not in json.dumps(data)


def test_add_uses_the_saved_place_not_what_the_browser_says(client):
	data = edit(client, {"type": "add", "day": 1, "index": 2, "place_id": "p1"}).json()
	added = data["itinerary"]["days"][0]["activities"][2]
	assert (added["title"], added["lat"]) == ("Hải đăng Vũng Tàu", 10.33)
	assert edit(client, {"type": "add", "day": 1, "index": 0, "place_id": "nope"}).status_code == 404
	assert edit(client, {"type": "add", "day": 1, "place_id": "p1"}).status_code == 200


def test_price_can_be_cleared_or_left_alone(client):
	payload = body({"type": "update", "id": "s0", "note": "x"})
	payload["itinerary"]["days"][0]["activities"][0] |= {"price_min": 1000, "price_max": 2000}
	kept = client.post("/api/plan/edit", json=payload).json()["itinerary"]["days"][0]["activities"][0]
	assert (kept["price_min"], kept["note"]) == (1000, "x")
	payload["op"] = {"type": "update", "id": "s0", "price_min": None, "price_max": None}
	cleared = client.post("/api/plan/edit", json=payload).json()["itinerary"]["days"][0]["activities"][0]
	assert "price_min" not in cleared


@pytest.mark.parametrize("op", [
	{"type": "explode"},
	{"type": "move", "id": "zzz", "day": 1, "index": 0},
	{"type": "move", "id": "s0", "day": 1, "index": -1},
	{"type": "update", "id": "s0", "start_time": "25:00"},
	{"type": "update", "id": "s0", "stay_minutes": 0},
	{"type": "add", "day": 1, "index": 0, "title": "  "},
	{"type": "add", "day": 1, "index": 0, "title": "x" * 201},
])
def test_bad_edits_are_422(client, op):
	assert edit(client, op).status_code == 422


def test_bad_trip_and_oversized_day_are_422(client):
	payload = body({"type": "remove", "id": "s0"})
	payload["itinerary"]["days"] = [{"day_number": "x"}]
	assert client.post("/api/plan/edit", json=payload).status_code == 422
	assert edit(client, {"type": "remove", "id": "s0"}, stops=26).status_code == 422
	assert edit(client, {"type": "add", "day": 1, "index": 0, "title": "A"}, stops=25).status_code == 422


@pytest.mark.parametrize("change", [
	{"day": {"day_number": 10**12}},
	{"stop": {"lat": "abc", "lon": 1}},
	{"stop": {"start_time": "hôm nay"}},
	{"stop": {"title": None}},
	{"stop": {"place_id": 5}},
])
def test_damaged_trips_never_crash(client, change):
	payload = body({"type": "move", "id": "s1", "day": 1, "index": 0})
	day = payload["itinerary"]["days"][0]
	day["activities"][0] |= change.get("stop", {})
	day |= change.get("day", {})
	payload["op"]["day"] = day["day_number"]
	assert client.post("/api/plan/edit", json=payload).status_code in (200, 422)


def test_edit_still_works_when_the_catalog_is_down(client):
	app.dependency_overrides[deps.get_places_store] = Broken
	assert edit(client, {"type": "remove", "id": "s0"}).status_code == 200


def test_starting_the_api_does_not_load_the_ai_libraries():
	# They take seconds to load, which every cold start on Vercel would wait for.
	code = "import sys, travel_agent.api.app; print([m for m in ('agno', 'openai', 'langgraph') if m in sys.modules])"
	result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": "src"})
	assert result.stdout.strip() == "[]", result.stderr


# --- places


def test_search_ignores_accents(client):
	found = client.get("/api/places", params={"city": "Vũng Tàu", "q": "hai dang"}).json()["places"]
	assert [place["place_id"] for place in found] == ["p1"]
	assert client.get("/api/places", params={"city": "Huế", "q": "hai dang"}).json()["places"] == []


def test_place_shows_free_facts_without_live_lookup(client):
	data = client.get("/api/places/p1").json()
	assert data["place"]["address"] == "Núi Nhỏ"
	assert "07:00–17:00" in data["place"]["hours"]
	assert (data["details"], data["can_load"]) == (None, False)
	assert client.get("/api/places/zzz").status_code == 404


def test_live_details_are_off_by_default(monkeypatch):
	monkeypatch.delenv("LIVE_PLACE_DETAILS", raising=False)
	assert deps.live_details_allowed() is False
	monkeypatch.setenv("LIVE_PLACE_DETAILS", "true")
	assert deps.live_details_allowed() is True


def test_only_signed_in_people_may_spend_credits(client, monkeypatch):
	monkeypatch.setattr(places_api, "fetch_place_details", lambda *a, **k: pytest.fail("spent credits"))
	app.dependency_overrides[deps.live_details_allowed] = lambda: True
	app.dependency_overrides[deps.optional_user] = lambda: None
	assert client.post("/api/places/p1/details").status_code == 401


def test_details_are_refused_when_live_is_off(client, monkeypatch):
	monkeypatch.setattr(places_api, "fetch_place_details", lambda *a, **k: pytest.fail("spent credits"))
	assert client.post("/api/places/p1/details").status_code == 403


def test_details_are_fetched_once_then_reused(client, monkeypatch):
	calls = []

	def fetch(place_id, **kwargs):
		calls.append(place_id)
		return PlaceDetails(place_id=place_id, name="Hải đăng", description="Đẹp", data_id="internal", photos=(PHOTO,))

	monkeypatch.setattr(places_api, "fetch_place_details", fetch)
	app.dependency_overrides[deps.live_details_allowed] = lambda: True
	assert client.get("/api/places/p1").json()["can_load"] is True
	for _ in range(3):
		response = client.post("/api/places/p1/details")
		assert response.json()["details"]["description"] == "Đẹp"
		assert "internal" not in response.text
	assert calls == ["p1"]
	assert client.get("/api/places/p1").json()["details"]["description"] == "Đẹp"
	assert client.post("/api/places/zzz/details").status_code == 404


def test_photos_are_asked_for_at_thumbnail_size(client, details):
	details.put("p1", {"photos": [PHOTO], "hours": []})
	assert client.get("/api/places/p1").json()["details"]["photos"] == ["https://lh3.googleusercontent.com/x=w480-h320-k-no"]


def test_empty_lookup_is_not_kept_for_good(client, details, monkeypatch):
	monkeypatch.setattr(places_api, "fetch_place_details", lambda pid, **k: PlaceDetails(place_id=pid, name="Hải đăng"))
	app.dependency_overrides[deps.live_details_allowed] = lambda: True
	assert client.post("/api/places/p1/details").status_code == 200
	assert details.get("p1") is None


def test_no_credits_are_spent_when_the_result_cannot_be_kept(client, monkeypatch):
	monkeypatch.setattr(places_api, "fetch_place_details", lambda *a, **k: pytest.fail("spent credits"))
	app.dependency_overrides[deps.live_details_allowed] = lambda: True
	app.dependency_overrides[deps.get_details_store] = Broken
	assert client.post("/api/places/p1/details").status_code == 503
	assert client.get("/api/places/p1").json()["can_load"] is False


def test_failed_lookup_is_503(client, monkeypatch):
	def fail(*args, **kwargs):
		raise PlaceDetailsError("x")

	monkeypatch.setattr(places_api, "fetch_place_details", fail)
	app.dependency_overrides[deps.live_details_allowed] = lambda: True
	assert client.post("/api/places/p1/details").status_code == 503


# --- Supabase requests


def test_supabase_place_queries():
	seen = []

	def handler(request):
		seen.append(dict(request.url.params))
		return httpx.Response(200, json=[{"place_id": "p1", "name": "A", "category": "sight", "city_norm": "vung tau", "lat": 1, "lon": 2}])

	store = SupabasePlacesStore("https://x.test", "k", transport=httpx.MockTransport(handler))
	assert store.get_many(["p1", 'bad")', "p1"])["p1"].name == "A"
	assert seen[0]["place_id"] == 'in.("p1")'
	store.search("Vũng Tàu", "Hải%*,đăng")
	assert seen[1]["name_norm"] == "ilike.*hai dang*"
	assert store.get_many([]) == {} and store.search("x", "***") == []
	assert len(seen) == 2


def test_supabase_details_store_round_trip():
	rows = {}

	def handler(request):
		if request.method == "POST":
			row = json.loads(request.content)
			rows[row["place_id"]] = row["data"]
			return httpx.Response(201)
		wanted = request.url.params["place_id"].removeprefix("eq.")
		return httpx.Response(200, json=[{"data": rows[wanted]}] if wanted in rows else [])

	store = SupabasePlaceDetailsStore("https://x.test", "k", transport=httpx.MockTransport(handler))
	assert store.get("p1") is None
	store.put("p1", {"name": "A"})
	assert store.get("p1") == {"name": "A"}


def test_own_serpapi_key_allows_loading_photos(client):
	headers = {"X-SerpApi-Key": "serp-key-123"}
	assert client.get("/api/places/p1").json()["can_load"] is False
	assert client.get("/api/places/p1", headers=headers).json()["can_load"] is True
	assert client.post("/api/places/p1/details").status_code == 403


def far_apart():
	"""Four stops on a line, visited back and forth."""
	sent = body(None, stops=4)
	del sent["op"]
	for stop, x in zip(sent["itinerary"]["days"][0]["activities"], (0, 20, 5, 25)):
		stop |= {"lat": 10.0, "lon": 107 + x / 100}
	return sent


def test_arranging_a_day_is_shown_first_and_then_applied_as_an_edit(client):
	sent = far_apart()
	found = client.post("/api/plan/arrange", json={**sent, "day": 1}).json()["arrangement"]
	assert found["order"] == ["s0", "s2", "s1", "s3"] and found["saved_minutes"] >= 5 and found["estimated"]
	starts = [stop["start_time"] for stop in found["stops"]]
	assert starts[0] == "08:00" and starts == sorted(starts)
	op = {"type": "arrange", "day": 1, "order": found["order"]}
	done = client.post("/api/plan/edit", json={**sent, "op": op}).json()
	assert [stop["id"] for stop in done["itinerary"]["days"][0]["activities"]] == found["order"]
	assert done["advice"]["verdict"] == "good"
	assert client.post("/api/plan/arrange", json={**sent, "itinerary": done["itinerary"], "day": 1}).json() == {
		"arrangement": None
	}


@pytest.mark.parametrize("order", [[], ["s0", "s1", "s2"], ["s0", "s0", "s1", "s2"], ["s0", "s1", "s2", "zz"]])
def test_an_order_for_other_stops_is_refused(client, order):
	sent = {**far_apart(), "op": {"type": "arrange", "day": 1, "order": order}}
	assert client.post("/api/plan/edit", json=sent).status_code == 422


def test_arranging_a_missing_day_is_refused(client):
	assert client.post("/api/plan/arrange", json={**far_apart(), "day": 9}).status_code == 422


def two_areas():
	"""Two days that both go to and fro between two places."""
	sent = far_apart()
	first = sent["itinerary"]["days"][0]
	for n, stop in enumerate(first["activities"]):
		stop["lon"] = 107 + (n % 2) / 5
	second = copy.deepcopy(first) | {"day_number": 2}
	for stop in second["activities"]:
		stop |= {"id": f"t{stop['id']}", "day_number": 2, "place_id": None}
	sent["itinerary"]["days"].append(second)
	return sent


def test_arranging_the_whole_trip_is_shown_first_and_then_applied_as_an_edit(client):
	sent = two_areas()
	found = client.post("/api/plan/arrange-trip", json=sent).json()["arrangement"]
	assert found["saved_minutes"] >= 10 and found["saved_km"] > 10 and found["estimated"]
	assert [[stop["id"] for stop in day["stops"]] for day in found["days"]] == found["order"]
	op = {"type": "arrange_trip", "days": found["order"]}
	done = client.post("/api/plan/edit", json={**sent, "op": op}).json()
	assert [[stop["id"] for stop in day["activities"]] for day in done["itinerary"]["days"]] == found["order"]
	assert client.post("/api/plan/arrange-trip", json={**sent, "itinerary": done["itinerary"]}).json() == {"arrangement": None}


def test_booked_stops_are_kept_when_the_whole_trip_is_arranged(client):
	sent = two_areas()
	every = [stop["id"] for day in sent["itinerary"]["days"] for stop in day["activities"]]
	assert client.post("/api/plan/arrange-trip", json={**sent, "keep": every}).json() == {"arrangement": None}
	assert client.post("/api/plan/edit", json={**sent, "op": {"type": "arrange_trip", "days": [every]}}).status_code == 422


def test_calendar_file(client):
	answer = client.post("/api/plan/ics", json=far_apart())
	assert answer.headers["content-type"].startswith("text/calendar")
	assert answer.text.count("BEGIN:VEVENT") == 4 and "DTSTART:20261221T080000" in answer.text
	assert client.post("/api/plan/ics", json={"request": {}, "itinerary": {"days": 3}}).status_code == 422


def test_events_for_google_calendar(client):
	answer = client.post("/api/plan/calendar", json=far_apart()).json()
	assert answer["name"].endswith("21/12/2026") and answer["start"] == "2026-12-21"
	assert len(answer["events"]) == 4
	assert answer["events"][0]["start"] == {"dateTime": "2026-12-21T08:00:00", "timeZone": "Asia/Ho_Chi_Minh"}
	assert client.post("/api/plan/calendar", json={"request": {}, "itinerary": {"days": 3}}).status_code == 422


def test_running_late_is_shown_first_and_applied_as_an_edit(client):
	sent = body({}, stops=3)
	sent.pop("op")
	stops = sent["itinerary"]["days"][0]["activities"]
	for stop, end in zip(stops, ("09:00", "10:00", "11:00")):
		stop["end_time"] = end
	found = client.post("/api/plan/late", json={**sent, "day": 1, "next": "s0", "start": "09:00"}).json()
	assert [stop["start_time"] for stop in found["stops"]][0] == "09:00" and found["stops"][0]["old_start"] == "08:00"
	assert found["stops"][0]["stay_minutes"] == 40 and found["stops"][0]["old_stay"] == 60
	assert found["dropped"] == found["problems"] == []
	op = {
		"type": "late",
		"day": 1,
		"stops": [{key: stop[key] for key in ("id", "start_time", "stay_minutes")} for stop in found["stops"]],
		"dropped": [],
	}
	done = client.post("/api/plan/edit", json={**sent, "op": op}).json()["itinerary"]["days"][0]["activities"]
	assert [stop["start_time"] for stop in done] == [stop["start_time"] for stop in found["stops"]]
	assert done[0]["end_time"] == "09:40"

	early = client.post("/api/plan/late", json={**sent, "day": 1, "next": "s0", "start": "07:00"})
	assert early.status_code == 422 and "chưa trễ" in early.json()["detail"]
	assert client.post("/api/plan/late", json={**sent, "day": 5, "next": "s0", "start": "09:00"}).status_code == 422
	assert client.post("/api/plan/edit", json={**sent, "op": {**op, "stops": op["stops"][:1]}}).status_code == 422


def test_a_stop_can_be_marked_as_not_to_be_missed(client):
	sent = body({"type": "update", "id": "s0", "must": True})
	done = client.post("/api/plan/edit", json=sent).json()["itinerary"]["days"][0]["activities"]
	assert done[0]["must"] is True and "must" not in done[1]
	again = client.post("/api/plan/edit", json={**sent, "itinerary": {"days": [{"day_number": 1, "activities": done}]}, "op": {"type": "update", "id": "s0", "must": False}})
	assert "must" not in again.json()["itinerary"]["days"][0]["activities"][0]


def _open_file(folder, slug, rows):
	import gzip

	(folder / f"{slug}.osm.json.gz").write_bytes(gzip.compress(json.dumps(rows).encode()))


def test_search_adds_open_places_after_the_saved_ones(client, open_data):
	_open_file(open_data, "vung-tau", [["Hải đăng Vũng Tàu", "sight", 10.33, 107.07, ""], ["Hải Đăng Quán", "food", 10.34, 107.08, "1 Trần Phú"]])
	saved, other = client.get("/api/places", params={"city": "Vũng Tàu", "q": "hai dang"}).json()["places"]
	assert saved["place_id"] == "p1" and "lat" not in saved
	assert (other["place_id"], other["name"], other["lat"], other["rating"]) == ("", "Hải Đăng Quán", 10.34, None)


def test_a_place_without_an_id_can_be_added_and_swapped_in(client):
	place = {"title": "Hải Đăng Quán", "category": "food", "lat": 10.34, "lon": 107.08}
	added = edit(client, {"type": "add", "day": 1, "index": 2, **place}).json()["itinerary"]["days"][0]["activities"][2]
	assert (added["title"], added["lat"], added["category"]) == ("Hải Đăng Quán", 10.34, "food")
	first = edit(client, {"type": "replace", "id": "s0", **place}).json()["itinerary"]["days"][0]["activities"][0]
	assert (first["title"], first["lat"], first["id"], first["start_time"]) == ("Hải Đăng Quán", 10.34, "s0", "08:00")
	assert not first.get("place_id")
	assert edit(client, {"type": "replace", "id": "s0", "title": "Không vị trí"}).status_code == 422
	assert edit(client, {"type": "replace", "id": "s0"}).status_code == 422
