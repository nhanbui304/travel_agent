from datetime import date, time

import pytest

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.services.plan_edit import EditContext, EditError, apply_edit
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_late import catch_up, late_op

WEEK = ["thứ hai", "thứ ba", "thứ tư", "thứ năm", "thứ sáu", "thứ bảy", "chủ nhật"]


class LineRouting:
	def matrix(self, coords, transport):
		size = [[abs(a[1] - b[1]) * 1000 * 60 for b in coords] for a in coords]
		return size, size


def context(hours=None):
	return EditContext(TravelTimes(LineRouting()), "motorbike", (time(7, 30), time(12, 0), time(18, 30)), hours or {})


def stop(stop_id, start, end, x=0, **extra):
	"""One unit of x is one minute of travel."""
	extra = {"category": "sight", "title": stop_id, "lat": 10.0, "lon": 100 + x / 1000, **extra}
	return ItineraryActivity(
		day_number=1, id=stop_id, start_time=time.fromisoformat(start), end_time=time.fromisoformat(end), **extra
	)


def meal(stop_id, start, end, label, **extra):
	return stop(stop_id, start, end, is_meal=True, **{"category": "food", "title": f"{label} tại {stop_id}", **extra})


def trip(*days):
	return Itinerary(
		start_date=date(2026, 12, 21),  # a Monday
		days=[ItineraryDay(day_number=i + 1, title=f"Ngày số {i + 1}", activities=list(stops)) for i, stops in enumerate(days)],
	)


def times(found):
	return [(s.id, s.start_time.strftime("%H:%M"), s.stay_minutes) for s in found.stops]


def full_day(**extra):
	"""No minute to spare from 07:00 until the zoo, which closes at 17:00."""
	return [
		stop("hill", "07:00", "08:30", reviews=5000, **extra.get("hill", {})),
		stop("park", "08:30", "10:00", reviews=20, **extra.get("park", {})),
		stop("lake", "10:00", "12:00", reviews=3000, **extra.get("lake", {})),
		meal("com", "12:00", "13:00", "Ăn trưa"),
		stop("zoo", "13:00", "16:30", place_id="zoo", reviews=9000, **extra.get("zoo", {})),
	]


ZOO = {"zoo": {day: "08:00–17:00" for day in WEEK}}


def test_stays_get_shorter_until_the_day_is_back_on_its_plan():
	it = trip([stop("a", "07:00", "08:30"), stop("b", "08:30", "10:00"), stop("c", "10:00", "11:00")])
	found = catch_up(it, 1, "a", time(8, 0), context())
	# Never below two thirds of what was planned.
	assert times(found) == [("a", "08:00", 60), ("b", "09:00", 60), ("c", "10:00", 60)]
	assert found.dropped == [] and found.problems == []


def test_spare_time_is_used_before_any_stay_is_cut():
	it = trip([stop("a", "07:00", "08:00"), stop("b", "10:00", "11:00", 30)])
	assert times(catch_up(it, 1, "a", time(8, 0), context())) == [("a", "08:00", 60), ("b", "10:00", 60)]


def test_what_is_behind_us_stays_as_it_was():
	it = trip([stop("a", "07:00", "08:00"), stop("b", "08:00", "09:00"), stop("c", "09:00", "10:00")])
	assert [s.id for s in catch_up(it, 1, "b", time(8, 30), context()).stops] == ["b", "c"]


def test_the_least_known_place_is_dropped_when_there_is_no_time_for_all():
	found = catch_up(trip(full_day()), 1, "hill", time(10, 30), context(ZOO))
	assert [d.id for d in found.dropped] == ["park"]
	assert found.problems == []
	zoo = found.stops[-1]
	assert zoo.id == "zoo" and zoo.start_time <= time(14, 0)


def test_a_place_that_must_be_seen_is_never_dropped():
	for marked, asked in [({"park": {"must": True}}, ()), ({}, ("park",))]:
		found = catch_up(trip(full_day(**marked)), 1, "hill", time(10, 30), context(ZOO), must=frozenset(asked))
		assert "park" not in [d.id for d in found.dropped]
		assert found.dropped


def test_booked_and_locked_stops_keep_their_time():
	stops = [stop("a", "07:00", "09:00"), stop("b", "09:00", "11:00"), stop("tour", "11:00", "13:00")]
	for keep, locked in [(frozenset({"tour"}), False), (frozenset(), True)]:
		stops[-1].locked = locked
		found = catch_up(trip(stops), 1, "a", time(9, 0), context(), keep=keep)
		assert ("tour", "11:00", 120) in times(found)
		assert [d.id for d in found.dropped] in (["a"], ["b"]) and found.problems == []


def test_says_what_cannot_be_reached_in_time():
	it = trip([stop("a", "07:00", "08:00", must=True), stop("tour", "08:00", "10:00", 10, locked=True)])
	found = catch_up(it, 1, "a", time(9, 0), context())
	assert found.dropped == []
	assert len(found.problems) == 1 and "tour lúc 08:00" in found.problems[0]


def test_a_meal_is_not_dropped_and_stays_near_its_hour():
	it = trip([stop("a", "09:00", "10:30"), stop("b", "10:30", "12:00"), meal("com", "12:00", "13:00", "Ăn trưa")])
	found = catch_up(it, 1, "a", time(12, 0), context())
	assert "com" not in [d.id for d in found.dropped]
	assert dict((i, s) for i, s, _ in times(found))["com"] <= "13:30"


def test_a_sight_is_not_left_for_the_dark():
	it = trip([stop("a", "15:00", "16:30", reviews=9), stop("view", "16:30", "17:30", reviews=900)])
	found = catch_up(it, 1, "a", time(17, 0), context())
	assert [d.id for d in found.dropped] == ["a"]


def test_a_dropped_place_goes_to_the_later_day_where_it_fits():
	tomorrow = [stop("far", "08:00", "09:00", 90), stop("near", "10:00", "11:00", 1), meal("pho", "12:30", "13:30", "Ăn trưa")]
	found = catch_up(trip(full_day(), tomorrow), 1, "hill", time(10, 30), context(ZOO))
	(park,) = found.dropped
	assert park.day == 2 and park.index is not None and park.start_time is not None


def test_without_room_it_goes_to_the_other_places():
	assert catch_up(trip(full_day()), 1, "hill", time(10, 30), context(ZOO)).dropped[0].day is None


def test_applying_it_gives_exactly_what_was_shown():
	tomorrow = [stop("near", "10:00", "11:00", 1), meal("pho", "12:30", "13:30", "Ăn trưa")]
	for days in [(full_day(),), (full_day(), tomorrow)]:
		it = trip(*days)
		found = catch_up(it, 1, "hill", time(10, 30), context(ZOO))
		result = apply_edit(it, late_op(1, found), context(ZOO))
		after = result.itinerary
		assert [(s.id, s.start_time) for s in after.days[0].activities] == [(s.id, s.start_time) for s in found.stops]
		if len(days) == 1:
			assert [option.name for option in after.options] == ["park"]
		else:
			moved = next(s for s in after.days[1].activities if s.id == "park")
			assert moved.day_number == 2 and moved.start_time == found.dropped[0].start_time
			assert after.options == []
	# The trip that was sent is not touched.
	assert [s.id for s in it.days[0].activities][1] == "park"


def test_an_old_proposal_does_not_fit_a_changed_day():
	it = trip(full_day())
	op = late_op(1, catch_up(it, 1, "hill", time(10, 30), context(ZOO)))
	it.days[0].activities.append(stop("new", "19:00", "20:00"))
	with pytest.raises(EditError, match="Đang trễ"):
		apply_edit(it, op, context(ZOO))


def test_only_a_late_hour_counts():
	it = trip(full_day())
	for start in (time(6, 30), time(7, 0)):
		with pytest.raises(EditError, match="chưa trễ"):
			catch_up(it, 1, "hill", start, context())
	with pytest.raises(EditError):
		catch_up(it, 1, "nowhere", time(9, 0), context())


def test_a_late_breakfast_is_only_a_problem_when_lunch_is_next():
	it = trip([meal("banh", "07:30", "08:15", "Ăn sáng"), stop("a", "09:00", "10:00"), meal("com", "12:00", "13:00", "Ăn trưa")])
	assert catch_up(it, 1, "banh", time(9, 30), context()).problems == []
	(text,) = catch_up(it, 1, "banh", time(10, 45), context()).problems
	assert "sát bữa trưa" in text and "chọn điểm kế tiếp" in text


def test_a_dropped_place_does_not_push_breakfast_or_the_flight_home():
	tomorrow = [meal("banh", "07:30", "08:15", "Ăn sáng"), stop("near", "09:00", "10:00", 1)]
	it = trip(full_day(), tomorrow)
	(park,) = catch_up(it, 1, "hill", time(10, 30), context(ZOO)).dropped
	assert park.day == 2 and park.index >= 1
	# Off to the airport at noon, there is no time for it.
	(park,) = catch_up(it, 1, "hill", time(10, 30), context(ZOO), last_minute=10 * 60).dropped
	assert park.day is None
	(park,) = catch_up(it, 1, "hill", time(10, 30), context(ZOO), last_minute=13 * 60).dropped
	assert park.day == 2
