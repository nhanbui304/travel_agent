"""How long it takes by metro or bus and on foot, worked out from the distance alone.

The routing service has no timetables. The web page links to Google Maps for the real ones.
"""

import math

from travel_agent.models.itinerary import Leg

Point = tuple[float, float]

ROAD_FACTOR = 1.3
# Kept the same as WALK_KM in web/lib/directions.ts.
WALK_KM = 1.2
_WALK_KM_PER_HOUR = 4.5
_RIDE_KM_PER_HOUR = 30.0
# Getting to the station, waiting and coming up again.
_AROUND_THE_RIDE_MINUTES = 12


def road_km(a: Point, b: Point) -> float:
	"""The straight line, plus what streets usually add to it."""
	lat = math.radians((a[0] + b[0]) / 2)
	x = math.radians(b[1] - a[1]) * math.cos(lat)
	y = math.radians(b[0] - a[0])
	return 6371 * math.hypot(x, y) * ROAD_FACTOR


def estimate_transit(a: Point, b: Point) -> Leg:
	km = round(road_km(a, b), 1)
	if km <= WALK_KM:
		return Leg(minutes=round(km / _WALK_KM_PER_HOUR * 60), km=km)
	return Leg(minutes=round(_AROUND_THE_RIDE_MINUTES + km / _RIDE_KM_PER_HOUR * 60), km=km)
