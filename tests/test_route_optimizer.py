from datetime import time
import math

from travel_agent.models.itinerary import ItineraryActivity, ItineraryDay
from travel_agent.services.route_optimizer import (
	MIN_SAVING_MINUTES,
	_route_cost,
	apply_order,
	compute_legs,
	suggest_order,
)


def _act(title: str, hour: int, is_meal: bool = False, coords=(21.0, 105.8)):
	lat, lon = coords if coords is not None else (None, None)
	return ItineraryActivity(
		day_number=1,
		title=title,
		start_time=time(hour, 0),
		location=title,
		is_meal=is_meal,
		lat=lat,
		lon=lon,
	)


def test_suggest_order_finds_optimal_route_keeping_meals_fixed():
	# 0: Breakfast (anchor), 1: Far, 2: Near, 3: Lunch (anchor)
	# Original 0 -> 1 -> 2 -> 3 = 1800 + 1800 + 1800 = 5400s (90m)
	# Swapped  0 -> 2 -> 1 -> 3 = 300 + 300 + 300 = 900s (15m) -> saves 75m
	activities = [
		_act("Ăn sáng", 7, is_meal=True),
		_act("Điểm xa", 9),
		_act("Điểm gần", 10),
		_act("Ăn trưa", 12, is_meal=True),
	]
	durations = [
		[0, 1800, 300, 1000],
		[1800, 0, 1800, 300],
		[300, 300, 0, 1800],
		[1000, 300, 1800, 0],
	]

	suggestion = suggest_order(activities, durations)

	assert suggestion is not None
	assert suggestion.order == [0, 2, 1, 3]
	assert suggestion.saved_minutes == 75
	# Meals remain at indexes 0 and 3
	assert suggestion.order[0] == 0
	assert suggestion.order[3] == 3


def test_suggest_order_keeps_activities_without_coords_fixed():
	activities = [
		_act("Điểm A", 8),
		_act("Không có tọa độ", 9, coords=None),
		_act("Điểm B", 10),
	]
	durations = [
		[0, None, 1800],
		[None, None, None],
		[100, None, 0],
	]
	# Segments are [0] and [2], each length 1 -> nothing to permute
	assert suggest_order(activities, durations) is None


def test_suggest_order_returns_none_below_threshold():
	activities = [
		_act("Ăn sáng", 7, is_meal=True),
		_act("Điểm 1", 9),
		_act("Điểm 2", 10),
		_act("Ăn trưa", 12, is_meal=True),
	]
	# Original: 600 + 600 + 600 = 1800s; Swapped: 450 + 450 + 450 = 1350s (saves 7.5 min < 10)
	durations = [
		[0, 600, 450, 900],
		[600, 0, 600, 450],
		[450, 450, 0, 600],
		[900, 450, 600, 0],
	]
	assert MIN_SAVING_MINUTES == 10
	assert suggest_order(activities, durations) is None


def test_apply_order_keeps_time_slots_and_recomputes_legs():
	activities = [
		_act("Ăn sáng", 7, is_meal=True),
		_act("Điểm xa", 9),
		_act("Điểm gần", 10),
		_act("Ăn trưa", 12, is_meal=True),
	]
	durations = [
		[0, 1800, 300, 1000],
		[1800, 0, 1800, 300],
		[300, 300, 0, 1800],
		[1000, 300, 1800, 0],
	]
	distances = [
		[0, 9000, 1500, 5000],
		[9000, 0, 9000, 1500],
		[1500, 1500, 0, 9000],
		[5000, 1500, 9000, 0],
	]
	day = ItineraryDay(
		day_number=1,
		title="Hà Nội",
		activities=activities,
		legs=compute_legs(durations, distances),
		duration_matrix=durations,
		distance_matrix=distances,
	)
	day.suggestion = suggest_order(day.activities, durations)
	assert day.suggestion is not None

	apply_order(day, day.suggestion.order)

	assert [a.title for a in day.activities] == ["Ăn sáng", "Điểm gần", "Điểm xa", "Ăn trưa"]
	assert [a.start_time for a in day.activities] == [
		time(7, 0),
		time(9, 0),
		time(10, 0),
		time(12, 0),
	]
	assert [(leg.minutes, leg.km) for leg in day.legs] == [(5, 1.5), (5, 1.5), (5, 1.5)]
	assert day.suggestion is None


def test_route_cost_returns_inf_on_none_edge_and_suggest_order_returns_none():
	durations_with_gap = [
		[0, None, 300, 1000],
		[1800, 0, 1800, 300],
		[300, 300, 0, 1800],
		[1000, 300, 1800, 0],
	]
	assert math.isinf(_route_cost([0, 1, 2, 3], durations_with_gap))

	activities = [
		_act("Ăn sáng", 7, is_meal=True),
		_act("Điểm xa", 9),
		_act("Điểm gần", 10),
		_act("Ăn trưa", 12, is_meal=True),
	]
	assert suggest_order(activities, durations_with_gap) is None


def test_suggest_order_optimizes_segment_next_to_coordinate_less_anchor():
	# 0: no-coords anchor; segment [1, 2] sits between 0 (no coords) and 3 (meal with coords).
	# Original 1->2->3 = 1800 + 1800 = 3600s; swapped 2->1->3 = 300 + 300 = 600s (saves 50m).
	activities = [
		_act("Điểm không tọa độ", 8, coords=None),
		_act("Điểm xa", 9),
		_act("Điểm gần", 10),
		_act("Ăn trưa", 12, is_meal=True),
	]
	durations = [
		[None, None, None, None],
		[None, 0, 1800, 300],
		[None, 300, 0, 1800],
		[None, 300, 1800, 0],
	]

	suggestion = suggest_order(activities, durations)

	assert suggestion is not None
	assert suggestion.order == [0, 2, 1, 3]
	assert suggestion.saved_minutes == 50


def test_apply_order_rewrites_time_in_description():
	from datetime import time as _time

	from travel_agent.models.itinerary import ItineraryActivity, ItineraryDay
	from travel_agent.services.route_optimizer import apply_order

	day = ItineraryDay(
		1,
		activities=[
			ItineraryActivity(1, "A", description="09:00 Tham quan A", start_time=_time(9, 0)),
			ItineraryActivity(1, "B", description="10:30 Tham quan B", start_time=_time(10, 30)),
		],
	)
	apply_order(day, [1, 0])

	assert [a.description for a in day.activities] == ["09:00 Tham quan B", "10:30 Tham quan A"]


def test_retime_description_handles_unpadded_and_missing_times():
	from datetime import time as _time

	from travel_agent.services.route_optimizer import _retime_description

	assert _retime_description("8:30 Tham quan", _time(8, 30), _time(10, 0)) == "10:00 Tham quan"
	assert _retime_description("Tham quan", _time(8, 30), _time(10, 0)) == "Tham quan"
	assert _retime_description("09:000 x", _time(9, 0), _time(10, 0)) == "09:000 x"
