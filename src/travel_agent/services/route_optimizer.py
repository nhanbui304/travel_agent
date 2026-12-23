from collections.abc import Sequence
from dataclasses import replace
from datetime import time
from itertools import permutations
import math
import re

from travel_agent.models.itinerary import (
	ItineraryActivity,
	ItineraryDay,
	Leg,
	RouteSuggestion,
)
from travel_agent.services.opening_hours import night_start

MIN_SAVING_MINUTES = 10
MAX_SEGMENT_SIZE = 7
MIN_STAY_SIGHT_MINUTES = 45
MIN_STAY_MEAL_MINUTES = 45
HALF_DAY_RIDING_WARN_MINUTES = 60
_MAX_DAY_MINUTES = 23 * 60 + 55


def _has_coords(activity: ItineraryActivity) -> bool:
	return activity.lat is not None and activity.lon is not None


def _is_anchor(activity: ItineraryActivity) -> bool:
	return activity.is_meal or not _has_coords(activity) or night_start(activity.location) is not None


def _segment_cost(
	perm: Sequence[int],
	durations: Sequence[Sequence[float | None]],
	prev_anchor: int | None,
	next_anchor: int | None,
) -> float:
	total = 0.0
	if prev_anchor is not None:
		edge = durations[prev_anchor][perm[0]]
		if edge is None:
			return math.inf
		total += edge
	for i in range(len(perm) - 1):
		edge = durations[perm[i]][perm[i + 1]]
		if edge is None:
			return math.inf
		total += edge
	if next_anchor is not None:
		edge = durations[perm[-1]][next_anchor]
		if edge is None:
			return math.inf
		total += edge
	return total


def _route_cost(
	order: Sequence[int],
	durations: Sequence[Sequence[float | None]],
	activities: Sequence[ItineraryActivity] | None = None,
) -> float:
	total = 0.0
	for i in range(len(order) - 1):
		src, dst = order[i], order[i + 1]
		if activities is not None and not (_has_coords(activities[src]) and _has_coords(activities[dst])):
			continue
		edge = durations[src][dst]
		if edge is None:
			return math.inf
		total += edge
	return total


def suggest_order(
	activities: Sequence[ItineraryActivity],
	durations: Sequence[Sequence[float | None]],
) -> RouteSuggestion | None:
	"""Suggest a faster visiting order keeping meals and unlocated stops fixed as anchors."""
	n = len(activities)
	if n < 2 or len(durations) != n:
		return None

	best_order: list[int] = []
	index = 0
	while index < n:
		if _is_anchor(activities[index]):
			best_order.append(index)
			index += 1
			continue

		start = index
		while index < n and not _is_anchor(activities[index]):
			index += 1
		segment = list(range(start, index))

		if len(segment) <= 1 or len(segment) > MAX_SEGMENT_SIZE:
			best_order.extend(segment)
			continue

		prev_anchor = start - 1 if start > 0 and _has_coords(activities[start - 1]) else None
		next_anchor = index if index < n and _has_coords(activities[index]) else None

		best_perm = tuple(segment)
		best_cost = _segment_cost(best_perm, durations, prev_anchor, next_anchor)
		for perm in permutations(segment):
			cost = _segment_cost(perm, durations, prev_anchor, next_anchor)
			if cost < best_cost:
				best_cost = cost
				best_perm = perm

		best_order.extend(best_perm)

	original_order = list(range(n))
	if best_order == original_order:
		return None

	original_cost = _route_cost(original_order, durations, activities)
	best_cost = _route_cost(best_order, durations, activities)
	if math.isinf(original_cost) or math.isinf(best_cost):
		return None

	saved_seconds = original_cost - best_cost
	if saved_seconds < MIN_SAVING_MINUTES * 60:
		return None

	return RouteSuggestion(
		order=best_order,
		saved_minutes=round(saved_seconds / 60),
	)


def compute_legs(
	durations: Sequence[Sequence[float | None]] | None,
	distances: Sequence[Sequence[float | None]] | None,
) -> list[Leg | None]:
	"""Build consecutive travel legs from aligned duration (s) and distance (m) matrices."""
	if not durations or not distances or len(durations) < 2 or len(distances) != len(durations):
		return []

	legs: list[Leg | None] = []
	for i in range(len(durations) - 1):
		sec = durations[i][i + 1]
		meters = distances[i][i + 1]
		if sec is None or meters is None:
			legs.append(None)
		else:
			legs.append(Leg(minutes=round(sec / 60), km=round(meters / 1000, 1)))
	return legs


def _reindex_matrix(
	matrix: Sequence[Sequence[float | None]] | None,
	order: Sequence[int],
) -> list[list[float | None]] | None:
	if matrix is None:
		return None
	return [[matrix[i][j] for j in order] for i in order]


_LEADING_TIME = re.compile(r"^(\s*)\d{1,2}[:hH]\d{2}(?!\d)")


def _retime_description(description: str, old_start, new_start) -> str:
	"""The description is the planner's line, which starts with the old time; keep it in sync."""
	if not old_start or not new_start or old_start == new_start:
		return description
	return _LEADING_TIME.sub(lambda m: m.group(1) + new_start.strftime("%H:%M"), description, count=1)


def apply_order(day: ItineraryDay, order: Sequence[int]) -> ItineraryDay:
	"""Reorder day activities while keeping each time slot in place, and recompute legs."""
	if len(order) != len(day.activities):
		raise ValueError("Order length must match the number of activities in the day.")

	old_activities = list(day.activities)
	old_slots = [(activity.start_time, activity.end_time) for activity in old_activities]
	day.activities = [
		replace(
			old_activities[old_idx],
			start_time=old_slots[new_pos][0],
			end_time=old_slots[new_pos][1],
			description=_retime_description(
				old_activities[old_idx].description,
				old_activities[old_idx].start_time,
				old_slots[new_pos][0],
			),
		)
		for new_pos, old_idx in enumerate(order)
	]
	day.duration_matrix = _reindex_matrix(day.duration_matrix, order)
	day.distance_matrix = _reindex_matrix(day.distance_matrix, order)
	day.legs = compute_legs(day.duration_matrix, day.distance_matrix)
	day.suggestion = None
	apply_timing_check(day)
	return day


def _min_stay_minutes(activity: ItineraryActivity) -> int:
	return MIN_STAY_MEAL_MINUTES if activity.is_meal else MIN_STAY_SIGHT_MINUTES


def _round_up_5(minutes: int) -> int:
	return int(math.ceil(minutes / 5) * 5)


def _format_duration_vi(minutes: int) -> str:
	if minutes < 60:
		return f"{minutes} phút"
	hours, rem = divmod(minutes, 60)
	if rem == 0:
		return f"{hours} giờ"
	return f"{hours} giờ {rem} phút"


def _activity_push_label(activity: ItineraryActivity) -> str:
	lowered = activity.title.strip().lower()
	if lowered.startswith("ăn sáng"):
		return "giờ ăn sáng"
	if lowered.startswith("ăn trưa"):
		return "giờ ăn trưa"
	if lowered.startswith("ăn tối"):
		return "giờ ăn tối"
	return f"“{activity.title.strip()}”"


def _half_day_key(start_time: time) -> str:
	minutes = start_time.hour * 60 + start_time.minute
	if minutes < 12 * 60:
		return "morning"
	if minutes < 18 * 60:
		return "afternoon"
	return "evening"


_HALF_DAY_LABELS = (
	("morning", "Buổi sáng"),
	("afternoon", "Buổi chiều"),
	("evening", "Buổi tối"),
)


def apply_timing_check(day: ItineraryDay, start_index: int = 0) -> list[str]:
	"""Push overlapping start times at/after start_index and populate day.warnings."""
	activities = day.activities
	legs = day.legs
	has_known_leg = any(leg is not None for leg in legs)
	warnings: list[str] = []

	if has_known_leg and len(activities) >= 2:
		prev_idx: int | None = None
		prev_start_min: int | None = None
		accumulated_leg = 0
		for idx, act in enumerate(activities):
			if act.start_time is None:
				if idx < len(legs) and legs[idx] is not None:
					accumulated_leg += legs[idx].minutes
				continue
			cur_min = act.start_time.hour * 60 + act.start_time.minute
			if idx >= start_index and prev_idx is not None and prev_start_min is not None:
				needed = prev_start_min + _min_stay_minutes(activities[prev_idx]) + accumulated_leg
				if cur_min < needed:
					clamped = needed > _MAX_DAY_MINUTES
					pushed_min = min(_MAX_DAY_MINUTES, _round_up_5(needed))
					if pushed_min > cur_min:
						old_start = act.start_time
						new_start = time(pushed_min // 60, pushed_min % 60)
						act.start_time = new_start
						act.description = _retime_description(act.description, old_start, new_start)
						cur_min = pushed_min
						warnings.append(
							f"Đã lùi {_activity_push_label(act)} sang {new_start.strftime('%H:%M')} để kịp đường đi"
						)
					if clamped:
						warnings.append(
							f"Đã chạm mốc 23:55 ở {_activity_push_label(act)}, lịch có thể bị trùng giờ"
						)
			prev_idx = idx
			prev_start_min = cur_min
			accumulated_leg = legs[idx].minutes if idx < len(legs) and legs[idx] is not None else 0

		riding_by_half: dict[str, int] = {"morning": 0, "afternoon": 0, "evening": 0}
		for idx in range(min(len(legs), len(activities) - 1)):
			leg = legs[idx]
			if leg is None:
				continue
			anchor_time = activities[idx].start_time or activities[idx + 1].start_time
			if anchor_time is None:
				continue
			riding_by_half[_half_day_key(anchor_time)] += leg.minutes

		riding_warnings = [
			f"{label} đi đường khoảng {_format_duration_vi(riding_by_half[key])}"
			for key, label in _HALF_DAY_LABELS
			if riding_by_half[key] > HALF_DAY_RIDING_WARN_MINUTES
		]
		warnings = riding_warnings + warnings

	day.warnings = warnings
	return warnings
