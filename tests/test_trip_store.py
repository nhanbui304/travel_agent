from datetime import date, datetime, time, timedelta, timezone
import json

import httpx
import pytest

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.services import trip_store
from travel_agent.services.trip_codec import itinerary_to_dict, request_to_dict
from travel_agent.services.trip_store import (
	InMemoryTripStore,
	SupabaseTripStore,
	is_valid_trip_id,
	maybe_purge,
)
from travel_agent.models.trip_request import TripRequest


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
	assert recorded[0].url.params.get("select") == "request,itinerary,link_access"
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


def test_messages_round_trip_in_memory():
	now = [datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)]
	store = InMemoryTripStore(clock=lambda: now[0])
	trip_id = store.create(_sample_request(), _sample_itinerary())

	m1 = store.add_message(trip_id, "user", "xin chào")
	now[0] += timedelta(seconds=5)
	payload = {"type": "add_place", "applied": False, "day": 1}
	m2 = store.add_message(trip_id, "assistant", "Mình gợi ý quán này", payload=payload)

	messages = store.list_messages(trip_id)
	assert [m.id for m in messages] == [m1, m2]
	assert [m.role for m in messages] == ["user", "assistant"]
	assert [m.content for m in messages] == ["xin chào", "Mình gợi ý quán này"]
	assert messages[0].payload is None
	assert messages[1].payload == payload
	assert messages[0].created_at < messages[1].created_at

	updated_payload = {**payload, "applied": True}
	store.update_message_payload(m2, updated_payload)
	reloaded = store.list_messages(trip_id)
	assert reloaded[1].payload == updated_payload

	# Limit returns the newest messages in oldest-first order.
	latest = store.list_messages(trip_id, limit=1)
	assert [m.id for m in latest] == [m2]


def test_list_messages_returns_newest_in_chronological_order():
	now = [datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)]
	store = InMemoryTripStore(clock=lambda: now[0])
	trip_id = store.create(_sample_request(), _sample_itinerary())
	ids = []
	for i in range(5):
		now[0] += timedelta(seconds=10)
		ids.append(store.add_message(trip_id, "user", f"msg-{i}"))

	recent = store.list_messages(trip_id, limit=2)
	assert [m.id for m in recent] == ids[-2:]
	assert [m.content for m in recent] == ["msg-3", "msg-4"]
	assert store.list_messages(trip_id, limit=0) == []

	trip_uuid = "11111111-2222-3333-4444-555555555555"
	recorded: list[httpx.Request] = []

	def handler(request: httpx.Request) -> httpx.Response:
		recorded.append(request)
		return httpx.Response(
			200,
			json=[
				{"id": 5, "role": "assistant", "content": "newest", "payload": None, "created_at": "2026-12-20T10:00:50+00:00"},
				{"id": 4, "role": "user", "content": "older", "payload": None, "created_at": "2026-12-20T10:00:40+00:00"},
			],
		)

	supa = SupabaseTripStore(
		"https://proj.supabase.co",
		"sb_secret_test",
		transport=httpx.MockTransport(handler),
	)
	msgs = supa.list_messages(trip_uuid, limit=2)
	assert [m.id for m in msgs] == ["4", "5"]
	assert [m.content for m in msgs] == ["older", "newest"]
	assert recorded[0].url.params.get("order") == "created_at.desc,id.desc"
	assert recorded[0].url.params.get("limit") == "2"
	assert supa.list_messages(trip_uuid, limit=0) == []
	assert len(recorded) == 1


def test_supabase_message_requests():
	trip_uuid = "11111111-2222-3333-4444-555555555555"
	recorded: list[httpx.Request] = []
	payload = {"type": "add_place", "applied": False}

	def handler(request: httpx.Request) -> httpx.Response:
		recorded.append(request)
		if request.method == "POST" and request.url.path == "/rest/v1/trip_messages":
			return httpx.Response(201, json=[{"id": 42}])
		if request.method == "GET" and request.url.path == "/rest/v1/trip_messages":
			return httpx.Response(
				200,
				json=[
					{
						"id": 42,
						"role": "assistant",
						"content": "Chào bạn",
						"payload": payload,
						"created_at": "2026-12-20T10:00:00+00:00",
					}
				],
			)
		if request.method == "PATCH" and request.url.path == "/rest/v1/trip_messages":
			return httpx.Response(204)
		return httpx.Response(404)

	store = SupabaseTripStore(
		"https://proj.supabase.co",
		"sb_secret_test",
		transport=httpx.MockTransport(handler),
	)

	msg_id = store.add_message(trip_uuid, "assistant", "Chào bạn", payload=payload)
	assert msg_id == "42"
	post_req = recorded[-1]
	assert post_req.method == "POST"
	assert post_req.url.path == "/rest/v1/trip_messages"
	assert post_req.headers.get("Prefer") == "return=representation"
	assert json.loads(post_req.content) == {
		"trip_id": trip_uuid,
		"role": "assistant",
		"content": "Chào bạn",
		"payload": payload,
	}

	recorded.clear()
	msgs = store.list_messages(trip_uuid, limit=25)
	assert len(msgs) == 1
	assert msgs[0].id == "42"
	assert msgs[0].role == "assistant"
	assert msgs[0].content == "Chào bạn"
	assert msgs[0].payload == payload
	assert isinstance(msgs[0].created_at, datetime)
	get_req = recorded[-1]
	assert get_req.method == "GET"
	assert get_req.url.path == "/rest/v1/trip_messages"
	assert get_req.url.params.get("trip_id") == f"eq.{trip_uuid}"
	assert get_req.url.params.get("order") == "created_at.desc,id.desc"
	assert get_req.url.params.get("limit") == "25"

	recorded.clear()
	new_payload = {"type": "add_place", "applied": True}
	store.update_message_payload("42", new_payload)
	patch_req = recorded[-1]
	assert patch_req.method == "PATCH"
	assert patch_req.url.path == "/rest/v1/trip_messages"
	assert patch_req.url.params.get("id") == "eq.42"
	assert json.loads(patch_req.content) == {"payload": new_payload}


def test_messages_invalid_trip_id():
	mem = InMemoryTripStore()
	with pytest.raises(ValueError):
		mem.add_message("bad-id", "user", "hi")
	assert mem.list_messages("bad-id") == []

	seen: list[httpx.Request] = []
	supa = SupabaseTripStore(
		"https://proj.supabase.co",
		"sb_secret_test",
		transport=httpx.MockTransport(lambda req: (seen.append(req), httpx.Response(500))[1]),
	)
	with pytest.raises(ValueError):
		supa.add_message("bad-id", "user", "hi")
	assert supa.list_messages("bad-id") == []
	assert seen == []
