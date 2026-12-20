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

	# Calendar buttons live in the right map column (columns[3]), not the left plan column (columns[0]).
	def _walk(node):
		yield node
		for ch in getattr(node, "children", {}).values():
			yield from _walk(ch)
	map_col_texts = [
		getattr(el, "label", "") or getattr(el, "value", "")
		for el in _walk(at.columns[3])
	]
	plan_col_texts = [
		getattr(el, "label", "") or getattr(el, "value", "")
		for el in _walk(at.columns[0])
	]
	assert any(".ics" in t for t in map_col_texts)
	assert any("Google Calendar" in t for t in map_col_texts)
	assert not any(".ics" in t for t in plan_col_texts)
	assert not any("Google Calendar" in t for t in plan_col_texts)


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
