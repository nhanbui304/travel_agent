"""Fit the rest of a day in when the traveller is running late.

Stays get shorter first. A stop is only given up when what is left still cannot be done, and then
another day is looked for. Meals, locked and booked stops, and stops marked "must" are never given up.
"""

from collections.abc import Collection
import copy
from dataclasses import dataclass, replace
from datetime import time
from itertools import combinations
import math

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.services.opening_hours import open_ranges
from travel_agent.services.plan_edit import (
	DARK_MINUTES,
	LAST_MINUTE,
	LATE_END_MINUTES,
	MAX_STOPS_PER_DAY,
	EditContext,
	EditError,
	_clock,
	_find,
	_get_day,
	_hours_problem,
	_length,
	_meal_problem,
	_minutes,
	_night_start,
	_problems,
	_run,
	_stay,
	_text,
	_travel,
	ensure_ids,
	load_days,
	meal_label,
	weekday_of,
)

# A stay is cut to no less than this part of it, and never below MIN_STAY.
SHORTEST = 2 / 3
MIN_STAY = 30
BREAKFAST_GAP = 90
MAX_DROPPED = 3
# One stop more is given up for a day without a problem, but not two for one problem.
PROBLEM_COST = 1.5
DAYS_AHEAD = 4
# More travel than this on the other day is a detour nobody would make.
MAX_DETOUR = 45


@dataclass(frozen=True)
class LateStop:
	id: str
	title: str
	start_time: time | None
	stay_minutes: int
	old_start: time | None
	old_stay: int


@dataclass(frozen=True)
class Dropped:
	id: str
	title: str
	# None: no later day has room, so it waits among the other places.
	day: int | None = None
	index: int | None = None
	start_time: time | None = None


@dataclass(frozen=True)
class Late:
	stops: list[LateStop]
	dropped: list[Dropped]
	problems: list[str]
	estimated: bool


@dataclass(frozen=True)
class _Walk:
	stops: list[LateStop]
	problems: dict[tuple, str]
	behind: int


def _five(minutes: float) -> int:
	return math.ceil(minutes / 5) * 5


def _dark(stop: ItineraryActivity, context: EditContext, weekday: int | None) -> bool:
	"""A sight that is reached after dark, unless its hours say that it is open then."""
	if stop.category != "sight" or stop.is_meal or not stop.start_time or _minutes(stop.start_time) < DARK_MINUTES:
		return False
	known = weekday is not None and open_ranges(context.hours.get(stop.place_id or ""), weekday) is not None
	return not known and _night_start(stop) is None


def _at(stop: ItineraryActivity, start: int, stay: int) -> ItineraryActivity:
	return replace(stop, start_time=_clock(start), end_time=_clock(start + stay))


class _Day:
	"""What is left of the day, and what it looks like without some of it."""

	def __init__(self, stops: list[ItineraryActivity], start: int, keep: Collection[str], context: EditContext, weekday):
		self.stops, self.start, self.context, self.weekday = stops, start, context, weekday
		self.fixed = {stop.id for stop in stops if stop.locked or stop.id in keep}
		self.estimated = False
		self.minutes: dict[tuple[str, str], int] = {}
		for i, a in enumerate(stops):
			for b in stops[i + 1 :]:
				(leg,), estimated = context.travel.legs([a, b], context.transport)
				self.minutes[a.id, b.id] = leg.minutes if leg else 0
				self.estimated = self.estimated or estimated

	def walk(self, without: Collection[str] = ()) -> _Walk:
		stops = [stop for stop in self.stops if stop.id not in without]
		found: list[LateStop] = []
		problems: dict[tuple, str] = {}
		free = self.start
		behind = end = 0
		for index, stop in enumerate(stops):
			following = stops[index + 1] if index + 1 < len(stops) else None
			arrives = free + (self.minutes[stops[index - 1].id, stop.id] if index else 0)
			full = _stay(stop)
			if stop.start_time is None:
				found.append(LateStop(stop.id, stop.title, None, full, None, full))
				free = arrives
				continue
			planned = _minutes(stop.start_time)
			begin, stay = max(min(_five(arrives), LAST_MINUTE), planned), full
			if stop.id in self.fixed and arrives > planned:
				problems["late", stop.id] = (
					f"Không kịp tới {stop.title} lúc {_text(planned)}, trễ khoảng {_length(_five(arrives - planned))}"
				)
			shortest = full
			if stop.id not in self.fixed and not stop.is_meal:
				shortest = min(full, max(MIN_STAY, _five(full * SHORTEST)))
			if following and following.start_time:
				over = begin + stay + self.minutes[stop.id, following.id] - _minutes(following.start_time)
				stay = max(shortest, stay - _five(max(0, over)))
			hours = self.context.hours.get(stop.place_id or "")
			closed = _hours_problem(_at(stop, begin, stay), hours, self.weekday)
			if closed and stay > shortest and not _hours_problem(_at(stop, begin, shortest), hours, self.weekday):
				closed, stay = None, shortest
			there = _at(stop, begin, stay)
			if closed:
				problems["closed", stop.id] = closed
			if index == 0 and stop.is_meal and meal_label(stop.title) == "Ăn sáng":
				# They are late for it already; what matters is whether they are hungry again by lunch.
				lunch = next((one for one in stops[1:] if one.is_meal and one.start_time), None)
				if lunch and _minutes(lunch.start_time) - begin - stay < BREAKFAST_GAP:
					problems["meal", stop.id] = (
						f"Ăn sáng lúc {_text(begin)} thì sát bữa trưa. Muốn bỏ qua bữa này, chọn điểm kế tiếp ở mục Bạn đang tới"
					)
			elif meal := _meal_problem(there, self.context.meal_times):
				problems["meal", stop.id] = meal
			if _dark(there, self.context, self.weekday):
				problems["dark", stop.id] = f"Tới {stop.title} lúc {_text(begin)} thì trời đã tối"
			free = begin + stay
			end = max(end, free)
			behind += begin - planned
			# A locked stop keeps the hour it has in the plan, even when nobody can be there.
			shown = planned if stop.locked else begin
			found.append(LateStop(stop.id, stop.title, _clock(shown), stay, stop.start_time, full))
		if end > LATE_END_MINUTES:
			problems["day_end",] = f"Ngày này kết thúc lúc {_text(end)}, khá muộn"
		return _Walk(found, problems, behind)


def _known(stop: ItineraryActivity) -> float:
	return math.log10((stop.reviews or 0) + 1)


def catch_up(
	itinerary: Itinerary,
	number: int,
	next_id: str,
	start: time,
	context: EditContext,
	keep: Collection[str] = frozenset(),
	must: Collection[str] = frozenset(),
	last_minute: int | None = None,
) -> Late:
	"""The rest of this day when the traveller only gets to `next_id` at `start`.

	`keep` are booked stops, which are as fixed as locked ones. `must` are more stops that may not be given up.
	`last_minute` is when they leave for the airport on the last day.
	"""
	before = ensure_ids(copy.deepcopy(itinerary))
	day = _get_day(before, number)
	found_day, first = _find(before, next_id)
	planned = day.activities[first].start_time if found_day is day else None
	if planned is None:
		raise EditError("Hãy chọn một điểm có giờ trong ngày này.")
	if start <= planned:
		raise EditError(f"Giờ này chưa trễ so với lịch: {day.activities[first].title} hẹn lúc {_text(_minutes(planned))}.")
	left = day.activities[first:]
	context.travel.load(day.activities, context.transport)
	weekday = weekday_of(before, number)

	# What was wrong with the plan before is not the fault of being late.
	usual = _Day(left, _minutes(planned), keep, context, weekday).walk().problems.keys()
	rest = _Day(left, _minutes(start), keep, context, weekday)
	may_go = [
		stop
		for stop in left
		if not (stop.is_meal or stop.must or stop.id in must or stop.id in rest.fixed)
	]

	def cost(gone: tuple[ItineraryActivity, ...], walk: _Walk) -> tuple:
		new = len(walk.problems.keys() - usual)
		return len(gone) + PROBLEM_COST * new, sum(_known(stop) for stop in gone), walk.behind

	choices = [
		(gone, rest.walk({stop.id for stop in gone}))
		for count in range(min(MAX_DROPPED, len(may_go), len(left) - 1) + 1)
		for gone in combinations(may_go, count)
	]
	gone, best = min(choices, key=lambda choice: cost(*choice))
	late = Late(
		best.stops,
		[Dropped(stop.id, stop.title) for stop in gone],
		[text for key, text in best.problems.items() if key not in usual],
		rest.estimated,
	)
	return _find_other_days(before, number, late, context, last_minute) if gone else late


def _find_other_days(
	before: Itinerary, number: int, late: Late, context: EditContext, last_minute: int | None
) -> Late:
	"""Give each dropped stop the later day where it fits best, if there is one."""
	stops = {stop.id: stop for stop in _get_day(before, number).activities}
	days = [
		day
		for day in before.days
		if number < day.day_number <= number + DAYS_AHEAD and len(day.activities) + len(late.dropped) <= MAX_STOPS_PER_DAY
	]
	gone = [stops[stop.id] for stop in late.dropped if stops[stop.id].lat is not None]
	if not days or not gone:
		return late
	load_days([[*day.activities, *gone] for day in days], context)

	def end(day: ItineraryDay) -> int:
		return max((_minutes(stop.start_time) + _stay(stop) for stop in day.activities if stop.start_time), default=0)

	def dark(day: ItineraryDay) -> set[str]:
		weekday = weekday_of(before, day.day_number)
		return {stop.id for stop in day.activities if _dark(stop, context, weekday)}

	placed = list(late.dropped)
	for position, stop in enumerate(late.dropped):
		if stops[stop.id].lat is None:
			continue
		now = _run(before, late_op(number, replace(late, dropped=placed)), context).itinerary
		options = []
		for target in (day for day in now.days if day.day_number in {day.day_number for day in days}):
			target.legs, _ = context.travel.legs(target.activities, context.transport)
			old = _problems(now, [target.day_number], context).keys()
			leaves = last_minute if target.day_number == len(before.days) else None
			# Nobody goes anywhere before breakfast.
			first = 1 if target.activities and target.activities[0].is_meal else 0
			for index in range(first, len(target.activities) + 1):
				tried = placed.copy()
				tried[position] = replace(stop, day=target.day_number, index=index)
				after = _run(before, late_op(number, replace(late, dropped=tried)), context).itinerary
				new = _get_day(after, target.day_number)
				detour = _travel(after, [target.day_number]) - _travel(now, [target.day_number])
				if (
					detour > MAX_DETOUR
					or (leaves is not None and end(new) > max(leaves, end(target)))
					or _problems(after, [target.day_number], context).keys() - old
					or dark(new) - dark(target)
				):
					continue
				there = next(one for one in new.activities if one.id == stop.id)
				options.append((detour + end(new) - end(target), target.day_number, index, there.start_time))
		if options:
			_, day, index, at = min(options, key=lambda option: option[:3])
			placed[position] = replace(stop, day=day, index=index, start_time=at)
	# A later one can have moved an earlier one a little.
	after = _run(before, late_op(number, replace(late, dropped=placed)), context).itinerary
	starts = {stop.id: stop.start_time for day in after.days for stop in day.activities}
	return replace(late, dropped=[replace(one, start_time=starts[one.id]) if one.day else one for one in placed])


def late_op(number: int, late: Late) -> dict:
	"""The edit that does what was shown."""
	return {
		"type": "late",
		"day": number,
		"stops": [
			{
				"id": stop.id,
				"start_time": stop.start_time and stop.start_time.strftime("%H:%M"),
				"stay_minutes": stop.stay_minutes,
			}
			for stop in late.stops
		],
		"dropped": [{"id": stop.id, "day": stop.day, "index": stop.index} for stop in late.dropped],
	}
