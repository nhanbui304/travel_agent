"""Travel times between stops, remembered so a drag does not ask the routing service again."""

from collections.abc import Sequence
import threading

from travel_agent.models.itinerary import ItineraryActivity, Leg
from travel_agent.services.transit import estimate_transit, road_km

Point = tuple[float, float]

_MAX_REMEMBERED = 20_000
# OpenRouteService answers for up to 3500 pairs at once.
MAX_POINTS = 50
_KM_PER_HOUR = {"walk": 4.5, "motorbike": 25.0, "car": 25.0, "taxi": 25.0}


def _point(activity: ItineraryActivity) -> Point | None:
	if activity.lat is None or activity.lon is None:
		return None
	return round(activity.lat, 5), round(activity.lon, 5)


def estimate(a: Point, b: Point, transport: str) -> Leg:
	if transport == "transit":
		return estimate_transit(a, b)
	km = road_km(a, b)
	speed = _KM_PER_HOUR.get(transport, 25.0)
	return Leg(minutes=round(km / speed * 60), km=round(km, 1))


class TravelTimes:
	def __init__(self, routing) -> None:
		self._routing = routing
		self._known: dict[tuple[str, Point, Point], Leg] = {}
		self._lock = threading.Lock()

	def load(self, activities: Sequence[ItineraryActivity], transport: str) -> None:
		"""Fetch every pair among these stops in one request, unless all are known."""
		points = list(dict.fromkeys(p for p in map(_point, activities) if p))
		missing = any(
			(transport, a, b) not in self._known for a in points for b in points if a != b
		)
		if len(points) < 2 or not missing:
			return
		result = self._routing.matrix(points, transport)
		if result is None:
			return
		durations, distances = result
		with self._lock:
			if len(self._known) > _MAX_REMEMBERED:
				self._known.clear()
			for i, a in enumerate(points):
				for j, b in enumerate(points):
					if a != b and durations[i][j] is not None and distances[i][j] is not None:
						self._known[(transport, a, b)] = Leg(
							minutes=round(durations[i][j] / 60), km=round(distances[i][j] / 1000, 1)
						)

	def legs(
		self, activities: Sequence[ItineraryActivity], transport: str
	) -> tuple[list[Leg | None], bool]:
		"""Legs between neighbours, and whether any of them is only an estimate."""
		legs: list[Leg | None] = []
		estimated = transport == "transit"
		for first, second in zip(activities, activities[1:]):
			a, b = _point(first), _point(second)
			if a is None or b is None:
				legs.append(None)
			elif a == b:
				legs.append(Leg(minutes=0, km=0.0))
			else:
				leg = self._known.get((transport, a, b))
				if leg is None:
					leg = estimate(a, b, transport)
					estimated = True
				legs.append(leg)
		return legs, estimated
