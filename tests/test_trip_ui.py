from travel_agent.ui.streamlit_app import trip_link


def test_trip_link_appends_query_param():
	trip_id = "11111111-2222-3333-4444-555555555555"
	assert trip_link("http://localhost:8501/", trip_id) == f"http://localhost:8501/?trip={trip_id}"


def test_trip_link_strips_existing_query_and_fragment():
	trip_id = "11111111-2222-3333-4444-555555555555"
	assert (
		trip_link("https://x.streamlit.app/?trip=old#a", trip_id)
		== f"https://x.streamlit.app/?trip={trip_id}"
	)


def test_trip_link_preserves_missing_trailing_slash():
	trip_id = "11111111-2222-3333-4444-555555555555"
	assert trip_link("http://localhost:8501", trip_id) == f"http://localhost:8501?trip={trip_id}"


def test_trip_link_without_base_url():
	assert trip_link(None, "abc") == "?trip=abc"


def test_chat_state_css_controls_visibility_and_unread_badge():
	from travel_agent.ui.streamlit_app import _chat_state_css

	open_css = _chat_state_css(chat_open=True, chat_unread=False)
	assert "visibility:hidden" not in open_css
	assert "button::after" not in open_css
	assert "margin-right:412px" in open_css

	open_unread_css = _chat_state_css(chat_open=True, chat_unread=True)
	assert "button::after" not in open_unread_css

	closed_clean = _chat_state_css(chat_open=False, chat_unread=False)
	assert "visibility:hidden" in closed_clean
	assert "button::after" not in closed_clean

	closed_unread = _chat_state_css(chat_open=False, chat_unread=True)
	assert "visibility:hidden" in closed_unread
	assert "button::after" in closed_unread
	assert "#e3912b" in closed_unread


def test_floating_chat_defaults_toggle_and_persists_across_day_switch(monkeypatch):
	from datetime import date, time
	from pathlib import Path
	from streamlit.testing.v1 import AppTest
	from travel_agent.config.settings import Settings
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.ui import streamlit_app

	app_path = str(Path(__file__).resolve().parent.parent / "app.py")
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(), None, False))

	# Start screen defaults to open; clicking toggle flips open/closed.
	at_start = AppTest.from_file(app_path, default_timeout=30)
	at_start.run()
	assert not at_start.exception
	assert at_start.session_state["chat_open"] is True
	toggle = next(b for b in at_start.button if b.key == "chat_toggle_btn")
	assert toggle.label == "✕"

	toggle.click().run()
	assert not at_start.exception
	assert at_start.session_state["chat_open"] is False
	toggle = next(b for b in at_start.button if b.key == "chat_toggle_btn")
	assert toggle.label == "💬"

	# Loading ?trip=<id> defaults to closed and preserves chat_open on day switch.
	store = InMemoryTripStore()
	req = TripRequest(destination="Vũng Tàu", num_days=2, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(1, title="D1", activities=[ItineraryActivity(1, "Bãi Sau", start_time=time(8, 0), lat=10.34, lon=107.09)]),
			ItineraryDay(2, title="D2", activities=[ItineraryActivity(2, "Ngọn Hải Đăng", start_time=time(9, 0), lat=10.33, lon=107.08)]),
		],
	)
	trip_id = store.create(req, it)
	monkeypatch.setattr(streamlit_app, "_trip_store", lambda: store)

	at_trip = AppTest.from_file(app_path, default_timeout=30)
	at_trip.query_params["trip"] = trip_id
	at_trip.run()
	assert not at_trip.exception
	assert at_trip.session_state["chat_open"] is False

	toggle = next(b for b in at_trip.button if b.key == "chat_toggle_btn")
	toggle.click().run()
	assert at_trip.session_state["chat_open"] is True

	# Switching day keeps chat_open intact.
	day_ctrl = at_trip.get("button_group")[0]
	day_ctrl.set_value(2).run()
	assert not at_trip.exception
	assert at_trip.session_state["selected_day"] == 2
	assert at_trip.session_state["chat_open"] is True


def test_quick_pick_opens_chat_and_reply_while_closed_sets_unread(monkeypatch):
	from pathlib import Path
	from streamlit.testing.v1 import AppTest
	from travel_agent.config.settings import Settings
	from travel_agent.services.chat_service import ChatResult
	from travel_agent.ui import streamlit_app

	app_path = str(Path(__file__).resolve().parent.parent / "app.py")

	class FakeChatService:
		def __init__(self, *args, **kwargs):
			pass

		def handle(self, text, image, ctx):
			return ChatResult(reply=f"Trả lời: {text}")

	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(llm_api_key="k"), None, False))
	monkeypatch.setattr(streamlit_app, "ChatService", FakeChatService)

	at = AppTest.from_file(app_path, default_timeout=30)
	at.session_state["chat_open"] = False
	at.run()
	assert not at.exception

	quick_btn = next(b for b in at.button if b.label == "Đà Lạt 3 ngày")
	quick_btn.click().run()
	assert not at.exception
	assert at.session_state["chat_open"] is True
	assert at.session_state["chat_unread"] is False
	assert at.session_state["messages"][-1]["content"] == "Trả lời: Đà Lạt 3 ngày"

	# Close chat, then trigger a reply while closed: unread badge turns on.
	toggle = next(b for b in at.button if b.key == "chat_toggle_btn")
	toggle.click().run()
	assert at.session_state["chat_open"] is False

	at.chat_input[0].set_value("Xin chào").run()
	assert not at.exception
	assert at.session_state["chat_open"] is False
	assert at.session_state["chat_unread"] is True

	# Re-opening clears the unread badge.
	toggle = next(b for b in at.button if b.key == "chat_toggle_btn")
	toggle.click().run()
	assert at.session_state["chat_open"] is True
	assert at.session_state["chat_unread"] is False


def test_trip_query_restores_applied_state_and_map_toolbar_has_calendar_actions(monkeypatch):
	from datetime import date, time
	from pathlib import Path
	from streamlit.testing.v1 import AppTest
	from travel_agent.config.settings import Settings
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.ui import streamlit_app

	app_path = str(Path(__file__).resolve().parent.parent / "app.py")
	store = InMemoryTripStore()
	req = TripRequest(destination="Vũng Tàu", num_days=1, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[ItineraryDay(1, title="D1", activities=[ItineraryActivity(1, "Bãi Sau", start_time=time(8, 0), lat=10.34, lon=107.09)])],
	)
	trip_id = store.create(req, it)
	store.add_message(
		trip_id,
		"assistant",
		"Đã gợi ý quán.",
		payload={
			"type": "add_place",
			"place": {"place_id": "p1", "name": "Bánh khọt", "category": "food", "city": "Vũng Tàu", "lat": 10.345, "lon": 107.079, "meals": ["breakfast"]},
			"day": 1,
			"action": "insert",
			"time": "09:00",
			"applied": True,
		},
	)
	monkeypatch.setattr(streamlit_app, "_trip_store", lambda: store)
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(), None, False))
	monkeypatch.setattr(streamlit_app, "_cfg", lambda: Settings(enable_experimental=True))

	at = AppTest.from_file(app_path, default_timeout=30)
	at.query_params["trip"] = trip_id
	at.run()
	assert not at.exception
	assert at.session_state["trip"].destination == "Vũng Tàu"
	assert len(at.session_state["messages"]) == 1
	assert any(b.label == "✓ Đã thêm" and b.disabled for b in at.button)

	# Header row above the board holds .ics, Google Calendar (when experimental), and new-trip button.
	all_btns = list(at.button) + list(at.get("download_button"))
	assert any(".ics" in getattr(b, "label", "") for b in all_btns)
	assert any("Google Calendar" in b.label for b in at.button)
	assert any(b.key == "new_trip_btn" for b in at.button)
	# First option in day selector is "all" ("Tất cả ngày").
	day_ctrl = at.get("button_group")[0]
	assert day_ctrl.options[0] == "Tất cả ngày"
	# Single-day actions appear only when a single day is selected.
	day_ctrl.set_value("all").run()
	assert not at.exception
	assert not any(b.key == "apply_route_day_1" for b in at.button)


def test_add_option_to_day_removes_option_updates_routes_and_saves(monkeypatch):
	from datetime import date, time
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay, ItineraryOption
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.ui.streamlit_app import add_option_to_day

	store = InMemoryTripStore()
	req = TripRequest(destination="Vũng Tàu", num_days=1, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				1,
				title="Trung tâm",
				activities=[
					ItineraryActivity(1, "Ăn sáng", start_time=time(7, 30), is_meal=True, lat=10.34, lon=107.08),
					ItineraryActivity(1, "Ăn trưa", start_time=time(12, 0), is_meal=True, lat=10.34, lon=107.08),
				],
			)
		],
		options=[
			ItineraryOption(
				name="Hồ Đá Xanh",
				place_id="pid-hdx",
				lat=10.52,
				lon=107.18,
				rating=4.3,
				reviews=2100,
				thumbnail="https://example.com/hdx.jpg",
				category="sight",
				distance_km=28.0,
			)
		],
	)
	trip_id = store.create(req, it)

	class FakeRouting:
		def geocode(self, *a, **k):
			return None

		def matrix(self, coords, transport):
			n = len(coords)
			dur = [[0.0 if i == j else 2700.0 for j in range(n)] for i in range(n)]
			dist = [[0.0 if i == j else 28000.0 for j in range(n)] for i in range(n)]
			return dur, dist

	ok = add_option_to_day(
		it,
		req.destination,
		req.transport,
		option_index=0,
		day_number=1,
		routing_factory=lambda: FakeRouting(),
		trip_id=trip_id,
		trip_store=store,
	)
	assert ok is True
	assert it.options == []
	titles = [a.title for a in it.days[0].activities]
	assert any("Hồ Đá Xanh" in t for t in titles)
	added = next(a for a in it.days[0].activities if "Hồ Đá Xanh" in a.title)
	assert added.thumbnail == "https://example.com/hdx.jpg"
	assert added.category == "sight"
	assert (added.price_min, added.price_max) == (None, None)
	assert it.days[0].warnings  # timing check ran

	_, saved = store.get(trip_id)
	assert saved.options == []
	assert any("Hồ Đá Xanh" in a.title for a in saved.days[0].activities)
	assert saved.days[0].warnings == it.days[0].warnings


def test_option_selectbox_handles_removing_selected_last_option(monkeypatch):
	from datetime import date, time
	from pathlib import Path
	from streamlit.testing.v1 import AppTest
	from travel_agent.config.settings import Settings
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay, ItineraryOption
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.ui import streamlit_app

	app_path = str(Path(__file__).resolve().parent.parent / "app.py")
	store = InMemoryTripStore()
	req = TripRequest(destination="Vũng Tàu", num_days=1, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[ItineraryDay(1, title="D1", activities=[ItineraryActivity(1, "Bãi Sau", start_time=time(8, 0), lat=10.34, lon=107.09)])],
		options=[
			ItineraryOption(name="Hồ Đá Xanh", place_id="pid-1", lat=10.50, lon=107.17, distance_km=28.0),
			ItineraryOption(name="Đồi Cừu", place_id="pid-2", lat=10.54, lon=107.20, distance_km=35.0),
		],
	)
	trip_id = store.create(req, it)
	monkeypatch.setattr(streamlit_app, "_trip_store", lambda: store)
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(), None, False))

	at = AppTest.from_file(app_path, default_timeout=30)
	at.query_params["trip"] = trip_id
	at.run()
	assert not at.exception

	opt_box = next(s for s in at.selectbox if s.key == "option_pick_key")
	opt_box.set_value("pid-2").run()
	assert not at.exception

	add_btn = next(b for b in at.button if b.key == "add_option_btn")
	add_btn.click().run()
	assert not at.exception
	assert [o.place_id for o in at.session_state["itinerary"].options] == ["pid-1"]
	opt_box_after = next(s for s in at.selectbox if s.key == "option_pick_key")
	assert opt_box_after.value == "pid-1"


def test_add_option_to_day_rolls_back_on_routing_or_save_error():
	from datetime import date, time
	import pytest
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay, ItineraryOption, Leg
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.ui.streamlit_app import add_option_to_day

	def make_trip():
		store = InMemoryTripStore()
		req = TripRequest(destination="Vũng Tàu", num_days=1, start_date=date(2026, 12, 20))
		it = Itinerary(
			start_date=date(2026, 12, 20),
			days=[
				ItineraryDay(
					1,
					title="Bãi Trước",
					activities=[
						ItineraryActivity(1, "Ăn sáng", start_time=time(7, 30), is_meal=True, lat=10.34, lon=107.08),
					],
					legs=[],
					warnings=["cảnh báo cũ"],
				)
			],
			options=[ItineraryOption(name="Hồ Đá Xanh", place_id="pid-hdx", lat=10.52, lon=107.18, distance_km=28.0)],
		)
		trip_id = store.create(req, it)
		return store, trip_id, it

	# Routing error rolls back itinerary state before touching store.
	store, trip_id, it = make_trip()

	class FailingRouting:
		def geocode(self, *a, **k):
			return None

		def matrix(self, *a, **k):
			raise RuntimeError("ORS down")

	with pytest.raises(RuntimeError, match="ORS down"):
		add_option_to_day(
			it, "Vũng Tàu", "motorbike", 0, 1, lambda: FailingRouting(), trip_id=trip_id, trip_store=store
		)
	assert [o.place_id for o in it.options] == ["pid-hdx"]
	assert len(it.days[0].activities) == 1
	assert it.days[0].warnings == ["cảnh báo cũ"]

	# Save error rolls back both option removal and day mutations.
	store2, trip_id2, it2 = make_trip()

	class BrokenStore:
		def update_itinerary(self, *a, **k):
			raise RuntimeError("DB down")

	class OkRouting:
		def geocode(self, *a, **k):
			return None

		def matrix(self, coords, transport):
			n = len(coords)
			return (
				[[0.0 if i == j else 1800.0 for j in range(n)] for i in range(n)],
				[[0.0 if i == j else 28000.0 for j in range(n)] for i in range(n)],
			)

	with pytest.raises(RuntimeError, match="DB down"):
		add_option_to_day(
			it2, "Vũng Tàu", "motorbike", 0, 1, lambda: OkRouting(), trip_id=trip_id2, trip_store=BrokenStore()
		)
	assert [o.place_id for o in it2.options] == ["pid-hdx"]
	assert len(it2.days[0].activities) == 1
	assert it2.days[0].legs == []
	assert it2.days[0].warnings == ["cảnh báo cũ"]
	_, persisted = store2.get(trip_id2)
	assert [o.place_id for o in persisted.options] == ["pid-hdx"]
	assert len(persisted.days[0].activities) == 1


def test_chat_created_trip_keeps_chat_open_while_form_closes_it(monkeypatch):
	from datetime import date, time
	from pathlib import Path
	from streamlit.testing.v1 import AppTest
	from travel_agent.config.settings import Settings
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.chat_service import ChatResult
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.ui import streamlit_app

	app_path = str(Path(__file__).resolve().parent.parent / "app.py")
	store = InMemoryTripStore()
	new_req = TripRequest(destination="Đà Lạt", num_days=1, start_date=date(2026, 12, 21))
	new_it = Itinerary(
		start_date=date(2026, 12, 21),
		days=[ItineraryDay(1, title="D1", activities=[ItineraryActivity(1, "Hồ Xuân Hương", start_time=time(8, 0), lat=11.94, lon=108.44)])],
	)

	class FakeChatService:
		def __init__(self, *args, **kwargs):
			pass

		def handle(self, text, image, ctx):
			return ChatResult(reply="Đã tạo trip từ lịch tour.", new_trip=(new_req, new_it))

	class FakeWorkflow:
		def __init__(self, *args, **kwargs):
			pass

		def generate(self, *args, **kwargs):
			return new_it

	monkeypatch.setattr(streamlit_app, "_trip_store", lambda: store)
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(llm_api_key="k", tavily_api_key="t"), None, False))
	monkeypatch.setattr(streamlit_app, "ChatService", FakeChatService)
	monkeypatch.setattr(streamlit_app, "TravelWorkflow", FakeWorkflow)

	# Chat-created trip keeps panel open.
	at_chat = AppTest.from_file(app_path, default_timeout=30)
	at_chat.run()
	assert at_chat.session_state["chat_open"] is True
	at_chat.chat_input[0].set_value("Ngày 1: 08:00 Hồ Xuân Hương").run()
	assert not at_chat.exception
	assert at_chat.session_state["itinerary"] is not None
	assert at_chat.session_state["chat_open"] is True
	assert at_chat.session_state["chat_unread"] is False

	# Form "Lập kế hoạch" closes panel so the generated trip takes focus.
	at_form = AppTest.from_file(app_path, default_timeout=30)
	at_form.run()
	assert at_form.session_state["chat_open"] is True
	at_form.text_input(key="form_destination").set_value("Đà Lạt")
	submit_btn = next(b for b in at_form.button if "Lập kế hoạch" in b.label)
	submit_btn.click().run()
	assert not at_form.exception
	assert at_form.session_state["itinerary"] is not None
	assert at_form.session_state["chat_open"] is False
