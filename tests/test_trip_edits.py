from copy import deepcopy
from datetime import date, time
from pathlib import Path

from travel_agent.config.settings import Settings
from travel_agent.models.chat_schemas import StopPriceEstimate, StopPriceEstimates, TripEditOp
from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	Leg,
	format_day_total,
)
from travel_agent.models.llm_schemas import PlanDraft, PlannedActivity, PlannedDay
from travel_agent.models.place import Place
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.places_store import InMemoryPlacesStore
from travel_agent.services.trip_edits import (
	apply_edit_ops,
	apply_edit_payload,
	prepare_edit_preview,
	replan_single_day,
)
from travel_agent.services.trip_store import InMemoryTripStore


def _sample_trip() -> tuple[TripRequest, Itinerary]:
	req = TripRequest(
		destination="Vũng Tàu",
		num_days=3,
		start_date=date(2026, 12, 20),
		pace="balanced",
		transport="motorbike",
	)
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				day_number=1,
				title="Bãi Trước",
				activities=[
					ItineraryActivity(
						1,
						"Ăn sáng Bánh khọt",
						"07:30 Ăn sáng Bánh khọt | Gốc Vú Sữa",
						start_time=time(7, 30),
						location="Gốc Vú Sữa",
						is_meal=True,
						lat=10.345,
						lon=107.079,
						place_id="p-bk",
						category="food",
						price_min=50_000,
						price_max=70_000,
					),
					ItineraryActivity(
						1,
						"Hồ Mây Park",
						"09:00 Hồ Mây Park",
						start_time=time(9, 0),
						location="Hồ Mây Park",
						lat=10.359,
						lon=107.071,
						place_id="p-hm",
						category="sight",
						price_min=400_000,
						price_max=400_000,
					),
					ItineraryActivity(
						1,
						"Ăn tối Lẩu cá đuối",
						"18:30 Ăn tối Lẩu cá đuối | Hoàng Minh",
						start_time=time(18, 30),
						location="Lẩu cá đuối Hoàng Minh",
						is_meal=True,
						lat=10.346,
						lon=107.081,
						place_id="p-lcd",
						category="food",
						price_min=150_000,
						price_max=200_000,
					),
				],
			),
			ItineraryDay(
				day_number=2,
				title="Núi Nhỏ",
				activities=[
					ItineraryActivity(
						2,
						"Tượng Chúa Kitô",
						"08:00 Tượng Chúa Kitô",
						start_time=time(8, 0),
						lat=10.326,
						lon=107.084,
						place_id="p-tc",
						category="sight",
						price_min=0,
						price_max=0,
					),
					ItineraryActivity(
						2,
						"Mũi Nghinh Phong",
						"08:30 Mũi Nghinh Phong",
						start_time=time(8, 30),
						lat=10.321,
						lon=107.084,
						place_id="p-mnp",
						category="sight",
						price_min=0,
						price_max=0,
					),
					ItineraryActivity(
						2,
						"Ăn trưa",
						"12:00 Ăn trưa | Cơm niêu",
						start_time=time(12, 0),
						location="Cơm niêu",
						is_meal=True,
						lat=10.335,
						lon=107.088,
						place_id="p-cn",
						category="food",
						price_min=80_000,
						price_max=120_000,
					),
					ItineraryActivity(
						2,
						"Bãi Sau",
						"13:00 Bãi Sau",
						start_time=time(13, 0),
						lat=10.338,
						lon=107.095,
						place_id="p-bs",
						category="sight",
						price_min=0,
						price_max=0,
					),
				],
				legs=[Leg(10, 2.0), Leg(15, 4.0), Leg(15, 3.0)],
			),
			ItineraryDay(
				day_number=3,
				title="Bãi Dứa",
				activities=[
					ItineraryActivity(
						3,
						"Bạch Dinh",
						"08:30 Bạch Dinh",
						start_time=time(8, 30),
						lat=10.348,
						lon=107.071,
						place_id="p-bd",
						category="sight",
						price_min=15_000,
						price_max=15_000,
					),
				],
			),
		],
	)
	return req, it


class _FakeRouting:
	def __init__(self, leg_minutes: int = 15):
		self.leg_seconds = leg_minutes * 60
		self.calls = 0

	def geocode(self, *a, **k):
		return None

	def matrix(self, coords, transport):
		self.calls += 1
		n = len(coords)
		dur = [[0.0 if i == j else float(self.leg_seconds) for j in range(n)] for i in range(n)]
		dist = [[0.0 if i == j else 3000.0 for j in range(n)] for i in range(n)]
		return dur, dist


def _place(pid: str, name: str, cat: str, lat: float, lon: float) -> Place:
	return Place(
		place_id=pid,
		name=name,
		category=cat,
		city="Vũng Tàu",
		lat=lat,
		lon=lon,
		rating=4.5,
		reviews=500,
	)


def test_remove_op_by_name_and_drops_price_from_total():
	req, it = _sample_trip()
	before_total = format_day_total(it.days[0].activities)
	assert "640k" in before_total

	res = apply_edit_ops(
		it,
		req,
		[TripEditOp(op="remove", day=1, place_name="Hồ Mây")],
		routing_factory=lambda: _FakeRouting(),
	)
	assert res.ok is True
	assert res.touched_days == [1]
	# Original itinerary is untouched (ops run on a copy).
	assert len(it.days[0].activities) == 3
	assert [a.title for a in res.itinerary.days[0].activities] == [
		"Ăn sáng Bánh khọt",
		"Ăn tối Lẩu cá đuối",
	]
	after_total = format_day_total(res.itinerary.days[0].activities)
	assert "240k" in after_total
	assert res.itinerary.days[1] == it.days[1]


def test_move_op_across_days_refreshes_both_days():
	req, it = _sample_trip()
	routing = _FakeRouting(10)
	res = apply_edit_ops(
		it,
		req,
		[TripEditOp(op="move", day=1, index=1, place_name="Hồ Mây", to_day=3, time="14:00")],
		routing_factory=lambda: routing,
	)
	assert res.ok is True
	assert res.touched_days == [1, 3]
	assert routing.calls == 2
	assert all("Hồ Mây" not in a.title for a in res.itinerary.days[0].activities)
	d3 = res.itinerary.days[2].activities
	assert [a.title for a in d3] == ["Bạch Dinh", "Hồ Mây Park"]
	assert d3[1].day_number == 3
	assert d3[1].start_time == time(14, 0)


def test_retime_pushes_later_stops_only_and_rechecks_meal_slot():
	req, it = _sample_trip()
	# Day 2 has tight earlier stops (08:00, 08:30). Retiming 12:00 -> 12:30 must NOT shift 08:30,
	# while pushing 13:00 Bãi Sau forward to 12:30 + 45m stay + 15m leg = 13:30.
	res = apply_edit_ops(
		it,
		req,
		[TripEditOp(op="retime", day=2, index=2, place_name="Ăn trưa", time="12:30")],
		routing_factory=lambda: _FakeRouting(15),
	)
	assert res.ok is True
	d2 = res.itinerary.days[1]
	assert d2.activities[0].start_time == time(8, 0)
	assert d2.activities[1].start_time == time(8, 30)
	assert not any("Mũi Nghinh Phong" in w for w in d2.warnings)
	assert d2.activities[2].start_time == time(12, 30)
	assert d2.activities[2].is_meal is True
	assert d2.activities[3].start_time == time(13, 30)
	assert any("Bãi Sau" in w and "13:30" in w for w in d2.warnings)

	# Retiming a food stop out of meal windows flips is_meal to False.
	res_out = apply_edit_ops(
		it,
		req,
		[TripEditOp(op="retime", day=2, index=2, time="15:00")],
		routing_factory=lambda: None,
	)
	assert res_out.ok is True
	retimed_stop = next(a for a in res_out.itinerary.days[1].activities if a.place_id == "p-cn")
	assert retimed_stop.start_time == time(15, 0)
	assert retimed_stop.is_meal is False


def test_replace_uses_stub_search_nearest_to_neighbours_and_prices():
	req, it = _sample_trip()
	far = _place("p-far", "Hải Sản Xa", "food", 10.420, 107.150)
	near = _place("p-near", "Hải Sản Bờ Biển", "food", 10.358, 107.072)
	old = _place("p-lcd", "Lẩu cá đuối Hoàng Minh", "food", 10.346, 107.081)
	seen_queries = []

	def stub_search(query, city, cat, anchor):
		seen_queries.append((query, city, cat, anchor))
		return [old, far, near]

	payload, err = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="replace", day=1, index=2, place_name="Lẩu cá đuối", query="hải sản", category="food")],
		search_fn=stub_search,
		price_fn=lambda dest, items: {items[0][0]: (250_000, 180_000)},
	)
	assert err is None
	assert payload["labels"] == ["⇄ Thay Ăn tối Lẩu cá đuối bằng Hải Sản Bờ Biển (ngày 1, 18:30)"]
	assert seen_queries[0][1] == "Vũng Tàu"
	# Original itinerary untouched before Áp dụng.
	assert it.days[0].activities[2].place_id == "p-lcd"

	res = apply_edit_payload(it, req, payload, routing_factory=lambda: None)
	assert res.ok is True
	replaced = res.itinerary.days[0].activities[2]
	assert replaced.place_id == "p-near"
	assert replaced.title == "Ăn tối tại Hải Sản Bờ Biển"
	assert replaced.start_time == time(18, 30)
	assert (replaced.price_min, replaced.price_max) == (180_000, 250_000)


def test_add_with_stub_search_and_price_estimate():
	req, it = _sample_trip()
	cafe = _place("p-cf", "Cà Phê Biển", "cafe", 10.347, 107.075)
	payload, err = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="add", day=3, query="cà phê biển", category="cafe", time="10:30")],
		search_fn=lambda q, city, cat, anchor: [cafe],
		price_fn=lambda dest, items: {items[0][0]: (40_000, 65_000)},
	)
	assert err is None
	assert payload["labels"] == ["＋ Thêm Cà Phê Biển (ngày 3, 10:30)"]

	res = apply_edit_payload(it, req, payload, routing_factory=lambda: None)
	assert res.ok is True
	d3 = res.itinerary.days[2].activities
	assert len(d3) == 2
	assert d3[1].place_id == "p-cf"
	assert d3[1].is_meal is False
	assert (d3[1].price_min, d3[1].price_max) == (40_000, 65_000)


def test_replan_day_with_stub_planner_and_single_day_llm():
	req, it = _sample_trip()
	new_d3 = ItineraryDay(
		day_number=3,
		title="Bãi Sau thư giãn",
		activities=[
			ItineraryActivity(3, "Ăn sáng phở", start_time=time(8, 0), is_meal=True, price_min=45_000, price_max=60_000),
			ItineraryActivity(3, "Cà phê view biển", start_time=time(10, 0), category="cafe", price_min=50_000, price_max=80_000),
		],
	)
	payload, err = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="replan_day", day=3, instruction="nhẹ nhàng hơn")],
		replan_fn=lambda day_num, instr, r, snap: deepcopy(new_d3),
	)
	assert err is None
	assert payload["labels"] == ["⟳ Làm lại ngày 3 (nhẹ nhàng hơn): Bãi Sau thư giãn"]
	assert len(payload["ops"][0]["preview_stops"]) == 2

	res = apply_edit_payload(it, req, payload, routing_factory=lambda: None)
	assert res.ok is True
	assert res.itinerary.days[0] == it.days[0]
	assert res.itinerary.days[1] == it.days[1]
	assert res.itinerary.days[2].title == "Bãi Sau thư giãn"
	assert (res.itinerary.days[2].activities[0].price_min, res.itinerary.days[2].activities[0].price_max) == (45_000, 60_000)

	# Direct replan_single_day uses planner schema/prompt and excludes other days' stops.
	store = InMemoryPlacesStore()
	store.upsert([
		_place("p-bd", "Bạch Dinh", "sight", 10.348, 107.071),
		_place("p-hm", "Hồ Mây Park", "sight", 10.359, 107.071),
		_place("p-new", "Đồi Con Heo", "sight", 10.330, 107.082),
		_place("p-food", "Quán Bánh Tiêu", "food", 10.332, 107.080),
	])
	captured = []

	class ScriptedPlanner:
		used_fallback = False

		def run(self, prompt, schema, *, step, deadline, description="", instructions=()):
			captured.append((prompt, schema, step, instructions))
			return PlanDraft(days=[
				PlannedDay(
					day=3,
					title="Dạo nhẹ Bãi Sau",
					activities=[
						PlannedActivity(time="08:00", kind="breakfast", title="Ăn sáng bánh tiêu", place_ref="P2", price_min=20_000, price_max=30_000),
						PlannedActivity(time="10:00", kind="visit", title="Ngắm cảnh Đồi Con Heo", place_ref="P1", price_min=0, price_max=0),
					],
				)
			])

	replanned = replan_single_day(
		3,
		"nhẹ nhàng hơn",
		req,
		it,
		llm=ScriptedPlanner(),
		places_store=store,
		maps=None,
		config=Settings(llm_plan_timeout=60),
	)
	assert captured[0][1] is PlanDraft
	assert "nhẹ nhàng" in captured[0][0]
	assert "Hồ Mây Park" in captured[0][0]  # mentioned as excluded other-day stop
	assert replanned.day_number == 3
	assert any(a.price_min == 0 and a.price_max == 0 for a in replanned.activities)


def test_all_or_nothing_on_failure_and_multi_op_same_day():
	req, it = _sample_trip()
	# Second op fails -> first op is NOT applied, error names the failing change.
	res_fail = apply_edit_ops(
		it,
		req,
		[
			TripEditOp(op="remove", day=1, index=1, place_name="Hồ Mây"),
			TripEditOp(op="remove", day=1, place_name="Điểm Không Tồn Tại"),
		],
		routing_factory=lambda: None,
	)
	assert res_fail.ok is False
	assert res_fail.itinerary is None
	assert "Điểm Không Tồn Tại" in res_fail.error
	assert len(it.days[0].activities) == 3

	# Multi-op on same day referencing original indices resolves both cleanly.
	res_ok = apply_edit_ops(
		it,
		req,
		[
			TripEditOp(op="remove", day=1, index=1, place_name="Hồ Mây"),
			TripEditOp(op="retime", day=1, index=2, place_name="Lẩu cá đuối", time="19:00"),
		],
		routing_factory=lambda: None,
	)
	assert res_ok.ok is True
	d1 = res_ok.itinerary.days[0].activities
	assert [a.title for a in d1] == ["Ăn sáng Bánh khọt", "Ăn tối Lẩu cá đuối"]
	assert d1[1].start_time == time(19, 0)


def test_apply_edit_payload_idempotent_and_stale_guard():
	req, it = _sample_trip()
	payload, err = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="remove", day=1, index=1, place_name="Hồ Mây")],
	)
	assert err is None
	handled: set[str] = set()

	first = apply_edit_payload(it, req, payload, handled_edit_ids=handled)
	assert first.ok is True
	assert payload["applied"] is True
	assert payload["status"] == "applied"

	second = apply_edit_payload(it, req, payload, handled_edit_ids=handled)
	assert second.ok is False and second.skipped is True

	# Even a copied pending payload with the same edit_id is ignored by handled_edit_ids.
	dup = deepcopy(payload)
	dup["applied"] = False
	dup["status"] = "pending"
	third = apply_edit_payload(it, req, dup, handled_edit_ids=handled)
	assert third.ok is False and third.skipped is True

	# Stale preview guard: day changed since preview -> refuses to edit wrong stop.
	stale_payload, _ = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="remove", day=1, index=1, place_name="Hồ Mây")],
	)
	it.days[0].activities.pop(1)
	stale_res = apply_edit_payload(it, req, stale_payload)
	assert stale_res.ok is False
	assert "Hồ Mây Park" in stale_res.error


def test_chat_panel_preview_apply_undo_and_dismiss(monkeypatch):
	from streamlit.testing.v1 import AppTest
	from travel_agent.ui import streamlit_app

	app_path = str(Path(__file__).resolve().parent.parent / "app.py")
	req, it = _sample_trip()
	store = InMemoryTripStore()
	trip_id = store.create(req, it)

	payload, err = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="remove", day=1, index=1, place_name="Hồ Mây")],
	)
	assert err is None
	msg_id = store.add_message(trip_id, "assistant", "Đề xuất chỉnh sửa:", payload=payload)

	monkeypatch.setattr(streamlit_app, "_trip_store", lambda: store)
	monkeypatch.setattr(streamlit_app, "_render_sidebar", lambda: (Settings(), None, False))

	at = AppTest.from_file(app_path, default_timeout=30)
	at.query_params["trip"] = trip_id
	at.run()
	assert not at.exception
	assert len(at.session_state["itinerary"].days[0].activities) == 3

	apply_btn = next(b for b in at.button if b.key.endswith("_apply"))
	apply_btn.click().run()
	assert not at.exception
	assert len(at.session_state["itinerary"].days[0].activities) == 2
	assert at.session_state["undo_snapshot"] is not None
	assert store.list_messages(trip_id)[0].payload["status"] == "applied"
	_, saved = store.get(trip_id)
	assert len(saved.days[0].activities) == 2

	# Undo restores the entire edit and saves back to trip_store.
	undo_btn = next(b for b in at.button if b.key == "undo_trip_btn")
	undo_btn.click().run()
	assert not at.exception
	assert len(at.session_state["itinerary"].days[0].activities) == 3
	_, restored = store.get(trip_id)
	assert len(restored.days[0].activities) == 3
	assert any(b.label == "✓ Đã áp dụng" and b.disabled for b in at.button)

	# Dismiss ("Bỏ qua") marks dismissed without changing the itinerary.
	payload2, _ = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="retime", day=2, index=2, place_name="Ăn trưa", time="12:30")],
	)
	msg_id2 = store.add_message(trip_id, "assistant", "Đề xuất đổi giờ:", payload=payload2)
	at.session_state["messages"].append({
		"id": msg_id2,
		"role": "assistant",
		"content": "Đề xuất đổi giờ:",
		"payload": payload2,
	})
	at.run()
	skip_btn = next(b for b in at.button if b.key.endswith("_skip"))
	skip_btn.click().run()
	assert not at.exception
	assert at.session_state["itinerary"].days[1].activities[2].start_time == time(12, 0)
	msgs = {m.id: m for m in store.list_messages(trip_id)}
	assert msgs[msg_id2].payload["status"] == "dismissed"
	assert msg_id in msgs
	assert any(m.content == "Đã áp dụng 1 thay đổi." for m in msgs.values())


def test_preview_to_apply_with_index_none_and_off_by_one():
	req, it = _sample_trip()
	cafe = _place("p-cf", "Cà Phê Sáng", "cafe", 10.346, 107.078)
	ops = [
		TripEditOp(op="remove", day=1, index=None, place_name="Hồ Mây"),
		TripEditOp(op="move", day=1, index=0, place_name="Lẩu cá đuối", to_day=3, time="19:00"),
		TripEditOp(op="retime", day=2, index=None, place_name="Ăn trưa", time="12:30"),
		TripEditOp(op="replace", day=3, index=None, place_name="Bạch Dinh", query="cà phê sáng", category="cafe"),
	]
	payload, err = prepare_edit_preview(
		it,
		req,
		ops,
		search_fn=lambda q, city, cat, anchor: [cafe],
		price_fn=lambda dest, items: {items[0][0]: (35_000, 55_000)},
	)
	assert err is None
	assert [op["index"] for op in payload["ops"]] == [1, 2, 2, 0]

	res = apply_edit_payload(it, req, payload, routing_factory=lambda: None)
	assert res.ok is True
	assert [a.title for a in res.itinerary.days[0].activities] == ["Ăn sáng Bánh khọt"]
	assert res.itinerary.days[1].activities[2].start_time == time(12, 30)
	d3 = res.itinerary.days[2].activities
	assert [a.title for a in d3] == ["Cà phê Cà Phê Sáng", "Ăn tối Lẩu cá đuối"]


def test_retime_tight_earlier_stop_does_not_cascade_into_retimed_stop():
	from travel_agent.services.route_optimizer import apply_timing_check

	# [0] 08:00 A (45m stay + 15m leg -> 09:00), [1] 08:30 B is tight!
	# If B were pushed to 09:00, it would cascade to 09:00 + 45m + 15m = 10:00 and push C (09:35).
	day = ItineraryDay(
		day_number=1,
		activities=[
			ItineraryActivity(1, "A", start_time=time(8, 0)),
			ItineraryActivity(1, "B", start_time=time(8, 30)),
			ItineraryActivity(1, "C", start_time=time(9, 35)),
			ItineraryActivity(1, "D", start_time=time(10, 0)),
		],
		legs=[Leg(15, 3.0), Leg(15, 3.0), Leg(15, 3.0)],
	)
	warnings = apply_timing_check(day, start_index=2)
	assert [a.start_time for a in day.activities] == [
		time(8, 0),
		time(8, 30),
		time(9, 35),
		time(10, 35),
	]
	assert not any("“B”" in w or "“C”" in w for w in warnings)
	assert any("“D”" in w and "10:35" in w for w in warnings)

	# Full apply_edit_ops flow with routing matrix returning 15m legs:
	# tight [1] 08:30 must not cascade into retimed [2] 09:35, and [3] 10:00 is pushed to 10:35.
	req, it = _sample_trip()
	it.days[1].activities[3].start_time = time(10, 0)
	res = apply_edit_ops(
		it,
		req,
		[TripEditOp(op="retime", day=2, index=2, place_name="Ăn trưa", time="09:35")],
		routing_factory=lambda: _FakeRouting(15),
	)
	assert res.ok is True
	d2 = res.itinerary.days[1]
	assert [a.start_time for a in d2.activities] == [
		time(8, 0),
		time(8, 30),
		time(9, 35),
		time(10, 35),
	]
	assert not any("Mũi Nghinh Phong" in w for w in d2.warnings)
	assert not any("ăn trưa" in w.lower() for w in d2.warnings)
	assert any("Bãi Sau" in w and "10:35" in w for w in d2.warnings)


def test_routing_exception_clears_stale_route_fields_on_structural_edit():
	from travel_agent.models.itinerary import RouteSuggestion

	req, it = _sample_trip()
	it.days[1].duration_matrix = [[0.0] * 4 for _ in range(4)]
	it.days[1].distance_matrix = [[0.0] * 4 for _ in range(4)]
	it.days[1].suggestion = RouteSuggestion(order=[0, 2, 1, 3], saved_minutes=15)
	it.days[1].warnings = ["cảnh báo cũ"]

	class BrokenRouting:
		def geocode(self, *a, **k):
			return None

		def matrix(self, *a, **k):
			raise RuntimeError("ORS exploded")

	res = apply_edit_ops(
		it,
		req,
		[TripEditOp(op="remove", day=2, index=0, place_name="Tượng Chúa Kitô")],
		routing_factory=lambda: BrokenRouting(),
	)
	assert res.ok is True
	assert res.routing_failed is True
	d2 = res.itinerary.days[1]
	assert d2.legs == []
	assert d2.duration_matrix is None
	assert d2.distance_matrix is None
	assert d2.suggestion is None
	assert d2.warnings == []


def test_replace_meal_with_cafe_or_sight_clears_meal_flag_and_title():
	req, it = _sample_trip()
	cafe = _place("p-cf", "Highlands Bãi Trước", "cafe", 10.347, 107.080)
	payload_cafe, err_cafe = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="replace", day=1, index=2, place_name="Lẩu cá đuối", query="highlands", category="cafe")],
		search_fn=lambda q, city, cat, anchor: [cafe],
	)
	assert err_cafe is None
	res_cafe = apply_edit_payload(it, req, payload_cafe, routing_factory=lambda: None)
	assert res_cafe.ok is True
	replaced_cafe = res_cafe.itinerary.days[0].activities[2]
	assert replaced_cafe.title == "Cà phê Highlands Bãi Trước"
	assert replaced_cafe.is_meal is False

	sight = _place("p-sg", "Công Viên Bãi Trước", "sight", 10.347, 107.080)
	payload_sight, err_sight = prepare_edit_preview(
		it,
		req,
		[TripEditOp(op="replace", day=1, index=2, place_name="Lẩu cá đuối", query="công viên", category="sight")],
		search_fn=lambda q, city, cat, anchor: [sight],
	)
	assert err_sight is None
	res_sight = apply_edit_payload(it, req, payload_sight, routing_factory=lambda: None)
	assert res_sight.ok is True
	replaced_sight = res_sight.itinerary.days[0].activities[2]
	assert replaced_sight.title == "Tham quan Công Viên Bãi Trước"
	assert replaced_sight.is_meal is False
