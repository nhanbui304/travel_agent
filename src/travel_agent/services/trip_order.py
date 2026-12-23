"""Put the stops of a whole trip in an order that does not go back and forth.

The hours of each day stay as they are. Stops change places between them, also from one day to another.
"""

from collections.abc import Collection
import copy
from dataclasses import dataclass
import math
import random
import re

from travel_agent.models.itinerary import Itinerary, ItineraryActivity
from travel_agent.models.place import normalize_name
from travel_agent.services.plan_builder import Candidate, meal_candidates, meal_title
from travel_agent.services.plan_edit import (
	DARK_MINUTES,
	DEFAULT_STAY_MINUTES,
	EditContext,
	EditError,
	_hours_problem,
	_minutes,
	_place_stop,
	_run,
	_stay,
	ensure_ids,
	load_days,
	meal_label,
	weekday_of,
)
from travel_agent.services.travel_times import estimate

# Less than this is not worth a different plan.
WORTH_MINUTES = 10
# A stop changes places only when that saves something, and leaves its day only when that saves more than this.
OTHER_DAY_MINUTES = 3
OTHER_HOUR_MINUTES = 0.5
# An hour that is given to a visit is mostly needed, though it can be a bit shorter.
NEEDED_PART = 0.7
LONGEST_VISIT = 240
# How much later than before a day may end.
LATER_MINUTES = 30
SWAPS = 25_000
TRIES = 6
# The work grows with the square of this.
MAX_STOPS = 200
# A restaurant with a lower rating is not worth being near.
GOOD_RATING = 4.0
MAX_RATING_LOSS = 0.4
# Minutes of detour that one whole star, and one article that names the place, are worth.
STAR_MINUTES = 10
MENTION_MINUTES = 4
_MEAL_KEYS = {"Ăn sáng": "breakfast", "Ăn trưa": "lunch", "Ăn tối": "dinner"}
# Titles about an hour, the way there and back, or whatever else is around.
_OWN_HOUR = re.compile(
	r"\b(hoang hon|binh minh|san may|mat troi (lan|moc)|sunset|sunrise|ve dem|ban dem|buoi toi"
	r"|khach san|homestay|resort|nhan phong|tra phong|san bay|ben xe|nha ga|ga tau|ben tau|don khach|len xe|len tau"
	r"|khu vuc|gan do|gan day|quanh day|ket thuc|chia tay|bat dau)\b"
)


@dataclass(frozen=True)
class TripArrangement:
	order: list[list[str]]
	saved_minutes: int
	saved_km: float
	total_minutes: int
	estimated: bool
	itinerary: Itinerary


def _may_move(stop: ItineraryActivity, keep: Collection[str]) -> bool:
	if stop.locked or stop.id in keep or stop.lat is None or stop.lon is None:
		return False
	return not _OWN_HOUR.search(normalize_name(stop.title))


def _meal_of(stop: ItineraryActivity) -> str:
	if label := meal_label(stop.title):
		return label
	start = _minutes(stop.start_time) if stop.start_time else 12 * 60
	return "Ăn sáng" if start < 10 * 60 + 30 else "Ăn trưa" if start < 15 * 60 else "Ăn tối"


def _family(stop: ItineraryActivity) -> str:
	"""Only stops of one family change places."""
	if stop.is_meal:
		return _meal_of(stop)
	return "food" if stop.category == "food" else "visit"


class _Slots:
	"""The stops of a trip as numbers. A slot has the number of the stop that is there now."""

	def __init__(self, itinerary: Itinerary, context: EditContext, keep: Collection[str]):
		self.stops = [stop for day in itinerary.days for stop in day.activities]
		self.day = [n for n, day in enumerate(itinerary.days) for _ in day.activities]
		self.weekday = [weekday_of(itinerary, itinerary.days[n].day_number) for n in self.day]
		self.start = [_minutes(stop.start_time) if stop.start_time else None for stop in self.stops]
		self.context = context
		self.minutes = [[self._travel(a, b) for b in self.stops] for a in self.stops]
		self.next: list[int | None] = [None] * len(self.stops)
		self.before: list[int | None] = [None] * len(self.stops)
		last = None
		for slot, stop in enumerate(self.stops):
			if stop.lat is None or stop.lon is None:
				continue
			if last is not None and self.day[last] == self.day[slot]:
				self.next[last], self.before[slot] = slot, last
			last = slot
		self.needs = [self._needs(slot) for slot in range(len(self.stops))]
		free = [slot for slot, stop in enumerate(self.stops) if _may_move(stop, keep)]
		self.fits = {(stop, slot) for stop in free for slot in free if self._fits(stop, slot)}
		self.pairs = [
			(a, b) for a in free for b in free if a < b and _family(self.stops[a]) == _family(self.stops[b])
		]

	def _travel(self, a: ItineraryActivity, b: ItineraryActivity) -> int:
		leg = self.context.travel.legs([a, b], self.context.transport)[0][0]
		return leg.minutes if leg else 0

	def _gap(self, slot: int) -> int | None:
		after = self.next[slot]
		if after is None or self.start[slot] is None or self.start[after] is None:
			return None
		return self.start[after] - self.start[slot]

	def _needs(self, slot: int) -> float:
		"""How long this stop takes. Without an end, the time that the plan leaves for it says so."""
		stop, gap = self.stops[slot], self._gap(slot)
		if stop.end_time is not None or stop.is_meal or gap is None:
			return _stay(stop)
		left = gap - self.minutes[slot][self.next[slot]]
		return max(DEFAULT_STAY_MINUTES, min(LONGEST_VISIT, left) * NEEDED_PART)

	def _fits(self, stop: int, slot: int) -> bool:
		if stop == slot:
			return True
		mine, there = self.stops[stop], self.stops[slot]
		if _family(mine) != _family(there):
			return False
		# A day keeps its mix of sights and cafés.
		if mine.category != there.category and self.day[stop] != self.day[slot]:
			return False
		if (self.start[stop] is None) != (self.start[slot] is None):
			return False
		if self.start[slot] is None:
			return True
		if (self.start[stop] >= DARK_MINUTES) != (self.start[slot] >= DARK_MINUTES):
			return False
		tried = copy.copy(mine)
		tried.start_time, tried.end_time = there.start_time, None
		hours = self.context.hours.get(mine.place_id or "")
		return _hours_problem(tried, hours, self.weekday[slot]) is None

	def cost(self, order: list[int], slots: Collection[int]) -> float:
		"""Travel after these slots, time that is missing there, and stops that left their day."""
		total = 0.0
		for slot in slots:
			stop, after = order[slot], self.next[slot]
			if self.day[stop] != self.day[slot]:
				total += OTHER_DAY_MINUTES
			elif stop != slot:
				total += OTHER_HOUR_MINUTES
			if after is None:
				continue
			travel, gap = self.minutes[stop][order[after]], self._gap(slot)
			total += travel
			if gap is not None:
				total += max(0.0, self.needs[stop] + travel - gap)
		return total

	def search(self, fits: set[tuple[int, int]], seed: int) -> list[int]:
		"""Swap stops at random, less and less often for the worse, and return the best order seen."""
		order = list(range(len(self.stops)))
		if not self.pairs:
			return order
		chance = random.Random(seed)
		current = best_cost = self.cost(order, range(len(order)))
		best = list(order)
		for turn in range(SWAPS):
			a, b = chance.choice(self.pairs)
			if (order[a], b) not in fits or (order[b], a) not in fits:
				continue
			near = {slot for slot in (a, b, self.before[a], self.before[b]) if slot is not None}
			old = self.cost(order, near)
			order[a], order[b] = order[b], order[a]
			change = self.cost(order, near) - old
			heat = 20 * (1 - turn / SWAPS) ** 2 + 0.1
			if change > 0 and chance.random() >= math.exp(-change / heat):
				order[a], order[b] = order[b], order[a]
				continue
			current += change
			if current < best_cost - 1e-6:
				best, best_cost = list(order), current
		return best

	def ids(self, order: list[int], days: int) -> list[list[str]]:
		found: list[list[str]] = [[] for _ in range(days)]
		for slot, stop in enumerate(order):
			found[self.day[slot]].append(self.stops[stop].id)
		return found


def _ends(itinerary: Itinerary) -> list[int]:
	return [
		max((_minutes(stop.start_time) + _stay(stop) for stop in day.activities if stop.start_time), default=0)
		for day in itinerary.days
	]


def _km(itinerary: Itinerary) -> float:
	return sum(leg.km for day in itinerary.days for leg in day.legs if leg)


def arrange_trip(
	itinerary: Itinerary, context: EditContext, keep: Collection[str] = frozenset()
) -> TripArrangement | None:
	"""A shorter way through the whole trip that causes no new problem. None when it is not worth changing.

	keep: ids of stops that stay where they are, such as booked ones.
	"""
	if sum(len(day.activities) for day in itinerary.days) > MAX_STOPS:
		raise EditError("Chuyến này nhiều điểm quá, hãy sắp lại từng ngày.")
	before = ensure_ids(copy.deepcopy(itinerary))
	now = [[stop.id for stop in day.activities] for day in before.days]
	load_days([day.activities for day in before.days], context)
	slots = _Slots(before, context, keep)

	def run(order: list[list[str]]):
		return _run(before, {"type": "arrange_trip", "days": order}, context)

	first = run(now)
	allowed, ends = first.problems.keys(), _ends(first.itinerary)
	day_of = {stop.id: slots.day[slot] for slot, stop in enumerate(slots.stops)}
	fits = set(slots.fits)
	for seed in range(TRIES):
		order = slots.search(fits, seed)
		ids = slots.ids(order, len(before.days))
		if ids == now:
			return None
		by_id = {stop.id: stop for stop in slots.stops}
		load_days([[by_id[stop_id] for stop_id in day] for day in ids], context)
		tried = run(ids)
		where = {stop_id: day for day, stop_ids in enumerate(ids) for stop_id in stop_ids}
		numbers = {day.day_number: n for n, day in enumerate(before.days)}
		bad = {where[key[1]] if key[1] in where else numbers[key[1]] for key in tried.problems.keys() - allowed}
		bad |= {n for n, end in enumerate(_ends(tried.itinerary)) if end > ends[n] + LATER_MINUTES}
		if not bad:
			# Real travel times may have come in since.
			first = run(now)
			saved = first.minutes - tried.minutes
			if saved < WORTH_MINUTES:
				return None
			km = round(_km(first.itinerary) - _km(tried.itinerary), 1)
			return TripArrangement(ids, saved, km, tried.minutes, first.estimated or tried.estimated, tried.itinerary)
		fits -= {(stop, slot) for slot, stop in enumerate(order) if slots.day[slot] in bad and stop != slot}
	return None


def put_in_order(itinerary: Itinerary, candidates: list[Candidate], context: EditContext) -> Itinerary:
	"""A new trip with near places together and restaurants on the way."""
	found = arrange_trip(itinerary, context)
	itinerary = found.itinerary if found else ensure_ids(copy.deepcopy(itinerary))
	nearer_meals(itinerary, candidates, context)
	found = arrange_trip(itinerary, context)
	return found.itinerary if found else itinerary


def nearer_meals(itinerary: Itinerary, candidates: list[Candidate], context: EditContext) -> None:
	"""Give a restaurant far off the way up for a good one near the stops around it. Changes the trip itself."""
	candidates = [cand for cand in candidates if cand.place and cand.place.lat is not None and cand.rating is not None]
	mentions = {cand.place.place_id: cand.mentions for cand in candidates}
	planned = {stop.place_id for day in itinerary.days for stop in day.activities if stop.place_id}
	used = {cand.ref for cand in candidates if cand.place.place_id in planned}
	for day in itinerary.days:
		weekday = weekday_of(itinerary, day.day_number)
		for index, stop in enumerate(day.activities):
			if not stop.is_meal or stop.locked or stop.lat is None or stop.lon is None:
				continue
			around = [
				(other.lat, other.lon)
				for other in day.activities[max(0, index - 1) : index + 2]
				if other is not stop and other.lat is not None and other.lon is not None
			]
			if not around:
				continue

			def detour(point: tuple[float, float]) -> int:
				there = sum(estimate(point, other, context.transport).minutes for other in around)
				return there - (estimate(*around, context.transport).minutes if len(around) == 2 else 0)

			def score(minutes: int, rating: float | None, named: int) -> float:
				return minutes - STAR_MINUTES * (rating or GOOD_RATING) - MENTION_MINUTES * min(named, 3)

			now = detour((stop.lat, stop.lon))
			found = []
			for cand in meal_candidates(candidates, _MEAL_KEYS[_meal_of(stop)], used):
				minutes = detour((cand.place.lat, cand.place.lon))
				if now - minutes < WORTH_MINUTES or cand.rating < max(GOOD_RATING, (stop.rating or 0) - MAX_RATING_LOSS):
					continue
				if _hours_problem(_place_stop(cand.place, stop), cand.place.hours, weekday) is None:
					found.append((score(minutes, cand.rating, cand.mentions), cand.ref, cand))
			if not found:
				continue
			best_score, _, best = min(found, key=lambda item: item[:2])
			if best_score < score(now, stop.rating, mentions.get(stop.place_id, 0)):
				day.activities[index] = _place_stop(best.place, stop)
				day.activities[index].title = meal_title(_MEAL_KEYS[_meal_of(stop)], best)
				used.add(best.ref)
