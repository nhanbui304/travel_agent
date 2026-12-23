from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.services.trip_codec import itinerary_from_dict, itinerary_to_dict


def test_format_price_and_day_total_helpers():
	from travel_agent.models.itinerary import format_day_total, format_price

	assert format_price(0, 0, "food") == "Miễn phí"
	assert format_price(0, 0, "sight") == "Miễn phí"
	assert format_price(50_000, 50_000, "food") == "~50k/người"
	assert format_price(40_000, 60_000, "food") == "~40–60k/người"
	assert format_price(40_000, 60_000, "cafe") == "~40–60k/người"
	assert format_price(40_000, 60_000, "breakfast") == "~40–60k/người"
	assert format_price(150_000, 150_000, "sight") == "Vé ~150k"
	assert format_price(100_000, 150_000, "visit") == "Vé ~100–150k"
	assert format_price(1_200_000, 1_200_000, "sight") == "Vé ~1,2tr"
	assert format_price(1_200_000, 1_500_000, "food") == "~1,2–1,5tr/người"
	assert format_price(800_000, 1_200_000, "food") == "~800k–1,2tr/người"
	assert format_price(1_000_000, 1_000_000, None) == "~1tr"
	assert format_price(50_000, None, "food") == "~50k/người"
	assert format_price(None, 150_000, "sight") == "Vé ~150k"
	assert format_price(None, None, "food") == ""
	assert format_price(-5, -1, "food") == ""
	assert format_price(10_000_001, 20_000_000, "sight") == ""
	assert format_price(60_000, 40_000, "food") == "~40–60k/người"

	assert (
		format_day_total(
			[
				ItineraryActivity(1, "Sáng", category="food", price_min=40_000, price_max=60_000),
				ItineraryActivity(1, "Trưa", category="food", price_min=150_000, price_max=250_000),
				ItineraryActivity(1, "Vé", category="sight", price_min=100_000, price_max=100_000),
				ItineraryActivity(1, "Tối", category="food", price_min=80_000, price_max=120_000),
				ItineraryActivity(1, "Bãi biển", category="sight", price_min=0, price_max=0),
				ItineraryActivity(1, "Không rõ", category="food"),
			]
		)
		== "~450k/người (ước tính, chưa gồm đi lại, chỗ ở)"
	)
	assert (
		format_day_total(
			[
				ItineraryActivity(1, "A", price_min=40_000, price_max=50_000),
				ItineraryActivity(1, "B", price_min=100_000, price_max=100_000),
			]
		)
		== "~150k/người (ước tính, chưa gồm đi lại, chỗ ở)"
	)
	assert format_day_total([ItineraryActivity(1, "A")]) == ""
	assert (
		format_day_total([ItineraryActivity(1, "Bãi biển", price_min=0, price_max=0)])
		== "Miễn phí (ước tính, chưa gồm đi lại, chỗ ở)"
	)


def test_format_day_total_over_10m_not_capped():
	from travel_agent.models.itinerary import format_day_total

	total_text = format_day_total(
		[
			ItineraryActivity(1, "Bữa trưa sang", is_meal=True, category="food", price_min=6_000_000, price_max=6_000_000),
			ItineraryActivity(1, "Bữa tối sang", is_meal=True, category="food", price_min=6_500_000, price_max=6_500_000),
		]
	)
	assert total_text == "~12,5tr/người (ước tính, chưa gồm đi lại, chỗ ở)"


def test_format_price_collapses_equal_rounded_bounds_and_promotes_999600():
	from travel_agent.models.itinerary import format_price

	assert format_price(49_800, 50_200, "food") == "~50k/người"
	assert format_price(1_210_000, 1_240_000, "sight") == "Vé ~1,2tr"
	assert format_price(999_600, 999_600, "food") == "~1tr/người"
	assert format_price(999_600, 1_000_000, "sight") == "Vé ~1tr"
	assert format_price(800_000, 999_600, "food") == "~800k–1tr/người"


def test_format_price_in_another_currency():
	from travel_agent.models.itinerary import format_price

	assert format_price(5, 8, "food", "SGD") == "~5–8 SGD/người"
	assert format_price(1200, 1200, "sight", "JPY") == "Vé ~1.200 JPY"
	assert format_price(0, 0, "food", "SGD") == "Miễn phí"


def _stop(name, price=0, **fields):
	return ItineraryActivity(1, f"Ghé {name}", location=name, price_min=price, price_max=price, **fields)


def test_a_guess_of_zero_is_not_known_to_be_free():
	for stop in (
		_stop("Bảo tàng Phú Yên", category="sight"),
		_stop("Tháp Nhạn", category="sight"),
		_stop("Quán Ăn Bình Dân Thảo", category="food"),
		_stop("Chợ Đêm Quán", category="cafe"),
		_stop("Bãi Xép Quán", is_meal=True),
		_stop("Công viên nước Đầm Sen", category="sight"),
		_stop("Hồ bơi Phú Thọ", category="sight"),
		_stop("Bãi đá cổ Sa Pa", category="sight"),
	):
		assert (stop.price_min, stop.price_max) == (None, None), stop.location


def test_places_open_to_everybody_stay_free():
	for name in ("Quảng trường 1/4", "Bãi biển Mỹ Khê", "Công viên 30/4", "Chợ đêm Tuy Hòa", "Hồ Xuân Hương", "Kè chắn sóng Xóm Rớ"):
		assert _stop(name, category="sight").price_max == 0, name


def test_a_zero_that_the_traveller_typed_stays():
	stop = _stop("Bảo tàng Phú Yên", category="sight", price_own=True)
	assert (stop.price_min, stop.price_max) == (0, 0)
	kept = itinerary_from_dict(itinerary_to_dict(Itinerary(days=[ItineraryDay(1, activities=[stop])])))
	assert kept.days[0].activities[0].price_max == 0


def test_saved_trips_lose_their_guessed_zeros():
	old = {"days": [{"day_number": 1, "activities": [{"title": "Khám phá", "location": "Bảo tàng Phú Yên", "price_min": 0, "price_max": 0}]}]}
	assert "price_min" not in itinerary_to_dict(itinerary_from_dict(old))["days"][0]["activities"][0]
