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
	from travel_agent.ui.streamlit_app import CSS, _chat_state_css

	# Launcher pill sits at bottom-left on every width; bottom-right 0-90px stays clear.
	assert "left: 20px;" in CSS
	assert "bottom: 20px;" in CSS
	assert "bottom: 92px;" in CSS
	assert "right: 20px;" not in CSS
	assert "bottom: 88px;" not in CSS

	open_css = _chat_state_css(chat_open=True, chat_unread=False)
	assert "visibility:hidden" not in open_css
	assert "button::after" not in open_css
	assert "margin-left:412px" in open_css

	open_unread_css = _chat_state_css(chat_open=True, chat_unread=True)
	assert "button::after" not in open_unread_css

	closed_clean = _chat_state_css(chat_open=False, chat_unread=False)
	assert "visibility:hidden" in closed_clean
	assert "button::after" not in closed_clean

	closed_unread = _chat_state_css(chat_open=False, chat_unread=True)
	assert "visibility:hidden" in closed_unread
	assert "button::after" in closed_unread
	assert "#e3912b" in closed_unread

	docked_open = _chat_state_css(chat_open=True, chat_unread=False, has_trip=True)
	assert "@media (min-width:1100px)" in docked_open
	assert "width:calc(100% - 396px)" in docked_open
	assert "width:380px" in docked_open
	assert "bottom:96px" in docked_open
	assert ".st-key-chat_toggle{opacity:0;visibility:hidden;pointer-events:none;}" in docked_open

	docked_closed = _chat_state_css(chat_open=False, chat_unread=False, has_trip=True)
	assert "visibility:hidden" in docked_closed
	assert "right:20px" not in docked_closed
	assert "bottom:12px" not in docked_closed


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
	assert toggle.label == "Trợ lý"

	# Tour hint text references bottom-left Trợ lý button with no decorative emojis.
	tour_btn = next(b for b in at_start.button if b.label == "Tải lịch tour")
	tour_btn.click().run()
	assert not at_start.exception
	assert at_start.session_state["chat_open"] is True
	info_texts = [el.value for el in at_start.info]
	assert any("góc trái dưới" in t and "Trợ lý" in t for t in info_texts)
	assert all("💬" not in t and "📎" not in t and "góc phải dưới" not in t for t in info_texts)

	# Panel header close control closes chat.
	close_btn = next(b for b in at_start.button if b.key == "chat_close_btn")
	assert close_btn.label == "✕"
	close_btn.click().run()
	assert not at_start.exception
	assert at_start.session_state["chat_open"] is False

	# Loading ?trip=<id> defaults to closed and has no st.segmented_control (day tabs moved into trip_board).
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
	assert len(at_trip.get("button_group")) == 0

	toggle = next(b for b in at_trip.button if b.key == "chat_toggle_btn")
	toggle.click().run()
	assert at_trip.session_state["chat_open"] is True

	# selected_day persists across chat toggles/reruns.
	at_trip.session_state["selected_day"] = 2
	at_trip.run()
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
	# st.segmented_control is removed; day tabs live inside the trip_board component.
	assert len(at.get("button_group")) == 0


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


def test_option_add_row_removed_and_board_events_are_idempotent_with_undo(monkeypatch):
	from datetime import date, time
	from pathlib import Path
	from streamlit.testing.v1 import AppTest
	from travel_agent.config.settings import Settings
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay, ItineraryOption
	from travel_agent.models.place import Place
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.place_search import PlaceSearchResult
	from travel_agent.services.places_store import InMemoryPlacesStore
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.ui import streamlit_app

	app_path = str(Path(__file__).resolve().parent.parent / "app.py")
	store = InMemoryTripStore()
	places_store = InMemoryPlacesStore()
	req = TripRequest(destination="Vũng Tàu", num_days=2, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				1,
				title="D1",
				activities=[
					ItineraryActivity(1, "Bãi Sau", start_time=time(8, 0), lat=10.34, lon=107.09),
					ItineraryActivity(1, "Ăn trưa", start_time=time(12, 0), is_meal=True, lat=10.35, lon=107.08),
				],
			),
			ItineraryDay(
				2,
				title="D2",
				activities=[ItineraryActivity(2, "Bạch Dinh", start_time=time(9, 0), lat=10.348, lon=107.071)],
			),
		],
		options=[
			ItineraryOption(name="Hồ Đá Xanh", place_id="pid-1", lat=10.50, lon=107.17, distance_km=28.0),
			ItineraryOption(name="Đồi Cừu", place_id="pid-2", lat=10.54, lon=107.20, distance_km=35.0),
		],
	)
	trip_id = store.create(req, it)
	monkeypatch.setattr(streamlit_app, "_trip_store", lambda: store)
	monkeypatch.setattr(streamlit_app, "_places_store", lambda: places_store)
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(), None, False))

	# Old Streamlit option_add_row widgets are gone (AC7).
	at = AppTest.from_file(app_path, default_timeout=30)
	at.query_params["trip"] = trip_id
	at.run()
	assert not at.exception
	assert not any(s.key == "option_pick_key" for s in at.selectbox)
	assert not any(b.key == "add_option_btn" for b in at.button)

	# Simulate board events via handle_board_event with a fresh session_state dict.
	from streamlit.util import AttributeDictionary
	fake_state = AttributeDictionary({"selected_day": 1})
	monkeypatch.setattr(streamlit_app.st, "session_state", fake_state)
	search_place = Place(
		place_id="pid-gh",
		name="Hải Sản Gành Hào",
		category="food",
		city="Vũng Tàu",
		lat=10.349,
		lon=107.072,
		rating=4.6,
		reviews=2500,
	)
	sr = PlaceSearchResult(query="hải sản", places=[search_place])

	# AC5 + AC8: Add search place to day 2; duplicate event id is ignored.
	add_ev = {"id": "ev-1", "type": "add_search_place", "place_id": "pid-gh", "day": 2}
	assert streamlit_app.handle_board_event(
		add_ev,
		it,
		req,
		catalog=[],
		search_result=sr,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is True
	assert len(it.days[1].activities) == 2
	assert fake_state["undo_snapshot"]["message"] == "Đã thêm Hải Sản Gành Hào vào ngày 2"
	assert fake_state["board_search_result"] is None

	# Same event id again -> idempotent no-op!
	assert streamlit_app.handle_board_event(
		add_ev,
		it,
		req,
		catalog=[],
		search_result=sr,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is False
	assert len(it.days[1].activities) == 2

	# AC6: ask_assistant opens chat with exact prefilled prompt and resolved Place.
	ask_ev = {"id": "ev-2", "type": "ask_assistant", "place_id": "pid-gh", "name": "Hải Sản Gành Hào"}
	assert streamlit_app.handle_board_event(
		ask_ev,
		it,
		req,
		catalog=[],
		search_result=sr,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is True
	assert fake_state["chat_open"] is True
	assert (
		fake_state["pending_chat_text"]
		== "Có nên thêm Hải Sản Gành Hào vào lịch không? Nên đi ngày nào, giờ nào?"
	)
	assert fake_state["pending_chat_place"] is search_place

	# AC7: add_option removes option and adds to day.
	opt_ev = {"id": "ev-3", "type": "add_option", "option_index": 1, "day": 1}
	assert streamlit_app.handle_board_event(
		opt_ev,
		it,
		req,
		catalog=[],
		search_result=None,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is True
	assert [o.place_id for o in it.options] == ["pid-1"]
	assert fake_state["undo_snapshot"]["message"] == "Đã thêm Đồi Cừu vào ngày 1"

	# AC7: remove_activity removes stop and sets undo snapshot.
	rm_ev = {"id": "ev-4", "type": "remove_activity", "day": 1, "activity_index": 0}
	before_len = len(it.days[0].activities)
	assert streamlit_app.handle_board_event(
		rm_ev,
		it,
		req,
		catalog=[],
		search_result=None,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is True
	assert len(it.days[0].activities) == before_len - 1
	assert "Đã bỏ" in fake_state["undo_snapshot"]["message"]


def test_undo_banner_button_restores_itinerary_and_saves(monkeypatch):
	from copy import deepcopy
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
	original = Itinerary(
		start_date=date(2026, 12, 20),
		days=[ItineraryDay(1, title="D1", activities=[ItineraryActivity(1, "Bãi Sau", start_time=time(8, 0), lat=10.34, lon=107.09)])],
	)
	modified = deepcopy(original)
	modified.days[0].activities.append(ItineraryActivity(1, "Gành Hào", start_time=time(10, 0), lat=10.35, lon=107.07))
	trip_id = store.create(req, modified)

	monkeypatch.setattr(streamlit_app, "_trip_store", lambda: store)
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(), None, False))

	at = AppTest.from_file(app_path, default_timeout=30)
	at.query_params["trip"] = trip_id
	at.run()
	assert not at.exception
	at.session_state["undo_snapshot"] = {
		"trip_id": trip_id,
		"message": "Đã thêm Gành Hào vào ngày 1",
		"itinerary": original,
		"selected_day": 1,
	}
	at.run()
	assert not at.exception
	undo_btn = next(b for b in at.button if b.key == "undo_trip_btn")
	undo_btn.click().run()
	assert not at.exception
	assert len(at.session_state["itinerary"].days[0].activities) == 1
	assert at.session_state["undo_snapshot"] is None
	_, persisted = store.get(trip_id)
	assert len(persisted.days[0].activities) == 1

	# Mismatched trip_id snapshot is ignored and cleared (never overwrites another trip).
	at.session_state["undo_snapshot"] = {
		"trip_id": "other-trip-id",
		"message": "Stale undo",
		"itinerary": modified,
		"selected_day": 1,
	}
	at.run()
	assert not at.exception
	assert not any(b.key == "undo_trip_btn" for b in at.button)
	assert at.session_state["undo_snapshot"] is None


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

	# Chat-created trip keeps panel open and clears stale board/undo state.
	at_chat = AppTest.from_file(app_path, default_timeout=30)
	at_chat.run()
	assert at_chat.session_state["chat_open"] is True
	at_chat.session_state["undo_snapshot"] = {"trip_id": "old", "message": "old", "itinerary": new_it}
	at_chat.session_state["board_search_result"] = "stale"
	at_chat.chat_input[0].set_value("Ngày 1: 08:00 Hồ Xuân Hương").run()
	assert not at_chat.exception
	assert at_chat.session_state["itinerary"] is not None
	assert at_chat.session_state["chat_open"] is True
	assert at_chat.session_state["chat_unread"] is False
	assert at_chat.session_state["undo_snapshot"] is None
	assert at_chat.session_state["board_search_result"] is None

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


def test_quick_add_search_place_preserves_metadata_meal_window_and_never_moves_earlier():
	from datetime import date, time
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.models.place import Place
	from travel_agent.ui.streamlit_app import add_search_place_to_day
	from travel_agent.ui.trip_board import build_trip_board_payload

	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				2,
				title="Núi Lớn + Bãi Dứa",
				activities=[
					ItineraryActivity(2, "Ăn trưa", start_time=time(13, 40), is_meal=True, lat=10.340, lon=107.070),
					ItineraryActivity(2, "Bãi Dứa", start_time=time(16, 0), lat=10.320, lon=107.070),
				],
			)
		],
	)
	place = Place(
		place_id="pid-bb",
		name="Hải Sản Bờ Biển",
		category="food",
		city="Vũng Tàu",
		lat=10.330,
		lon=107.070,
		address="123 Trần Phú, Phường 5, Vũng Tàu",
		rating=4.6,
		reviews=1200,
		thumbnail="https://example.com/bb.jpg",
	)

	class FakeRouting:
		def geocode(self, *a, **k):
			return None

		def matrix(self, coords, transport):
			n = len(coords)
			return (
				[[0.0 if i == j else 600.0 for j in range(n)] for i in range(n)],
				[[0.0 if i == j else 2000.0 for j in range(n)] for i in range(n)],
			)

	added = add_search_place_to_day(it, "Vũng Tàu", "motorbike", place, 2, lambda: FakeRouting())
	assert added.start_time == time(14, 50)
	assert added.title == "Ghé Hải Sản Bờ Biển"
	assert added.location == "Hải Sản Bờ Biển"
	assert added.is_meal is False
	assert added.rating == 4.6
	assert added.reviews == 1200
	assert added.thumbnail == "https://example.com/bb.jpg"
	assert added.category == "food"
	assert added.place_id == "pid-bb"
	assert (added.lat, added.lon) == (10.330, 107.070)

	# Existing stop Bãi Dứa is never moved earlier (remains >= 16:00).
	bai_dua = next(a for a in it.days[0].activities if a.title == "Bãi Dứa")
	assert bai_dua.start_time >= time(16, 0)

	# Rendered board card shows name, rating, category chip, and NO "Ăn trưa" meal chip or street address.
	html = build_trip_board_payload(it, "Vũng Tàu", 2)["list_html"]
	assert "Ghé Hải Sản Bờ Biển" in html
	assert '<div class="tb-place">Hải Sản Bờ Biển</div>' in html
	assert "123 Trần Phú" not in html
	assert "★ 4.6 (1.2k)" in html
	assert "Quán ăn" in html
	# Only 1 meal chip (from the original 13:40 Ăn trưa), not from 14:50 Hải Sản Bờ Biển.
	assert html.count("tb-chip-meal") == 1

	# Inside a real meal window (12:00 lunch), food gets is_meal=True and "Ăn tại ..."
	it_lunch = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				1,
				activities=[
					ItineraryActivity(1, "Sáng", start_time=time(10, 0), lat=10.340, lon=107.070),
					ItineraryActivity(1, "Chiều", start_time=time(14, 0), lat=10.320, lon=107.070),
				],
			)
		],
	)
	lunch_added = add_search_place_to_day(it_lunch, "Vũng Tàu", "motorbike", place, 1, lambda: None)
	assert lunch_added.start_time == time(12, 0)
	assert lunch_added.is_meal is True
	assert lunch_added.title == "Ăn tại Hải Sản Bờ Biển"
	assert lunch_added.location == "Hải Sản Bờ Biển"


def test_advise_on_place_skips_maps_lookup_and_returns_add_place_payload():
	from datetime import date, time
	from travel_agent.config.settings import Settings
	from travel_agent.models.chat_schemas import PlaceAdvice
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.models.place import Place
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.chat_service import ChatContext, ChatService
	from travel_agent.services.places_store import InMemoryPlacesStore

	class FakeLLM:
		used_fallback = False

		def run(self, prompt, schema, **kwargs):
			assert schema is PlaceAdvice
			return PlaceAdvice(
				fit="good",
				reason="Gần Bãi Dứa, hợp ăn tối ngày 2.",
				day=2,
				action="insert",
				time="18:30",
				replace_index=None,
			)

	class ExplodingMaps:
		api_key = "k"

		def lookup_place(self, *a, **k):
			raise AssertionError("Should not call Google Maps when place is already resolved")

	req = TripRequest(destination="Vũng Tàu", num_days=2, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(1, activities=[ItineraryActivity(1, "Bãi Trước", start_time=time(8, 0), lat=10.345, lon=107.072)]),
			ItineraryDay(2, activities=[ItineraryActivity(2, "Bãi Dứa", start_time=time(16, 0), lat=10.330, lon=107.070)]),
		],
	)
	place = Place(
		place_id="pid-bb",
		name="Hải Sản Bờ Biển",
		category="food",
		city="Vũng Tàu",
		lat=10.331,
		lon=107.071,
		rating=4.6,
		reviews=1200,
	)
	svc = ChatService(
		llm=FakeLLM(),
		maps=ExplodingMaps(),
		places_store=InMemoryPlacesStore(),
		routing_factory=lambda: None,
		config=Settings(),
	)
	res = svc.advise_on_place(place, ChatContext(request=req, itinerary=it, history=[]))
	assert res.payload is not None
	assert res.payload["type"] == "add_place"
	assert res.payload["day"] == 2
	assert res.payload["time"] == "18:30"
	assert res.payload["place"]["place_id"] == "pid-bb"
	assert "Hải Sản Bờ Biển" in res.reply
	assert "Hợp" in res.reply


def test_selected_day_round_trips_and_route_suggestion_event(monkeypatch):
	from datetime import date, time
	from streamlit.util import AttributeDictionary
	from travel_agent.config.settings import Settings
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay, RouteSuggestion
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.places_store import InMemoryPlacesStore
	from travel_agent.services.trip_store import InMemoryTripStore
	from travel_agent.ui import streamlit_app

	store = InMemoryTripStore()
	places_store = InMemoryPlacesStore()
	req = TripRequest(destination="Vũng Tàu", num_days=2, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(1, title="D1", activities=[ItineraryActivity(1, "Bãi Sau", start_time=time(8, 0))]),
			ItineraryDay(
				2,
				title="D2",
				activities=[
					ItineraryActivity(2, "Điểm A", start_time=time(8, 0)),
					ItineraryActivity(2, "Điểm B", start_time=time(10, 0)),
				],
				suggestion=RouteSuggestion(order=[1, 0], saved_minutes=20),
			),
		],
	)
	trip_id = store.create(req, it)
	fake_state = AttributeDictionary({"selected_day": 1, "selected_day_seq": 0})
	monkeypatch.setattr(streamlit_app.st, "session_state", fake_state)

	# selected_day from client-side tab click round-trips via board event.
	rm_ev = {"id": "ev-sd-1", "type": "remove_activity", "day": 2, "activity_index": 1, "selected_day": 2}
	assert streamlit_app.handle_board_event(
		rm_ev,
		it,
		req,
		catalog=[],
		search_result=None,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is True
	assert fake_state["selected_day"] == 2
	assert fake_state["undo_snapshot"]["selected_day"] == 2

	# Restoring undo bumps selected_day_seq so JS syncs to the restored day.
	fake_state["pending_selected_day"] = 1
	streamlit_app.apply_pending_selected_day()
	assert fake_state["selected_day"] == 1
	assert fake_state["selected_day_seq"] == 1

	# apply_route_suggestion event reorders the target day and clears suggestion.
	it.days[1].activities.append(ItineraryActivity(2, "Điểm B", start_time=time(10, 0)))
	it.days[1].suggestion = RouteSuggestion(order=[1, 0], saved_minutes=20)
	sugg_ev = {"id": "ev-rs-1", "type": "apply_route_suggestion", "day": 2, "selected_day": 2}
	assert streamlit_app.handle_board_event(
		sugg_ev,
		it,
		req,
		catalog=[],
		search_result=None,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is True
	assert [a.title for a in it.days[1].activities] == ["Điểm B", "Điểm A"]
	assert it.days[1].suggestion is None

	# Accordion detail state resets on remove_activity / apply_route_suggestion / close_search.
	fake_state["board_place_detail"] = {"request_key": "rk-old", "status": "ready"}
	rm_ev2 = {"id": "ev-sd-2", "type": "remove_activity", "day": 2, "activity_index": 0, "selected_day": 2}
	assert streamlit_app.handle_board_event(
		rm_ev2,
		it,
		req,
		catalog=[],
		search_result=None,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is True
	assert fake_state["board_place_detail"] is None

	fake_state["board_place_detail"] = {"request_key": "rk-old-2", "status": "ready"}
	cs_ev = {"id": "ev-cs-1", "type": "close_search", "selected_day": 2}
	assert streamlit_app.handle_board_event(
		cs_ev,
		it,
		req,
		catalog=[],
		search_result=None,
		run_settings=Settings(),
		routing_factory=lambda: None,
		trip_id=trip_id,
		trip_store=store,
		places_store=places_store,
	) is True
	assert fake_state["board_place_detail"] is None


def test_quick_add_between_1400_and_1600_keeps_1600_and_rechecks_meal_after_timing_push():
	from datetime import date, time
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.models.place import Place
	from travel_agent.ui.streamlit_app import add_search_place_to_day

	class ShortLegRouting:
		def geocode(self, *a, **k):
			return None

		def matrix(self, coords, transport):
			n = len(coords)
			return (
				[[0.0 if i == j else 300.0 for j in range(n)] for i in range(n)],
				[[0.0 if i == j else 1500.0 for j in range(n)] for i in range(n)],
			)

	# Regression: stops at 14:00 (Mũi Nghinh Phong) and 16:00 (Bãi Dứa); insert between -> 16:00 stays 16:00.
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				2,
				activities=[
					ItineraryActivity(2, "Mũi Nghinh Phong", start_time=time(14, 0), lat=10.321, lon=107.084),
					ItineraryActivity(2, "Bãi Dứa", start_time=time(16, 0), lat=10.331, lon=107.074),
				],
			)
		],
	)
	place = Place(
		place_id="pid-bb",
		name="Hải Sản Bờ Biển",
		category="food",
		city="Vũng Tàu",
		lat=10.326,
		lon=107.079,
		rating=4.5,
		reviews=800,
	)
	added = add_search_place_to_day(it, "Vũng Tàu", "motorbike", place, 2, lambda: ShortLegRouting())
	assert added.start_time == time(15, 0)
	assert added.is_meal is False
	assert added.title == "Ghé Hải Sản Bờ Biển"
	bai_dua = next(a for a in it.days[0].activities if a.title == "Bãi Dứa")
	assert bai_dua.start_time == time(16, 0)

	# Minor from review-1: food stop initially in meal window (13:30) pushed to 14:00 by timing check -> is_meal flips to False.
	it_push = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				1,
				activities=[
					ItineraryActivity(1, "Tham quan", start_time=time(13, 0), lat=10.340, lon=107.070),
					ItineraryActivity(1, "Chiều", start_time=time(14, 0), lat=10.320, lon=107.070),
				],
			)
		],
	)
	# Midpoint of 13:00 and 14:00 is 13:30 (lunch window); 13:00 + 45m stay + 15m leg = 14:00 (pushed out of lunch window!)
	class FifteenMinLegRouting:
		def geocode(self, *a, **k):
			return None

		def matrix(self, coords, transport):
			n = len(coords)
			return (
				[[0.0 if i == j else 900.0 for j in range(n)] for i in range(n)],
				[[0.0 if i == j else 5000.0 for j in range(n)] for i in range(n)],
			)

	pushed = add_search_place_to_day(it_push, "Vũng Tàu", "motorbike", place, 1, lambda: FifteenMinLegRouting())
	assert pushed.start_time == time(14, 0)
	assert pushed.is_meal is False
	assert pushed.title == "Ghé Hải Sản Bờ Biển"
