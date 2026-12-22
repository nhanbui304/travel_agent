from travel_agent.models.itinerary import ItineraryActivity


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
