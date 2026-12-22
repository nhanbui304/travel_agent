from datetime import date, time
import json

import pytest

from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	ItineraryOption,
	Leg,
	RouteSuggestion,
)
from travel_agent.services.trip_codec import (
	itinerary_from_dict,
	itinerary_to_dict,
	request_from_dict,
	request_to_dict,
)
from travel_agent.models.trip_request import TripRequest


def test_request_round_trip():
	req = TripRequest(
		destination="Đà Lạt",
		num_days=4,
		start_date=date(2026, 12, 20),
		include_flights=True,
		include_hotels=False,
		departure_airport="SGN",
		adults=3,
		pace="packed",
		meal_times=(time(6, 45), time(11, 30), time(19, 0)),
		transport="car",
	)

	encoded = request_to_dict(req)
	assert encoded["start_date"] == "2026-12-20"
	assert encoded["meal_times"] == ["06:45", "11:30", "19:00"]
	assert request_from_dict(encoded) == req


def test_request_abroad_round_trip():
	req = TripRequest(
		destination="Singapore",
		num_days=3,
		start_date=date(2026, 12, 25),
		transport="transit",
		country="SG",
		currency="SGD",
		rate=20000.0,
		rate_date="2026-12-22",
		arrive_time=time(10, 30),
		leave_time=time(15, 0),
	)
	encoded = request_to_dict(req)
	json.dumps(encoded)
	assert encoded["arrive_time"] == "10:30"
	assert request_from_dict(encoded) == req


def test_request_from_before_trips_abroad():
	req = request_from_dict({"destination": "Huế", "num_days": 2, "start_date": "2026-12-25"})
	assert (req.country, req.currency, req.rate, req.rate_date) == ("VN", "VND", None, "")
	assert (req.arrive_time, req.leave_time) == (None, None)


@pytest.mark.parametrize("rate", [0, -1, "abc", float("nan"), float("inf"), True, None])
def test_a_broken_rate_is_dropped(rate):
	assert request_from_dict({"destination": "Singapore", "currency": "SGD", "country": "SG", "rate": rate}).rate is None


def test_the_currency_follows_the_country():
	req = request_from_dict({"destination": "X", "country": "<b>", "currency": "<b>", "rate": 5})
	assert (req.country, req.currency) == ("VN", "VND")


def test_itinerary_round_trip():
	it = Itinerary(
		start_date=date(2026, 12, 20),
		raw_text="should not be stored",
		flight_results=[{"airline": "VN", "flight_number": "VN123"}],
		hotel_results=[{"name": "Khách sạn Trung tâm", "rating": 4.5}],
		notices=["Lưu ý thử nghiệm"],
		days=[
			ItineraryDay(
				day_number=1,
				title="Khám phá trung tâm",
				activities=[
					ItineraryActivity(
						day_number=1,
						title="Ăn sáng Phở Bát Đàn",
						description="07:30 Ăn sáng",
						start_time=time(7, 30),
						end_time=time(8, 30),
						location="49 Bát Đàn, Hà Nội",
						is_meal=True,
						lat=21.0332,
						lon=105.8456,
						place_id="ChIJ_pho",
						rating=4.4,
						reviews=5320,
						thumbnail="https://lh5.googleusercontent.com/p/pho.jpg",
						category="food",
					),
					ItineraryActivity(day_number=1, title="Dạo Hồ Gươm"),
					ItineraryActivity(
						day_number=1,
						title="Cà phê Giảng",
						start_time=time(10, 0),
						lat=21.0355,
						lon=105.8511,
						rating=4.6,
						reviews=0,
					),
				],
				legs=[Leg(minutes=5, km=1.2), None],
				suggestion=RouteSuggestion(order=[0, 2, 1], saved_minutes=7),
				duration_matrix=[
					[0.0, 312.4, None],
					[320.8, 0.0, 480.0],
					[None, 495.0, 0.0],
				],
				distance_matrix=[
					[0.0, 1234.0, None],
					[1256.0, 0.0, 2400.0],
					[None, 2480.0, 0.0],
				],
				warnings=["Buổi sáng chạy xe khoảng 1 giờ 30 phút"],
			)
		],
		options=[
			ItineraryOption(
				name="Hồ Đá Xanh",
				place_id="ChIJ_hdx",
				lat=10.52,
				lon=107.18,
				rating=4.3,
				reviews=2100,
				thumbnail="https://lh5.googleusercontent.com/p/hdx.jpg",
				category="sight",
				distance_km=28.5,
			)
		],
	)

	encoded = itinerary_to_dict(it)
	assert "raw_text" not in encoded
	assert encoded["start_date"] == "2026-12-20"
	assert encoded["days"][0]["legs"] == [[5, 1.2], None]
	assert encoded["days"][0]["suggestion"] == {"order": [0, 2, 1], "saved_minutes": 7}
	assert encoded["days"][0]["duration_matrix"] == [
		[0, 5, None],
		[5, 0, 8],
		[None, 8, 0],
	]
	assert encoded["days"][0]["distance_matrix"] == [
		[0.0, 1.2, None],
		[1.3, 0.0, 2.4],
		[None, 2.5, 0.0],
	]

	decoded = itinerary_from_dict(encoded)
	assert decoded.raw_text == ""
	assert decoded.start_date == it.start_date
	assert decoded.flight_results == it.flight_results
	assert decoded.hotel_results == it.hotel_results
	assert decoded.notices == it.notices
	assert len(decoded.days) == 1

	day = decoded.days[0]
	orig_day = it.days[0]
	assert day.day_number == orig_day.day_number
	assert day.title == orig_day.title
	assert day.activities == orig_day.activities
	assert day.legs == orig_day.legs
	assert day.suggestion == orig_day.suggestion
	assert day.duration_matrix == [
		[0.0, 300.0, None],
		[300.0, 0.0, 480.0],
		[None, 480.0, 0.0],
	]
	assert day.distance_matrix == [
		[0.0, 1200.0, None],
		[1300.0, 0.0, 2400.0],
		[None, 2500.0, 0.0],
	]
	assert day.warnings == orig_day.warnings
	assert decoded.options == it.options
	assert encoded["options"][0]["name"] == "Hồ Đá Xanh"
	assert encoded["days"][0]["warnings"] == ["Buổi sáng chạy xe khoảng 1 giờ 30 phút"]


def test_compact_drops_empty_fields():
	it = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				activities=[ItineraryActivity(day_number=1, title="Đi bộ bờ hồ")],
			)
		]
	)
	encoded = itinerary_to_dict(it)
	assert set(encoded["days"][0]["activities"][0].keys()) == {"day_number", "title"}


def test_decode_ignores_unknown_and_missing():
	decoded = itinerary_from_dict(
		{
			"unknown_top": "ignored",
			"days": [
				{
					"day_number": 1,
					"extra_day": True,
					"activities": [{"day_number": 1, "title": "A", "future": 1}],
				}
			],
		}
	)
	assert decoded.start_date is None
	assert decoded.raw_text == ""
	assert decoded.flight_results == []
	assert decoded.hotel_results == []
	assert decoded.notices == []
	assert len(decoded.days) == 1
	assert decoded.days[0].title == ""
	assert decoded.days[0].legs == []
	assert decoded.days[0].suggestion is None
	assert decoded.days[0].duration_matrix is None
	assert decoded.days[0].distance_matrix is None
	assert decoded.days[0].warnings == []
	assert decoded.options == []
	assert decoded.days[0].activities == [ItineraryActivity(day_number=1, title="A")]
	assert decoded.days[0].activities[0].thumbnail is None
	assert decoded.days[0].activities[0].category is None


def test_size_three_days_under_20kb():
	days = []
	for d in range(1, 4):
		activities = [
			ItineraryActivity(
				day_number=d,
				title=f"Điểm tham quan số {i} tại thành phố Đà Lạt",
				description=f"0{8 + i}:00 Tham quan điểm số {i} và chụp ảnh lưu niệm cùng nhóm bạn",
				start_time=time(8 + i, 0),
				end_time=time(9 + i, 0),
				location=f"Số {i} đường Trần Hưng Đạo, Phường 10, Đà Lạt",
				is_meal=(i in (0, 4, 7)),
				lat=11.9404 + i * 0.01,
				lon=108.4583 + i * 0.01,
				place_id=f"ChIJ_day{d}_act{i}_abcdef123456",
				rating=4.5,
				reviews=1234,
			)
			for i in range(8)
		]
		durations = [[abs(i - j) * 300.0 for j in range(8)] for i in range(8)]
		distances = [[abs(i - j) * 1500.0 for j in range(8)] for i in range(8)]
		legs = [Leg(minutes=5, km=1.5) for _ in range(7)]
		days.append(
			ItineraryDay(
				day_number=d,
				title=f"Ngày {d} khám phá Đà Lạt",
				activities=activities,
				legs=legs,
				suggestion=RouteSuggestion(order=[0, 2, 1, 3, 4, 6, 5, 7], saved_minutes=12),
				duration_matrix=durations,
				distance_matrix=distances,
			)
		)

	it = Itinerary(days=days, start_date=date(2026, 12, 20), notices=["Lưu ý chung"])
	encoded = itinerary_to_dict(it)
	size = len(json.dumps(encoded, ensure_ascii=False).encode("utf-8"))
	assert size < 20_000


def test_apply_order_works_after_decode():
	from travel_agent.services.route_optimizer import apply_order

	day = ItineraryDay(
		day_number=1,
		activities=[ItineraryActivity(day_number=1, title=t, location=t) for t in "ABC"],
		suggestion=RouteSuggestion(order=[0, 2, 1], saved_minutes=7),
		duration_matrix=[[0, 600, 120], [600, 0, 300], [120, 300, 0]],
		distance_matrix=[[0, 5000, 1000], [5000, 0, 2500], [1000, 2500, 0]],
	)
	decoded = itinerary_from_dict(itinerary_to_dict(Itinerary(days=[day]))).days[0]
	apply_order(decoded, decoded.suggestion.order)
	assert [a.title for a in decoded.activities] == ["A", "C", "B"]
	assert decoded.legs == [Leg(minutes=2, km=1.0), Leg(minutes=5, km=2.5)]


def test_old_payload_without_options_warnings_thumbnail_category():
	old_payload = {
		"start_date": "2026-08-01",
		"days": [
			{
				"day_number": 1,
				"title": "Ngày 1",
				"activities": [
					{
						"day_number": 1,
						"title": "Ăn sáng",
						"description": "07:30 Ăn sáng | Chợ Mới",
						"start_time": "07:30",
						"location": "Chợ Mới",
						"is_meal": True,
						"lat": 10.34,
						"lon": 107.08,
						"place_id": "pid-old",
					}
				],
				"legs": [],
			}
		],
	}
	decoded = itinerary_from_dict(old_payload)
	assert decoded.options == []
	assert decoded.days[0].warnings == []
	act = decoded.days[0].activities[0]
	assert act.thumbnail is None
	assert act.category is None
	assert act.price_min is None
	assert act.price_max is None
	assert act.place_id == "pid-old"


def test_price_round_trip_free_and_sanitization():
	it = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Ngày 1",
				activities=[
					ItineraryActivity(1, "Bánh khọt", price_min=40_000, price_max=60_000),
					ItineraryActivity(1, "Bãi Sau", price_min=0, price_max=0),
					ItineraryActivity(1, "Chưa rõ"),
				],
			)
		]
	)
	encoded = itinerary_to_dict(it)
	acts_enc = encoded["days"][0]["activities"]
	assert acts_enc[0]["price_min"] == 40_000
	assert acts_enc[0]["price_max"] == 60_000
	# 0/0 (free) must survive compact encoding (must not be dropped as falsy).
	assert acts_enc[1]["price_min"] == 0
	assert acts_enc[1]["price_max"] == 0
	assert "price_min" not in acts_enc[2]
	assert "price_max" not in acts_enc[2]

	decoded = itinerary_from_dict(encoded)
	acts_dec = decoded.days[0].activities
	assert (acts_dec[0].price_min, acts_dec[0].price_max) == (40_000, 60_000)
	assert (acts_dec[1].price_min, acts_dec[1].price_max) == (0, 0)
	assert (acts_dec[2].price_min, acts_dec[2].price_max) == (None, None)

	# Dirty legacy/manual JSON payloads are sanitized on decode.
	dirty = itinerary_from_dict(
		{
			"days": [
				{
					"day_number": 1,
					"activities": [
						{"day_number": 1, "title": "Neg", "price_min": -5000, "price_max": 50_000},
						{"day_number": 1, "title": "Swap", "price_min": 80_000, "price_max": 40_000},
						{"day_number": 1, "title": "Huge", "price_min": 10_000_001, "price_max": 20_000_000},
						{"day_number": 1, "title": "Bool", "price_min": True, "price_max": False},
					],
				}
			]
		}
	)
	d_acts = dirty.days[0].activities
	assert (d_acts[0].price_min, d_acts[0].price_max) == (None, 50_000)
	assert (d_acts[1].price_min, d_acts[1].price_max) == (40_000, 80_000)
	assert (d_acts[2].price_min, d_acts[2].price_max) == (None, None)
	assert (d_acts[3].price_min, d_acts[3].price_max) == (None, None)
