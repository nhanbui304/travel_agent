from datetime import date, time
from pathlib import Path

import streamlit as st

from travel_agent.models.chat_schemas import PlanFill
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.ui.chat_panel import apply_payload
from travel_agent.ui.forms import apply_pending_prefill, prefill_form

_APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_apply_payload_once():
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				day_number=1,
				title="Ngày 1",
				activities=[
					ItineraryActivity(1, "Hồ Gươm", start_time=time(9, 0)),
				],
			)
		],
	)
	payload = {
		"type": "add_place",
		"place": {
			"place_id": "p1",
			"name": "Phở Bát Đàn",
			"category": "food",
			"city": "Hà Nội",
			"lat": 21.0332,
			"lon": 105.8456,
			"address": "49 Bát Đàn",
			"rating": 4.5,
			"reviews": 1200,
			"price": None,
			"hours": None,
			"thumbnail": None,
			"mentions": 0,
			"meals": ["breakfast"],
		},
		"day": 1,
		"action": "insert",
		"time": "07:30",
		"replace_index": None,
		"applied": False,
	}

	assert apply_payload(it, payload) is True
	assert payload["applied"] is True
	assert len(it.days[0].activities) == 2
	assert it.days[0].activities[0].place_id == "p1"

	assert apply_payload(it, payload) is False
	assert len(it.days[0].activities) == 2


def test_prefill_only_non_empty(monkeypatch):
	fake_state: dict = {
		"form_destination": "Huế",
		"form_days": 4,
		"form_start": date(2026, 12, 25),
		"form_pace": "relaxed",
		"form_transport": "walk",
	}
	monkeypatch.setattr(st, "session_state", fake_state)

	prefill_form(PlanFill(destination="Đà Lạt", num_days=2, start_date="", pace="", transport=""))
	apply_pending_prefill()

	assert fake_state["form_destination"] == "Đà Lạt"
	assert fake_state["form_days"] == 2
	assert fake_state["form_start"] == date(2026, 12, 25)
	assert fake_state["form_pace"] == "relaxed"
	assert fake_state["form_transport"] == "walk"


def test_new_trip_from_chat_uses_pending_selected_day_and_replaces_messages(monkeypatch):
	from streamlit.testing.v1 import AppTest
	from travel_agent.config.settings import Settings
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.chat_service import ChatResult
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.ui import streamlit_app

	store = InMemoryTripStore()
	old_req = TripRequest(destination="Hà Nội", num_days=2, start_date=date(2026, 12, 20))
	old_it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(day_number=1, title="D1", activities=[ItineraryActivity(1, "Hồ Gươm", start_time=time(9, 0))]),
			ItineraryDay(day_number=2, title="D2", activities=[ItineraryActivity(2, "Lăng Bác", start_time=time(9, 0))]),
		],
	)
	old_trip_id = store.create(old_req, old_it)
	old_msg_id = store.add_message(old_trip_id, "user", "tin nhắn cũ")

	new_req = TripRequest(destination="Đà Lạt", num_days=1, start_date=date(2026, 12, 21))
	new_it = Itinerary(
		start_date=date(2026, 12, 21),
		days=[
			ItineraryDay(day_number=1, title="Đà Lạt", activities=[ItineraryActivity(1, "Hồ Xuân Hương", start_time=time(8, 0), lat=11.94, lon=108.44)]),
		],
	)

	class FakeChatService:
		def __init__(self, *args, **kwargs):
			pass

		def handle(self, text, image, ctx):
			return ChatResult(reply="Đã tạo trip từ lịch tour: 1 ngày, 1 điểm.", new_trip=(new_req, new_it))

	monkeypatch.setattr(streamlit_app, "_trip_store", lambda: store)
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(llm_api_key="k"), None, False))
	monkeypatch.setattr(streamlit_app, "ChatService", FakeChatService)

	at = AppTest.from_file(_APP_PATH, default_timeout=30)
	at.session_state["trip"] = old_req
	at.session_state["itinerary"] = old_it
	at.session_state["trip_id"] = old_trip_id
	at.session_state["loaded_trip_id"] = old_trip_id
	at.session_state["selected_day"] = 2
	at.session_state["messages"] = [{"id": old_msg_id, "role": "user", "content": "tin nhắn cũ", "payload": None}]
	at.run()
	assert not at.exception

	at.chat_input[0].set_value("Ngày 1: 08:00 Hồ Xuân Hương").run()
	assert not at.exception
	new_trip_id = at.session_state["trip_id"]
	assert new_trip_id != old_trip_id
	assert at.session_state["selected_day"] == 1
	assert [m["content"] for m in at.session_state["messages"]] == [
		"Ngày 1: 08:00 Hồ Xuân Hương",
		"Đã tạo trip từ lịch tour: 1 ngày, 1 điểm.",
	]
	assert [m.content for m in store.list_messages(old_trip_id)] == ["tin nhắn cũ"]
	assert [m.content for m in store.list_messages(new_trip_id)] == [
		"Ngày 1: 08:00 Hồ Xuân Hương",
		"Đã tạo trip từ lịch tour: 1 ngày, 1 điểm.",
	]


def test_new_trip_button_resets_trip_and_keeps_prefill(monkeypatch):
	from streamlit.testing.v1 import AppTest
	from travel_agent.config.settings import Settings
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.ui import streamlit_app

	req = TripRequest(destination="Hà Nội", num_days=1, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[ItineraryDay(day_number=1, title="D1", activities=[ItineraryActivity(1, "Hồ Gươm")])],
	)
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(), None, False))

	at = AppTest.from_file(_APP_PATH, default_timeout=30)
	at.session_state["trip"] = req
	at.session_state["itinerary"] = it
	at.session_state["trip_id"] = "11111111-2222-3333-4444-555555555555"
	at.session_state["loaded_trip_id"] = "11111111-2222-3333-4444-555555555555"
	at.session_state["messages"] = [{"id": "1", "role": "user", "content": "cũ", "payload": None}]
	at.session_state["pending_form_fill"] = {"form_destination": "Huế", "form_days": 2}
	at.run()
	assert not at.exception

	new_btn = next(b for b in at.button if b.key == "new_trip_btn")
	new_btn.click().run()
	assert not at.exception
	assert at.session_state["itinerary"] is None
	assert at.session_state["trip_id"] is None
	assert at.session_state["messages"] == []
	assert at.session_state["form_destination"] == "Huế"
	assert at.session_state["form_days"] == 2


def _replace_setup():
	from datetime import time

	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.models.place import Place

	it = Itinerary(days=[ItineraryDay(1, activities=[
		ItineraryActivity(1, "Ăn sáng", start_time=time(7, 30)),
		ItineraryActivity(1, "Ăn trưa quán cũ", start_time=time(12, 0)),
	])])
	place = Place(place_id="p", name="Quán mới", category="food", city="X", lat=1.0, lon=2.0)
	payload = {"type": "add_place", "place": {**place.__dict__}, "day": 1, "action": "replace",
		"time": "12:00", "replace_index": 1, "replace_title": "Ăn trưa quán cũ", "applied": False}
	return it, payload


def test_apply_payload_replaces_when_target_unchanged():
	from travel_agent.ui.chat_panel import apply_payload

	it, payload = _replace_setup()
	assert apply_payload(it, payload) is True
	assert [a.title for a in it.days[0].activities] == ["Ăn sáng", "Ăn tại Quán mới"]


def test_apply_payload_inserts_when_day_changed():
	from travel_agent.ui.chat_panel import apply_payload

	it, payload = _replace_setup()
	it.days[0].activities.reverse()  # day reordered after the advice
	assert apply_payload(it, payload) is True
	titles = [a.title for a in it.days[0].activities]
	assert len(titles) == 3 and "Ăn trưa quán cũ" in titles and "Ăn sáng" in titles


def test_apply_payload_copies_estimated_prices():
	it, payload = _replace_setup()
	payload["price_min"] = 40_000
	payload["price_max"] = 60_000
	assert apply_payload(it, payload) is True
	replaced = it.days[0].activities[1]
	assert (replaced.price_min, replaced.price_max) == (40_000, 60_000)
