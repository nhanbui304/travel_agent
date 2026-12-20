"""Shared route calculation for a single itinerary day."""

from travel_agent.models.itinerary import ItineraryDay
from travel_agent.services.route_optimizer import (
	apply_timing_check,
	compute_legs,
	suggest_order,
)
from travel_agent.services.routing_service import RoutingService


def refresh_day_routes(
	day: ItineraryDay,
	destination: str,
	transport: str,
	routing: RoutingService,
	*,
	geocode_missing: bool = True,
	clear_coords_on_failure: bool = False,
	keep_before_index: int | None = None,
) -> None:
	if geocode_missing:
		for activity in day.activities:
			if activity.lat is not None and activity.lon is not None:
				continue
			query = activity.location or activity.title
			coords = routing.geocode(query, destination)
			if coords is not None:
				activity.lat, activity.lon = coords

	valid_indices = [
		i
		for i, activity in enumerate(day.activities)
		if activity.lat is not None and activity.lon is not None
	]
	if len(valid_indices) < 2:
		day.suggestion = None
		day.legs = []
		day.duration_matrix = None
		day.distance_matrix = None
		day.warnings = []
		return

	coords_list = [
		(day.activities[i].lat, day.activities[i].lon)
		for i in valid_indices
	]
	result = routing.matrix(coords_list, transport)
	if result is None:
		# The planning workflow drops geocoder guesses it could not route; edits from chat
		# keep their Google Maps pins and only go without legs.
		if clear_coords_on_failure:
			for activity in day.activities:
				activity.lat = None
				activity.lon = None
		return

	sub_durations, sub_distances = result
	n = len(day.activities)
	full_durations: list[list[float | None]] = [[None] * n for _ in range(n)]
	full_distances: list[list[float | None]] = [[None] * n for _ in range(n)]
	for r, src_idx in enumerate(valid_indices):
		for c, dst_idx in enumerate(valid_indices):
			full_durations[src_idx][dst_idx] = sub_durations[r][c]
			full_distances[src_idx][dst_idx] = sub_distances[r][c]

	day.duration_matrix = full_durations
	day.distance_matrix = full_distances
	day.legs = compute_legs(full_durations, full_distances)
	day.suggestion = suggest_order(day.activities, full_durations)
	apply_timing_check(day, start_index=keep_before_index or 0)
