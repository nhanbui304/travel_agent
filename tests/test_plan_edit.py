from datetime import date, time

import pytest

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.place import Place
from travel_agent.services.opening_hours import open_ranges
from travel_agent.services.plan_edit import EditContext, EditError, apply_edit, arrange_day, check_days
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_codec import itinerary_from_dict, itinerary_to_dict

WEEK = ["thứ hai", "thứ ba", "thứ tư", "thứ năm", "thứ sáu", "thứ bảy", "chủ nhật"]


def stop(stop_id, start, x=0, **extra):
	"""Stops sit on a line; one unit of x is one minute of travel."""
	return ItineraryActivity(
		day_number=1, id=stop_id, title=stop_id, start_time=time.fromisoformat(start) if start else None,
		lat=10.0, lon=100 + x / 1000, **extra,
	)


class LineRouting:
	calls = 0

	def matrix(self, coords, transport):
		type(self).calls += 1
		size = [[abs(a[1] - b[1]) * 1000 * 60 for b in coords] for a in coords]
		return size, size


class DownRouting:
	def matrix(self, coords, transport):
		return None


def context(routing=None, hours=None):
	return EditContext(
		travel=TravelTimes(routing or LineRouting()),
		transport="motorbike",
		meal_times=(time(7, 30), time(12, 0), time(18, 30)),
		hours=hours or {},
	)


def trip(*days):
	return Itinerary(
		start_date=date(2026, 12, 21),  # a Monday
		days=[ItineraryDay(day_number=i + 1, activities=list(stops)) for i, stops in enumerate(days)],
	)


def times(result, day=0):
	return [(a.id, a.start_time.strftime("%H:%M")) for a in result.itinerary.days[day].activities]


def move(stop_id, day, index):
	return {"type": "move", "id": stop_id, "day": day, "index": index}


# --- times


def test_moved_stop_starts_after_the_one_before_and_later_ones_do_not_move_earlier():
	it = trip([stop("a", "08:00"), stop("b", "09:00", 10), stop("c", "10:30", 20), stop("d", "14:00", 30)])
	result = apply_edit(it, move("b", 1, 2), context())
	# c ends 11:15, 10 minutes to b. c keeps 10:30 although b left.
	assert times(result) == [("a", "08:00"), ("c", "10:30"), ("b", "11:25"), ("d", "14:00")]


def test_later_stops_are_pushed_only_when_they_overlap():
	it = trip([stop("a", "08:00"), stop("b", "09:00", 10), stop("c", "15:00", 20), stop("x", "18:00", 5)])
	result = apply_edit(it, move("x", 1, 1), context())
	assert times(result) == [("a", "08:00"), ("x", "08:50"), ("b", "09:40"), ("c", "15:00")]


def test_stop_dropped_first_takes_the_start_of_the_day():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 10)])
	assert times(apply_edit(it, move("b", 1, 0), context())) == [("b", "08:00"), ("a", "08:55")]


def test_locked_stop_never_moves_and_conflict_is_reported():
	it = trip([stop("a", "08:00"), stop("b", "09:00", 10, locked=True), stop("x", "18:00", 5)])
	result = apply_edit(it, move("x", 1, 1), context())
	assert dict(times(result))["b"] == "09:00"
	assert result.advice.verdict == "bad"
	assert any("Không kịp tới b lúc 09:00" in reason for reason in result.advice.reasons)


def test_moving_to_another_day_and_to_an_empty_day():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 10)], [])
	result = apply_edit(it, move("b", 2, 0), context())
	assert times(result, 0) == [("a", "08:00")]
	assert times(result, 1) == [("b", "10:00")]
	assert result.itinerary.days[1].activities[0].day_number == 2


def test_meal_keeps_its_time_when_the_slot_allows():
	it = trip([stop("a", "15:00")], [stop("ăn tối", "18:30", 5, is_meal=True)])
	assert times(apply_edit(it, move("ăn tối", 1, 1), context())) == [("a", "15:00"), ("ăn tối", "18:30")]


def test_stay_is_kept_when_a_stop_is_pushed():
	it = trip([stop("a", "08:00"), stop("b", "09:00", 10, end_time=time(11, 0)), stop("x", "18:00", 5)])
	b = apply_edit(it, move("x", 1, 1), context()).itinerary.days[0].activities[2]
	assert (b.start_time, b.end_time) == (time(9, 40), time(11, 40))


def test_changing_the_time_keeps_it_and_pushes_the_rest():
	it = trip([stop("a", "08:00"), stop("b", "09:00", 10)])
	result = apply_edit(it, {"type": "update", "id": "a", "start_time": "08:40"}, context())
	assert times(result) == [("a", "08:40"), ("b", "09:35")]


def test_changing_the_stay_pushes_the_rest():
	it = trip([stop("a", "08:00"), stop("b", "09:00", 10)])
	result = apply_edit(it, {"type": "update", "id": "a", "stay_minutes": 90}, context())
	assert result.itinerary.days[0].activities[0].end_time == time(9, 30)
	assert times(result)[1] == ("b", "09:40")


def test_near_midnight_does_not_crash():
	it = trip([stop("x", "08:00", 90), stop("a", "22:00")])
	result = apply_edit(it, move("x", 1, 1), context())
	assert result.advice.verdict == "bad"
	assert any("kết thúc" in reason for reason in result.advice.reasons)


# --- advice


def test_shorter_route_is_good():
	it = trip([stop("a", "08:00"), stop("far", "10:00", 40), stop("near", "14:00", 5)])
	advice = apply_edit(it, move("near", 1, 1), context()).advice
	assert advice.verdict == "good"
	assert "Bớt 35 phút di chuyển (còn 40 phút)" in advice.reasons


def test_small_change_is_ok_and_exact_limits():
	base = [stop("a", "08:00"), stop("b", "10:00", 10), stop("c", "14:00", 12)]
	assert apply_edit(trip(base), move("c", 1, 1), context()).advice.verdict == "ok"  # 12 -> 14 minutes
	limit = trip([stop("a", "08:00"), stop("b", "10:00", 10)], [stop("x", "12:30", 25)])
	assert apply_edit(limit, move("x", 1, 2), context()).advice.verdict == "bad"  # exactly +15


def test_bad_move_suggests_the_best_place_in_that_day():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 40), stop("c", "14:00", 41)], [stop("x", "09:00", 1)])
	result = apply_edit(it, move("x", 1, 3), context())
	assert result.advice.verdict == "bad"
	assert (result.advice.suggestion.day, result.advice.suggestion.index) == (1, 1)


def test_old_place_being_best_is_said_instead_of_suggested():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 1), stop("Ăn trưa tại C", "12:00", 2, is_meal=True), stop("d", "15:00", 3)])
	advice = apply_edit(it, move("Ăn trưa tại C", 1, 0), context()).advice
	assert advice.verdict == "bad"
	assert advice.suggestion is None
	assert "Trong ngày này, chỗ cũ là hợp nhất" in advice.reasons


def test_closed_place_is_bad_and_unknown_hours_are_said():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 1, place_id="p"), stop("c", "18:00", 2)])
	hours = {"p": {name: "07:30–11:00, 13:30–17:00" for name in WEEK}}
	advice = apply_edit(it, move("b", 1, 2), context(hours=hours)).advice
	assert advice.verdict == "bad"
	assert any("b đóng cửa" in reason for reason in advice.reasons)
	advice = apply_edit(it, move("b", 1, 2), context()).advice
	assert "Chưa rõ giờ mở cửa của b" in advice.reasons


def test_meal_far_from_its_hour_is_bad():
	it = trip([stop("a", "08:00"), stop("b", "09:00", 1), stop("Ăn trưa tại C", "12:00", 2, is_meal=True)])
	advice = apply_edit(it, move("Ăn trưa tại C", 1, 0), context()).advice
	assert advice.verdict == "bad"
	assert any("Ăn trưa" in reason and "08:00" in reason for reason in advice.reasons)


def test_problem_that_was_there_before_is_not_blamed_on_the_edit():
	it = trip([stop("a", "08:00"), stop("b", "08:10", 10, locked=True), stop("c", "11:00", 20), stop("d", "14:00", 30)])
	advice = apply_edit(it, move("d", 1, 2), context()).advice
	assert not any("b" in reason and "Không kịp" in reason for reason in advice.reasons)


def test_notes_and_lock_get_no_verdict():
	it = trip([stop("a", "08:00")])
	result = apply_edit(it, {"type": "update", "id": "a", "note": "Mang áo", "locked": True}, context())
	assert result.advice is None
	saved = itinerary_from_dict(itinerary_to_dict(result.itinerary)).days[0].activities[0]
	assert (saved.id, saved.note, saved.locked) == ("a", "Mang áo", True)


def test_estimated_travel_is_labelled():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 100), stop("c", "14:00", 5)])
	advice = apply_edit(it, move("c", 1, 1), context(DownRouting())).advice
	assert any("ước lượng" in reason for reason in advice.reasons)


# --- adding, replacing, removing


PLACE = Place(place_id="p1", name="Hải đăng", category="sight", city="Vũng Tàu", lat=10.0, lon=100.005, rating=4.5)


def test_add_from_catalog_and_custom():
	it = trip([stop("a", "08:00")])
	result = apply_edit(it, {"type": "add", "day": 1, "index": 1, "place": PLACE}, context())
	added = result.itinerary.days[0].activities[1]
	assert (added.title, added.place_id, added.start_time) == ("Hải đăng", "p1", time(8, 50))
	assert added.id and added.id != "a"
	web = {"title": "Cô Mai", "category": "food", "address": "54 Hoa Sứ, Tuy Hòa"}
	added = apply_edit(it, {"type": "add", "day": 1, "index": 1, **web}, context()).itinerary.days[0].activities[1]
	assert (added.title, added.category, added.note, added.lat) == ("Cô Mai", "food", "54 Hoa Sứ, Tuy Hòa.", None)
	result = apply_edit(it, {"type": "add", "day": 1, "index": 1, "title": "Nhà bạn", "start_time": "15:00"}, context())
	assert times(result)[1][1] == "15:00"


def add_anywhere(it, x, category="sight", **changes):
	place = Place(place_id="p1", name="N", category=category, city="Vũng Tàu", lat=10.0, lon=100 + x / 1000, **changes)
	result = apply_edit(it, {"type": "add", "day": 1, "place": place}, context())
	return [a.title for a in result.itinerary.days[0].activities], result


def test_add_without_an_index_goes_where_it_fits():
	day = [stop("sáng", "07:30", 0, is_meal=True), stop("a", "09:00", 10), stop("b", "14:00", 40), stop("tối", "18:30", 0, is_meal=True)]
	order, result = add_anywhere(trip(day), 41)
	# On the way, and not after dinner in the dark. No hint to put it elsewhere.
	assert order in (["sáng", "a", "N", "b", "tối"], ["sáng", "a", "b", "N", "tối"])
	assert dict(times(result))["tối"] == "18:30"
	assert result.advice.suggestion is None


def test_add_without_an_index_does_not_push_meals_or_visit_closed_places():
	# Shortest would be next to lunch, but then lunch would be late.
	day = [stop("a", "11:00", 0), stop("trưa", "12:00", 5, is_meal=True), stop("b", "15:00", 6)]
	order, result = add_anywhere(trip(day), 4)
	assert dict(times(result))["trưa"] == "12:00"
	closed_early = {name: "15:00–17:00" for name in WEEK}
	order, _ = add_anywhere(trip([stop("a", "08:00", 0), stop("b", "14:30", 1)]), 0, hours=closed_early)
	assert order == ["a", "b", "N"]


def test_add_without_an_index_to_an_empty_day_or_unknown_locations():
	assert add_anywhere(trip([]), 3)[0] == ["N"]
	far = [ItineraryActivity(1, "a", id="a", start_time=time(9)), ItineraryActivity(1, "b", id="b", start_time=time(10))]
	assert add_anywhere(trip(far), 3)[0] == ["a", "b", "N"]


def test_check_days_reports_closed_places_and_keeps_the_times():
	it = trip([stop("Dinh", "19:00", 0, place_id="p"), stop("Quán", "23:00", 1, is_meal=True)], [])
	it.days[0].warnings = ["Đã lùi giờ"]
	check_days(it, {"p": {name: "08:00–17:00" for name in WEEK}})
	first, *more = it.days[0].warnings
	assert first == "Đã lùi giờ" and len(more) == 2
	assert "Dinh đóng cửa lúc 19:00" in more[0] and "khá muộn" in more[1]
	assert [a.start_time for a in it.days[0].activities] == [time(19), time(23)] and it.days[1].warnings == []


def test_replace_keeps_slot_and_note():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 9, note="n", price_min=5000, thumbnail="t")])
	b = apply_edit(it, {"type": "replace", "id": "b", "place": PLACE}, context()).itinerary.days[0].activities[1]
	assert (b.id, b.place_id, b.start_time, b.note) == ("b", "p1", time(10, 0), "n")
	assert (b.price_min, b.thumbnail) == (None, None)


def test_remove_drops_the_stop_and_its_legs():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 10), stop("c", "14:00", 20)])
	day = apply_edit(it, {"type": "remove", "id": "b"}, context()).itinerary.days[0]
	assert [a.id for a in day.activities] == ["a", "c"]
	assert [leg.minutes for leg in day.legs] == [20]


def test_input_is_not_changed_and_bad_targets_are_rejected():
	it = trip([stop("a", "08:00"), stop("b", "10:00", 10)])
	before = itinerary_to_dict(it)
	apply_edit(it, move("b", 1, 0), context())
	assert itinerary_to_dict(it) == before
	for op in (move("zzz", 1, 0), move("a", 9, 0), {"type": "remove", "id": "zzz"}):
		with pytest.raises(EditError):
			apply_edit(it, op, context())
	assert [i for i, _ in times(apply_edit(it, move("a", 1, 99), context()))] == ["b", "a"]


def test_travel_times_are_reused():
	LineRouting.calls = 0
	ctx = context()
	it = trip([stop("a", "08:00"), stop("b", "10:00", 10), stop("c", "14:00", 20)])
	apply_edit(it, move("c", 1, 0), ctx)
	apply_edit(it, move("b", 1, 0), ctx)
	assert LineRouting.calls == 1


# --- opening hours


@pytest.mark.parametrize("text,expected", [
	("06:30–22:00", [(390, 1320)]),
	("07:30–11:00, 13:30–17:00", [(450, 660), (810, 1020)]),
	("08:00–17:00 (Lễ Giáng sinh có thể ảnh hưởng đến những giờ này)", [(480, 1020)]),
	("Mở cửa cả ngày", [(0, 1440)]),
	("Đóng cửa", []),
	("17:00–02:00", [(1020, 1560)]),
	("gọi để hỏi", None),
])
def test_open_ranges(text, expected):
	assert open_ranges({"thứ hai": text}, 0) == expected


def test_open_ranges_without_data():
	assert open_ranges(None, 0) is None
	assert open_ranges({"thứ ba": "Đóng cửa"}, 0) is None
	assert open_ranges({"monday": "Đóng cửa"}, 0) == []


# --- arranging a day


def zigzag(**extra):
	return trip([stop("a", "08:00"), stop("b", "09:30", 40), stop("c", "11:00", 10), stop("d", "13:00", 50, **extra)])


def test_arranging_finds_the_shortest_order_and_keeps_the_start_times():
	found = arrange_day(zigzag(), 1, context())
	assert found.order == ["a", "c", "b", "d"] and found.saved_minutes == 60 and found.total_minutes == 50
	assert [s.start_time.strftime("%H:%M") for s in found.stops] == ["08:00", "09:30", "11:00", "13:00"]


@pytest.mark.parametrize("extra", [{"locked": True}, {"is_meal": True}])
def test_locked_stops_and_meals_stay_where_they_are(extra):
	it = trip([stop("a", "08:00"), stop("b", "10:00", 40, **extra), stop("c", "12:00", 10), stop("d", "14:00", 50)])
	assert arrange_day(it, 1, context()).order == ["a", "b", "d", "c"]


def test_an_order_that_misses_opening_hours_is_not_offered():
	it = zigzag()
	it.days[0].activities[2].place_id = "c"
	late = {name: "10:45\u201318:00" for name in WEEK}
	found = arrange_day(it, 1, context(hours={"c": late}))
	assert found is None or found.order.index("c") >= 2


def test_a_day_with_many_stops_is_arranged_in_parts():
	it = trip([stop(f"s{i}", f"{6 + i // 2:02d}:{30 * (i % 2):02d}", (i * 7) % 20) for i in range(20)])
	found = arrange_day(it, 1, context())
	assert sorted(found.order) == sorted(a.id for a in it.days[0].activities)


def test_arranging_does_not_change_the_trip_itself():
	it = zigzag()
	arrange_day(it, 1, context())
	assert [a.id for a in it.days[0].activities] == ["a", "b", "c", "d"]


def test_a_price_of_zero_counts_only_when_the_traveller_typed_it():
	it = trip([stop("Bảo tàng", "08:00", price_min=0, price_max=0)])
	assert it.days[0].activities[0].price_max is None
	free = apply_edit(it, {"type": "update", "id": "Bảo tàng", "price_min": 0, "price_max": 0}, context()).itinerary
	assert free.days[0].activities[0].price_max == 0
	assert itinerary_from_dict(itinerary_to_dict(free)).days[0].activities[0].price_max == 0
	guess = {"type": "update", "id": "Bảo tàng", "price_min": 0, "price_max": 0, "price_guessed": True}
	assert apply_edit(it, guess, context()).itinerary.days[0].activities[0].price_max is None
