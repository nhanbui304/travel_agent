from datetime import date, time

import pytest

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.place import Place
from travel_agent.services.plan_builder import Candidate
from travel_agent.services.plan_edit import EditContext, EditError, apply_edit
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_order import arrange_trip, nearer_meals

WEEK = ["thứ hai", "thứ ba", "thứ tư", "thứ năm", "thứ sáu", "thứ bảy", "chủ nhật"]


class LineRouting:
	def matrix(self, coords, transport):
		size = [[abs(a[1] - b[1]) * 1000 * 60 for b in coords] for a in coords]
		return size, size


def context(hours=None):
	return EditContext(TravelTimes(LineRouting()), "motorbike", (time(7, 30), time(12, 0), time(18, 30)), hours or {})


def stop(stop_id, start, x=0, **extra):
	"""One unit of x is one minute of travel."""
	extra = {"category": "sight", "title": stop_id, "lat": 10.0, "lon": 100 + x / 1000, **extra}
	return ItineraryActivity(day_number=1, id=stop_id, start_time=time.fromisoformat(start), **extra)


def meal(stop_id, start, x, label, **extra):
	return stop(stop_id, start, x, is_meal=True, category="food", title=f"{label} tại {stop_id}", **extra)


def trip(*days):
	return Itinerary(
		start_date=date(2026, 12, 21),  # a Monday
		days=[ItineraryDay(day_number=i + 1, title=f"Ngày số {i + 1}", activities=list(stops)) for i, stops in enumerate(days)],
	)


def crossed(**extra):
	"""Two areas, 60 minutes apart, and each day goes to both."""
	return trip(
		[stop("a1", "08:00", 0), stop("b1", "10:00", 60, **extra), stop("a2", "14:00", 2), stop("b2", "16:00", 62)],
		[stop("b3", "08:00", 64), stop("a3", "10:00", 4), stop("b4", "14:00", 66), stop("a4", "16:00", 6)],
	)


def days_of(found):
	return [{s.id for s in day.activities} for day in found.itinerary.days]


def test_near_places_come_together_on_one_day():
	found = arrange_trip(crossed(), context())
	assert sorted(map(sorted, days_of(found))) == [["a1", "a2", "a3", "a4"], ["b1", "b2", "b3", "b4"]]
	assert found.total_minutes == 12 and found.saved_minutes == 360 - 12 and not found.estimated
	starts = [[s.start_time.strftime("%H:%M") for s in day.activities] for day in found.itinerary.days]
	assert starts == [["08:00", "10:00", "14:00", "16:00"]] * 2
	assert all(s.day_number == day.day_number for day in found.itinerary.days for s in day.activities)


def test_the_trip_itself_is_not_changed_and_the_answer_is_always_the_same():
	it = crossed()
	first, second = arrange_trip(it, context()), arrange_trip(it, context())
	assert [s.id for s in it.days[0].activities] == ["a1", "b1", "a2", "b2"]
	assert first.order == second.order


def test_a_day_that_got_other_places_is_named_after_them():
	found = arrange_trip(crossed(), context())
	for day in found.itinerary.days:
		assert day.title == f"{day.activities[0].title} và {day.activities[1].title}"


def test_a_trip_without_detours_is_left_alone():
	it = trip([stop("a", "08:00", 0), stop("b", "10:00", 5)], [stop("c", "08:00", 60), stop("d", "10:00", 65)])
	assert arrange_trip(it, context()) is None


@pytest.mark.parametrize(
	"extra", [{"locked": True}, {"title": "Ngắm hoàng hôn"}, {"title": "Nhận phòng khách sạn"}, {"title": "Dạo quanh khu vực vườn thú"}, {"lat": None, "lon": None}]
)
def test_what_belongs_to_its_hour_stays_there(extra):
	found = arrange_trip(crossed(**extra), context())
	assert found.order[0][1] == "b1"


def test_booked_stops_stay_where_they_are():
	found = arrange_trip(crossed(), context(), keep={"b1"})
	assert found.order[0][1] == "b1"


def test_a_meal_only_changes_places_with_the_same_meal():
	it = trip(
		[stop("a", "09:00", 0), meal("trưa B", "12:00", 60, "Ăn trưa"), stop("a2", "14:00", 0), meal("tối A", "18:30", 0, "Ăn tối")],
		[stop("b", "09:00", 60), meal("trưa A", "12:00", 0, "Ăn trưa"), stop("b2", "14:00", 60), meal("tối B", "18:30", 60, "Ăn tối")],
	)
	assert arrange_trip(it, context()).order == [["a", "trưa A", "a2", "tối A"], ["b", "trưa B", "b2", "tối B"]]


def test_evening_stops_and_daytime_stops_do_not_change_places():
	it = trip(
		[stop("a", "09:00", 0), stop("phố", "20:00", 60)],
		[stop("b", "09:00", 60), stop("a2", "14:00", 0), stop("b2", "16:00", 60)],
	)
	found = arrange_trip(it, context())
	assert found is None or found.order[0][1] == "phố"


def test_no_place_goes_to_a_day_or_an_hour_when_it_is_closed():
	it = crossed()
	for s in it.days[0].activities + it.days[1].activities:
		s.place_id = s.id
	monday_only = {name: "08:00–18:00" if name == "thứ hai" else "Đóng cửa" for name in WEEK}
	found = arrange_trip(it, context({"a1": monday_only, "b1": monday_only}))
	assert {"a1", "b1"} <= days_of(found)[0]
	assert not any(day.warnings for day in found.itinerary.days)


def test_a_long_visit_does_not_go_where_there_is_little_time():
	it = trip(
		[stop("park", "08:00", 60, end_time=time(12, 0)), stop("a", "13:00", 0), stop("a2", "14:00", 0)],
		[stop("a3", "08:00", 0, end_time=time(9, 0)), stop("b", "13:00", 60), stop("b2", "14:00", 60)],
	)
	found = arrange_trip(it, context())
	assert found.order[0][0] == "park" or found.order[1][0] == "park"
	assert found.itinerary.days[1].activities[-1].start_time == time(14, 0)


def test_the_found_order_is_applied_as_one_edit():
	it = crossed()
	found = arrange_trip(it, context())
	result = apply_edit(it, {"type": "arrange_trip", "days": found.order}, context())
	assert [[s.id for s in day.activities] for day in result.itinerary.days] == found.order
	assert [day.title for day in result.itinerary.days] == [day.title for day in found.itinerary.days]
	assert result.advice.verdict == "good"


@pytest.mark.parametrize("order", [[], [["a1"], ["b1"]], [["a1", "a1", "a2", "b2"], ["b3", "a3", "b4", "a4"]], [["a1", "b1", "a2"], ["b2", "b3", "a3", "b4", "a4"]]])
def test_an_order_for_another_trip_is_refused(order):
	with pytest.raises(EditError):
		apply_edit(crossed(), {"type": "arrange_trip", "days": order}, context())


def test_a_trip_with_far_too_many_stops_is_refused():
	it = trip(*[[stop(f"{d}-{i}", "08:00", i) for i in range(21)] for d in range(10)])
	with pytest.raises(EditError):
		arrange_trip(it, context())


def test_a_long_trip_is_arranged_too():
	it = trip(*[[stop(f"{d}-{i}", f"{8 + i:02d}:00", (d * 7 + i * 31) % 90) for i in range(10)] for d in range(14)])
	found = arrange_trip(it, context())
	assert found.saved_minutes > 500
	assert sorted(s for day in found.order for s in day) == sorted(s.id for day in it.days for s in day.activities)


# --- restaurants near the way


def food(ref, x, rating=4.5, meals=("lunch",), **extra):
	place = Place(place_id=ref, name=f"Quán {ref}", lat=10.0, lon=100 + x / 100, rating=rating, category="food", city="x")
	return Candidate(ref, place.name, "food", meals=list(meals), place=place, **extra)


def with_lunch(x=30):
	"""Here one unit is about a kilometre."""
	def at(stop_id, start, km, **extra):
		return stop(stop_id, start, km * 10, **extra)

	lunch = at("trưa", "12:00", x, is_meal=True, category="food", title="Ăn trưa tại Quán xa", place_id="far", rating=4.6)
	return trip([at("a", "09:00", 0), lunch, at("b", "14:00", 1)])


def test_a_restaurant_far_off_the_way_gives_way_to_a_near_one():
	it = with_lunch()
	nearer_meals(it, [food("far", 30, 4.6), food("near", 1, 4.4)], context())
	new = it.days[0].activities[1]
	assert (new.place_id, new.title, new.start_time) == ("near", "Ăn trưa tại Quán near", time(12, 0))
	assert new.is_meal and new.price_min is None


@pytest.mark.parametrize(
	"other", [food("near", 1, 3.6), food("near", 1, None), food("near", 1, meals=("dinner",)), food("near", 29.5)]
)
def test_a_worse_or_unfitting_restaurant_is_not_taken(other):
	it = with_lunch()
	nearer_meals(it, [food("far", 30, 4.6), other], context())
	assert it.days[0].activities[1].place_id == "far"


def test_a_restaurant_is_not_used_twice_and_locked_ones_stay():
	it = with_lunch()
	it.days.append(ItineraryDay(day_number=2, activities=[stop("n", "12:00", 10, place_id="near")]))
	nearer_meals(it, [food("far", 30), food("near", 1)], context())
	assert it.days[0].activities[1].place_id == "far"
	it = with_lunch()
	it.days[0].activities[1].locked = True
	nearer_meals(it, [food("near", 1)], context())
	assert it.days[0].activities[1].place_id == "far"
