from datetime import time

from travel_agent.models.itinerary import ItineraryActivity, ItineraryDay
from travel_agent.ui.map_view import build_day_deck, day_map_data


def test_day_map_data_skips_missing():
	day = ItineraryDay(
		day_number=1,
		activities=[
			ItineraryActivity(1, "Hồ Gươm", start_time=time(8, 0), lat=21.0287, lon=105.8524),
			ItineraryActivity(1, "Chưa có tọa độ", start_time=time(10, 0), lat=None, lon=None),
			ItineraryActivity(1, "Văn Miếu", start_time=time(12, 0), lat=21.0276, lon=105.8355),
		],
	)
	points, path, missing = day_map_data(day)
	assert points == [
		{"n": 1, "name": "Hồ Gươm", "lon": 105.8524, "lat": 21.0287},
		{"n": 3, "name": "Văn Miếu", "lon": 105.8355, "lat": 21.0276},
	]
	assert path == [[105.8524, 21.0287], [105.8355, 21.0276]]
	assert missing == 1


def test_build_day_deck_none_without_points():
	day = ItineraryDay(
		day_number=1,
		activities=[ItineraryActivity(1, "Không tọa độ")],
	)
	assert build_day_deck(day) is None


def test_build_day_deck_layers():
	day = ItineraryDay(
		day_number=1,
		activities=[
			ItineraryActivity(1, "A", lat=21.02, lon=105.84),
			ItineraryActivity(1, "B", lat=21.03, lon=105.85),
		],
	)
	deck = build_day_deck(day)
	assert deck is not None
	assert len(deck.layers) == 3
	assert [layer.type for layer in deck.layers] == [
		"PathLayer",
		"ScatterplotLayer",
		"TextLayer",
	]
	assert abs(deck.initial_view_state.latitude - 21.025) < 1e-6
	assert abs(deck.initial_view_state.longitude - 105.845) < 1e-6
	# Span between (21.02, 105.84) and (21.03, 105.85) is ~1.5 km (< 3 km) -> zoom 13.
	assert deck.initial_view_state.zoom == 13
