from datetime import date, datetime, time, timedelta, timezone
import json

import httpx

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.services import trip_store
from travel_agent.services.trip_codec import itinerary_to_dict, request_to_dict
from travel_agent.services.trip_store import (
	InMemoryTripStore,
	SupabaseTripStore,
	is_valid_trip_id,
	maybe_purge,
)
from travel_agent.ui.forms import TripRequest


def _sample_request(destination: str = "Hà Nội") -> TripRequest:
	return TripRequest(
		destination=destination,
		num_days=1,
		start_date=date(2026, 12, 20),
		meal_times=(time(7, 30), time(12, 0), time(18, 30)),
	)


def _sample_itinerary(title: str = "Văn Miếu") -> Itinerary:
	return Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				day_number=1,
				title="Ngày 1",
				activities=[ItineraryActivity(day_number=1, title=title, start_time=time(9, 0))],
			)
		],
	)


def test_in_memory_create_get_round_trip():
	store = InMemoryTripStore()
	req = _sample_request()
	it = _sample_itinerary()

	trip_id = store.create(req, it, source="generated", owner_email="u@example.com")
	assert is_valid_trip_id(trip_id)

	found = store.get(trip_id)
	assert found is not None
	loaded_req, loaded_it = found
	assert loaded_req == req
	assert loaded_it == it


def test_get_invalid_id_returns_none():
	store = InMemoryTripStore()
	assert is_valid_trip_id("abc") is False
	assert is_valid_trip_id("../x") is False
	assert is_valid_trip_id("") is False
	assert store.get("abc") is None
	assert store.get("../x") is None
	assert store.get("11111111-1111-1111-1111-111111111111") is None


def test_update_itinerary_persists():
	store = InMemoryTripStore()
	trip_id = store.create(_sample_request(), _sample_itinerary("Cũ"))

	updated = _sample_itinerary("Mới")
	store.update_itinerary(trip_id, updated)

	found = store.get(trip_id)
	assert found is not None
	assert found[1] == updated


def test_purge_removes_only_stale():
	now = [datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)]
	store = InMemoryTripStore(clock=lambda: now[0])

	stale_id = store.create(_sample_request("Huế"), _sample_itinerary("Đại Nội"))
	refreshed_id = store.create(_sample_request("Đà Nẵng"), _sample_itinerary("Cầu Rồng"))

	now[0] += timedelta(days=90)
	# Opening refreshed_id bumps its last_opened_at to day 90.
	assert store.get(refreshed_id) is not None

	now[0] += timedelta(days=10)
	# stale_id was last opened 100 days ago; refreshed_id 10 days ago.
	store.purge_stale(90)

	assert store.get(stale_id) is None
	assert store.get(refreshed_id) is not None


def test_supabase_requests_shape():
	trip_uuid = "11111111-2222-3333-4444-555555555555"
	req = _sample_request()
	it = _sample_itinerary()
	recorded: list[httpx.Request] = []
	patch_should_fail = [False]

	def handler(request: httpx.Request) -> httpx.Response:
		recorded.append(request)
		path = request.url.path
		if request.method == "POST" and path == "/rest/v1/trips":
			return httpx.Response(201, json=[{"id": trip_uuid}])
		if request.method == "GET" and path == "/rest/v1/trips":
			return httpx.Response(
				200,
				json=[{"request": request_to_dict(req), "itinerary": itinerary_to_dict(it)}],
			)
		if request.method == "PATCH" and path == "/rest/v1/trips":
			if patch_should_fail[0]:
				return httpx.Response(500, json={"error": "boom"})
			return httpx.Response(204)
		if request.method == "POST" and path == "/rest/v1/rpc/purge_stale_trips":
			return httpx.Response(200, json=2)
		return httpx.Response(404)

	store = SupabaseTripStore(
		"https://proj.supabase.co",
		"sb_secret_test",
		transport=httpx.MockTransport(handler),
	)

	# Invalid ID makes zero HTTP requests.
	assert store.get("not-a-uuid") is None
	assert store.get("../trips") is None
	assert recorded == []

	# Create
	created_id = store.create(req, it, source="generated", owner_email="a@b.com")
	assert created_id == trip_uuid
	create_req = recorded[-1]
	assert create_req.method == "POST"
	assert create_req.url.path == "/rest/v1/trips"
	assert create_req.url.params.get("select") == "id"
	assert create_req.headers.get("Prefer") == "return=representation"
	assert create_req.headers.get("apikey") == "sb_secret_test"
	assert "authorization" not in {k.lower() for k in create_req.headers.keys()}
	create_body = json.loads(create_req.content)
	assert create_body["source"] == "generated"
	assert create_body["owner_email"] == "a@b.com"
	assert create_body["request"] == request_to_dict(req)
	assert create_body["itinerary"] == itinerary_to_dict(it)

	# Get (+ touch PATCH failure swallowed)
	recorded.clear()
	patch_should_fail[0] = True
	found = store.get(trip_uuid)
	assert found == (req, it)
	assert len(recorded) == 2
	assert recorded[0].method == "GET"
	assert recorded[0].url.path == "/rest/v1/trips"
	assert recorded[0].url.params.get("id") == f"eq.{trip_uuid}"
	assert recorded[0].url.params.get("select") == "request,itinerary"
	assert recorded[1].method == "PATCH"
	assert recorded[1].url.path == "/rest/v1/trips"
	assert recorded[1].url.params.get("id") == f"eq.{trip_uuid}"
	assert "last_opened_at" in json.loads(recorded[1].content)

	# Update itinerary
	recorded.clear()
	patch_should_fail[0] = False
	updated = _sample_itinerary("Hồ Hoàn Kiếm")
	store.update_itinerary(trip_uuid, updated)
	assert len(recorded) == 1
	assert recorded[0].method == "PATCH"
	assert recorded[0].url.path == "/rest/v1/trips"
	assert recorded[0].url.params.get("id") == f"eq.{trip_uuid}"
	update_body = json.loads(recorded[0].content)
	assert update_body["itinerary"] == itinerary_to_dict(updated)
	assert "updated_at" in update_body

	# Purge
	recorded.clear()
	store.purge_stale(90)
	assert len(recorded) == 1
	assert recorded[0].method == "POST"
	assert recorded[0].url.path == "/rest/v1/rpc/purge_stale_trips"
	assert json.loads(recorded[0].content) == {"p_days": 90}


def test_supabase_get_404_or_empty_returns_none():
	trip_uuid = "11111111-2222-3333-4444-555555555555"
	mode = ["404"]

	def handler(request: httpx.Request) -> httpx.Response:
		if mode[0] == "404":
			return httpx.Response(404)
		return httpx.Response(200, json=[])

	store = SupabaseTripStore(
		"https://proj.supabase.co",
		"aaa.bbb.ccc",
		transport=httpx.MockTransport(handler),
	)
	assert store.get(trip_uuid) is None
	mode[0] = "empty"
	assert store.get(trip_uuid) is None


def test_maybe_purge_once_per_day(monkeypatch):
	monkeypatch.setattr(trip_store, "_last_purge_date", None)
	calls: list[int] = []

	class FakeStore:
		should_fail = False

		def purge_stale(self, days: int) -> None:
			calls.append(days)
			if self.should_fail:
				raise RuntimeError("secret-token-must-not-leak")

	fake = FakeStore()
	day1 = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)
	day1_later = datetime(2026, 12, 20, 23, 59, tzinfo=timezone.utc)
	day2 = datetime(2026, 12, 21, 0, 1, tzinfo=timezone.utc)

	maybe_purge(fake, 90, now=day1)
	maybe_purge(fake, 90, now=day1_later)
	assert calls == [90]

	fake.should_fail = True
	maybe_purge(fake, 90, now=day2)
	assert calls == [90, 90]
