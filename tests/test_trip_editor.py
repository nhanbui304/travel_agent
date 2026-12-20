from datetime import date, time

import pytest

from travel_agent.models.chat_schemas import TourStop
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay, Leg, RouteSuggestion
from travel_agent.models.place import Place
from travel_agent.services.day_routing import refresh_day_routes
from travel_agent.services.trip_editor import (
	add_place_to_day,
	build_itinerary_from_stops,
	parse_hhmm,
	place_to_activity,
)


def _place(name: str = "Phở Bát Đàn", category: str = "food", pid: str = "p1") -> Place:
	return Place(
		place_id=pid,
		name=name,
		category=category,
		city="Hà Nội",
		lat=21.0332,
		lon=105.8456,
		address="49 Bát Đàn, Hà Nội",
		rating=4.5,
		reviews=1200,
	)


def _itinerary() -> Itinerary:
	return Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				day_number=1,
				title="Ngày 1",
				activities=[
					ItineraryActivity(1, "Ăn sáng cũ", start_time=time(7, 30), location="Quán cũ"),
					ItineraryActivity(1, "Ghi chú không giờ", start_time=None),
					ItineraryActivity(1, "Tham quan", start_time=time(10, 0), location="Văn Miếu"),
					ItineraryActivity(1, "Ăn tối", start_time=time(18, 30), location="Lẩu"),
				],
			)
		],
	)


def test_place_to_activity_defaults():
	p = _place("Phở A", "food")
	p.thumbnail = "https://example.com/pho.jpg"
	food = place_to_activity(p, 1, time(7, 30))
	assert food.title == "Ăn tại Phở A"
	assert food.is_meal is True
	assert food.location == "49 Bát Đàn, Hà Nội"
	assert (food.lat, food.lon) == (21.0332, 105.8456)
	assert food.place_id == "p1"
	assert food.rating == 4.5
	assert food.reviews == 1200
	assert food.thumbnail == "https://example.com/pho.jpg"
	assert food.category == "food"

	cafe = place_to_activity(_place("Giảng", "cafe"), 1, time(15, 0))
	assert cafe.title == "Cà phê Giảng"
	assert cafe.is_meal is True

	sight = place_to_activity(_place("Hồ Gươm", "sight"), 2, time(9, 0))
	assert sight.title == "Tham quan Hồ Gươm"
	assert sight.is_meal is False

	no_addr = _place("Chợ Mới", "sight")
	no_addr.address = ""
	assert place_to_activity(no_addr, 1, time(8, 0)).location == "Chợ Mới"


def test_replace_keeps_time():
	it = _itinerary()
	day = add_place_to_day(it, _place("Phở Bát Đàn"), 1, "replace", time(9, 0), 0)
	assert len(day.activities) == 4
	assert day.activities[0].start_time == time(7, 30)
	assert day.activities[0].title == "Ăn tại Phở Bát Đàn"
	assert day.activities[0].place_id == "p1"


def test_insert_sorted_by_time():
	it = _itinerary()
	day = add_place_to_day(it, _place("Giảng", "cafe"), 1, "insert", time(14, 0), None)
	assert [a.title for a in day.activities] == [
		"Ăn sáng cũ",
		"Ghi chú không giờ",
		"Tham quan",
		"Cà phê Giảng",
		"Ăn tối",
	]
	assert day.activities[3].start_time == time(14, 0)


def test_replace_bad_index_inserts():
	it = _itinerary()
	day_none = add_place_to_day(it, _place("Quán Mới"), 1, "replace", time(12, 0), None)
	assert len(day_none.activities) == 5
	assert day_none.activities[3].title == "Ăn tại Quán Mới"

	it2 = _itinerary()
	day_oob = add_place_to_day(it2, _place("Quán Mới"), 1, "replace", time(12, 0), 99)
	assert len(day_oob.activities) == 5
	assert day_oob.activities[3].title == "Ăn tại Quán Mới"


def test_invalid_day_raises():
	it = _itinerary()
	with pytest.raises(ValueError):
		add_place_to_day(it, _place(), 5, "insert", time(9, 0), None)


def test_parse_hhmm_variants():
	assert parse_hhmm("7:30") == time(7, 30)
	assert parse_hhmm("07h30") == time(7, 30)
	assert parse_hhmm("7h") == time(7, 0)
	assert parse_hhmm(" 18:05 ") == time(18, 5)
	assert parse_hhmm("") is None
	assert parse_hhmm("25:00") is None
	assert parse_hhmm("abc") is None


def test_build_from_stops_keeps_unresolved():
	stops = [
		TourStop(day=2, time="09:00", name="Hồ Gươm"),
		TourStop(day=1, time="12h30", name="Quán chưa rõ", note="ăn trưa"),
		TourStop(day=1, time="08:00", name="Văn Miếu"),
	]
	resolved = {
		"Văn Miếu": _place("Văn Miếu - Quốc Tử Giám", "sight", "p-vm"),
		"Hồ Gươm": _place("Hồ Hoàn Kiếm", "sight", "p-hg"),
	}
	it = build_itinerary_from_stops(stops, resolved, date(2026, 12, 20))

	assert it.start_date == date(2026, 12, 20)
	assert [d.day_number for d in it.days] == [1, 2]
	d1 = it.days[0].activities
	assert [a.title for a in d1] == ["Văn Miếu", "Quán chưa rõ"]
	assert d1[0].place_id == "p-vm"
	assert d1[0].lat == 21.0332
	assert d1[1].place_id is None
	assert d1[1].lat is None
	assert d1[1].start_time == time(12, 30)
	assert d1[1].location == "Quán chưa rõ"
	assert d1[1].description == "ăn trưa"
	assert it.days[1].activities[0].title == "Hồ Gươm"
	assert it.days[1].activities[0].place_id == "p-hg"


class _FakeRouting:
	def __init__(self, geocode_result=None, matrix_result=None):
		self.geocode_calls = 0
		self.matrix_calls = 0
		self.geocode_result = geocode_result
		self.matrix_result = matrix_result

	def geocode(self, location, destination):
		self.geocode_calls += 1
		return self.geocode_result

	def matrix(self, coords, transport):
		self.matrix_calls += 1
		return self.matrix_result


def test_refresh_day_routes_fewer_than_two_points_no_matrix_call():
	day = ItineraryDay(
		day_number=1,
		activities=[ItineraryActivity(1, "Chỉ 1 điểm", lat=21.0, lon=105.8)],
		legs=[Leg(minutes=10, km=2.0)],
		suggestion=RouteSuggestion(order=[0], saved_minutes=5),
	)
	routing = _FakeRouting()
	refresh_day_routes(day, "Hà Nội", "motorbike", routing, geocode_missing=False)

	assert routing.geocode_calls == 0
	assert routing.matrix_calls == 0
	assert day.suggestion is None
	assert day.legs == []


def test_refresh_clears_stale_suggestion():
	day = ItineraryDay(
		day_number=1,
		activities=[
			ItineraryActivity(1, "A", lat=21.0, lon=105.8, start_time=time(8, 0)),
			ItineraryActivity(1, "B", lat=21.01, lon=105.81, start_time=time(10, 0)),
		],
		suggestion=RouteSuggestion(order=[1, 0], saved_minutes=99),
	)
	routing = _FakeRouting(matrix_result=([[0, 600], [600, 0]], [[0, 2000], [2000, 0]]))
	refresh_day_routes(day, "Hà Nội", "motorbike", routing, geocode_missing=False)

	assert routing.matrix_calls == 1
	assert len(day.legs) == 1
	assert day.suggestion is None


def test_refresh_day_routes_matrix_failure_preserves_existing_legs():
	existing_leg = Leg(minutes=12, km=3.4)
	existing_suggestion = RouteSuggestion(order=[1, 0], saved_minutes=4)
	day = ItineraryDay(
		day_number=1,
		activities=[
			ItineraryActivity(1, "A", lat=21.0, lon=105.8, start_time=time(8, 0)),
			ItineraryActivity(1, "B", lat=21.01, lon=105.81, start_time=time(10, 0)),
		],
		legs=[existing_leg],
		duration_matrix=[[0, 720], [720, 0]],
		distance_matrix=[[0, 3400], [3400, 0]],
		suggestion=existing_suggestion,
	)
	routing = _FakeRouting(matrix_result=None)
	refresh_day_routes(day, "Hà Nội", "motorbike", routing, geocode_missing=False)

	assert routing.matrix_calls == 1
	assert day.legs == [existing_leg]
	assert day.duration_matrix == [[0, 720], [720, 0]]
	assert day.distance_matrix == [[0, 3400], [3400, 0]]
	assert day.suggestion == existing_suggestion


def test_refresh_keeps_coords_when_matrix_fails_by_default():
	from travel_agent.models.itinerary import ItineraryActivity, ItineraryDay
	from travel_agent.services.day_routing import refresh_day_routes

	class DownRouting:
		def geocode(self, *a, **k):
			return None

		def matrix(self, *a, **k):
			return None

	def make_day():
		return ItineraryDay(1, activities=[ItineraryActivity(1, "A", lat=1.0, lon=2.0), ItineraryActivity(1, "B", lat=1.1, lon=2.1)])

	kept = make_day()
	refresh_day_routes(kept, "X", "motorbike", DownRouting())
	assert kept.activities[0].lat == 1.0

	wiped = make_day()
	refresh_day_routes(wiped, "X", "motorbike", DownRouting(), clear_coords_on_failure=True)
	assert wiped.activities[0].lat is None


def test_add_place_to_day_copies_and_sanitizes_prices():
	p = _place("Phở Bát Đàn", "food")
	p.price = "PKR 50000"
	it = _itinerary()
	day = add_place_to_day(it, p, 1, "insert", time(14, 0), None, price_min=65_000, price_max=45_000)
	added = next(a for a in day.activities if a.title == "Ăn tại Phở Bát Đàn")
	assert (added.price_min, added.price_max) == (45_000, 65_000)

	# Without explicit prices (e.g., option add), catalog Place.price is ignored.
	it2 = _itinerary()
	day2 = add_place_to_day(it2, p, 1, "replace", time(7, 30), 0)
	assert (day2.activities[0].price_min, day2.activities[0].price_max) == (None, None)
