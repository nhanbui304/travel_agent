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
	# ~1.5 km between the two pins: zoomed in close, but both pins fit.
	assert 13 <= deck.initial_view_state.zoom <= 15


def test_fit_zoom_keeps_far_pins_in_view():
	from travel_agent.ui.map_view import fit_zoom

	city = fit_zoom([10.33, 10.36], [107.07, 107.10])  # ~3 km apart
	region = fit_zoom([10.30, 10.50], [107.05, 107.30])  # ~30 km apart
	assert region < city
	assert 3 <= region <= 15 and 3 <= city <= 15
	assert fit_zoom([10.3], [107.0]) == 14.0


def test_build_day_deck_uses_road_path_when_given_and_straight_otherwise():
	day = ItineraryDay(
		day_number=1,
		activities=[
			ItineraryActivity(1, "A", lat=21.02, lon=105.84),
			ItineraryActivity(1, "B", lat=21.03, lon=105.85),
		],
	)
	road = [[105.84, 21.02], [105.843, 21.022], [105.847, 21.028], [105.85, 21.03]]

	with_road = build_day_deck(day, road_path=road)
	assert with_road is not None
	path_layer = with_road.layers[0]
	assert path_layer.data == [{"path": road}]

	straight = build_day_deck(day)
	assert straight is not None
	assert straight.layers[0].data == [{"path": [[105.84, 21.02], [105.85, 21.03]]}]

	too_short = build_day_deck(day, road_path=[[105.84, 21.02]])
	assert too_short is not None
	assert too_short.layers[0].data == [{"path": [[105.84, 21.02], [105.85, 21.03]]}]


def test_road_path_is_cached_per_coords_and_transport(monkeypatch):
	from travel_agent.ui import map_view

	map_view._road_path.clear()
	calls = []

	class FakeRouting:
		def __init__(self, key):
			self.key = key

		def directions(self, coords, transport="motorbike"):
			calls.append((coords, transport))
			return [[lon, lat] for lat, lon in coords]

	monkeypatch.setattr(map_view, "RoutingService", FakeRouting)
	coords = ((10.33, 107.07), (10.36, 107.10))

	first = map_view._road_path(coords, "motorbike", "secret-key")
	second = map_view._road_path(coords, "motorbike", "secret-key")
	walk = map_view._road_path(coords, "walk", "secret-key")

	assert first == second == [[107.07, 10.33], [107.10, 10.36]]
	assert walk == [[107.07, 10.33], [107.10, 10.36]]
	assert len(calls) == 2
	map_view._road_path.clear()


def test_road_path_does_not_cache_failure_and_retries(monkeypatch):
	import pytest
	from travel_agent.ui import map_view

	map_view._road_path.clear()
	calls = []
	should_fail = {"value": True}
	expected = [[107.07, 10.33], [107.08, 10.34], [107.10, 10.36]]

	class FlakyRouting:
		def __init__(self, key):
			self.key = key

		def directions(self, coords, transport="motorbike"):
			calls.append((coords, transport))
			if should_fail["value"]:
				return None
			return expected

	monkeypatch.setattr(map_view, "RoutingService", FlakyRouting)
	coords = ((10.33, 107.07), (10.36, 107.10))

	# First attempt fails: raises so st.cache_data does not cache None.
	with pytest.raises(map_view._RoadPathUnavailable):
		map_view._road_path(coords, "motorbike", "key-a")

	# render_day_map catches the error and falls back cleanly without raising.
	day = ItineraryDay(
		day_number=1,
		activities=[
			ItineraryActivity(1, "A", lat=10.33, lon=107.07),
			ItineraryActivity(1, "B", lat=10.36, lon=107.10),
		],
	)
	captured = {}
	monkeypatch.setattr(map_view, "build_day_deck", lambda d, rp=None: captured.setdefault("rp", rp) and None)
	monkeypatch.setattr(map_view.st, "markdown", lambda *a, **kw: None)
	monkeypatch.setattr(map_view.st, "info", lambda *a, **kw: None)
	map_view.render_day_map(day, "motorbike", "key-a")
	assert captured["rp"] is None

	# Once ORS recovers, the next call retries and caches the successful path.
	should_fail["value"] = False
	assert map_view._road_path(coords, "motorbike", "key-a") == expected
	assert map_view._road_path(coords, "motorbike", "key-a") == expected
	assert len(calls) == 3  # fail + render_day_map retry (fail) + recovery (cached after)
	map_view._road_path.clear()


def test_road_path_different_api_key_reuses_cache(monkeypatch):
	from travel_agent.ui import map_view

	map_view._road_path.clear()
	calls = []

	class FakeRouting:
		def __init__(self, key):
			self.key = key

		def directions(self, coords, transport="motorbike"):
			calls.append(self.key)
			return [[lon, lat] for lat, lon in coords]

	monkeypatch.setattr(map_view, "RoutingService", FakeRouting)
	coords = ((10.33, 107.07), (10.36, 107.10))

	first = map_view._road_path(coords, "motorbike", "key-one")
	second = map_view._road_path(coords, "motorbike", "key-two")

	assert first == second == [[107.07, 10.33], [107.10, 10.36]]
	assert calls == ["key-one"]
	map_view._road_path.clear()
