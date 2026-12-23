"""Apply one hand-made edit to a trip, fix the times and say whether it was a good idea.

Nothing is saved here and no AI is used, so real trips and the try-out trip share it.
"""

import copy
from dataclasses import dataclass, field
from datetime import time, timedelta
import heapq
from itertools import permutations
import math
import uuid

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay, ItineraryOption
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.opening_hours import night_start, open_ranges
from travel_agent.services.route_optimizer import retime_description
from travel_agent.services.travel_times import MAX_POINTS, TravelTimes
from travel_agent.services.trip_editor import is_real_meal_slot, parse_hhmm

DEFAULT_STAY_MINUTES = 45
DAY_START_MINUTES = 9 * 60
LAST_MINUTE = 23 * 60 + 55
LATE_END_MINUTES = 23 * 60
ROUGHLY = "Vị trí trên bản đồ là gần đúng."
# Most sights are for daylight, so one after this hour counts like this much extra travel.
DARK_MINUTES = 18 * 60
DARK_COST = 45
MEAL_TOLERANCE_MINUTES = 90
GOOD_SAVING_MINUTES = 5
BAD_EXTRA_MINUTES = 15
FOOD_GAP_MINUTES = 120
# 7 stops can be put in 5040 orders.
MAX_ARRANGED = 7
ARRANGE_TRIES = 30
MAX_STOPS_PER_DAY = 25
_MEALS = ("Ăn sáng", "Ăn trưa", "Ăn tối")


class EditError(ValueError):
	"""The edit does not fit the trip. The message is safe to show."""


@dataclass(frozen=True)
class EditContext:
	travel: TravelTimes
	transport: str
	meal_times: tuple[time, time, time]
	hours: dict[str, dict] = field(default_factory=dict)


@dataclass(frozen=True)
class Suggestion:
	day: int
	index: int
	text: str


@dataclass(frozen=True)
class Advice:
	verdict: str  # good | ok | bad
	reasons: list[str]
	suggestion: Suggestion | None = None


@dataclass(frozen=True)
class EditResult:
	itinerary: Itinerary
	advice: Advice | None


@dataclass
class _Outcome:
	itinerary: Itinerary
	days: list[int]
	subject: ItineraryActivity | None
	minutes: int
	problems: dict[tuple, str]
	estimated: bool


def new_stop_id() -> str:
	return uuid.uuid4().hex[:12]


def ensure_ids(itinerary: Itinerary) -> Itinerary:
	"""Give older stops an id. The same saved trip always gets the same ids."""
	seen: set[str] = set()
	for day in itinerary.days:
		for index, activity in enumerate(day.activities):
			if not activity.id or activity.id in seen:
				name = f"{day.day_number}/{index}/{activity.title}/{activity.place_id}"
				activity.id = uuid.uuid5(uuid.NAMESPACE_OID, name).hex[:12]
			seen.add(activity.id)
	return itinerary


def _minutes(value: time) -> int:
	return value.hour * 60 + value.minute


def _clock(minutes: int) -> time:
	return time(*divmod(max(0, min(minutes, 23 * 60 + 59)), 60))


def _text(minutes: int) -> str:
	return _clock(minutes).strftime("%H:%M")


def _length(minutes: int) -> str:
	hours, rest = divmod(minutes, 60)
	return " ".join(([f"{hours} giờ"] if hours else []) + ([f"{rest} phút"] if rest or not hours else []))


def _stay(activity: ItineraryActivity) -> int:
	if activity.start_time and activity.end_time and activity.end_time > activity.start_time:
		return _minutes(activity.end_time) - _minutes(activity.start_time)
	return DEFAULT_STAY_MINUTES


def meal_label(title: str) -> str | None:
	return next((meal for meal in _MEALS if title.lower().startswith(meal.lower())), None)


def weekday_of(itinerary: Itinerary, number: int) -> int | None:
	return (itinerary.start_date + timedelta(days=number - 1)).weekday() if itinerary.start_date else None


def load_days(days: list[list[ItineraryActivity]], context: EditContext) -> None:
	"""Fetch the travel times of a whole trip at once, or day by day when that is too much for one request."""
	stops = [stop for day in days for stop in day]
	if len({(stop.lat, stop.lon) for stop in stops if stop.lat is not None}) <= MAX_POINTS:
		days = [stops]
	for day in days:
		context.travel.load(day, context.transport)


def _set_start(activity: ItineraryActivity, minutes: int) -> None:
	stay = _stay(activity)
	start = min(math.ceil(minutes / 5) * 5, LAST_MINUTE)
	if activity.end_time is not None:
		activity.end_time = _clock(start + stay)
	activity.start_time = _clock(start)


def _get_day(itinerary: Itinerary, number: int) -> ItineraryDay:
	for day in itinerary.days:
		if day.day_number == number:
			return day
	raise EditError("Không tìm thấy ngày này trong lịch.")


def _find(itinerary: Itinerary, stop_id: str) -> tuple[ItineraryDay, int]:
	for day in itinerary.days:
		for index, activity in enumerate(day.activities):
			if activity.id == stop_id:
				return day, index
	raise EditError("Điểm này không còn trong lịch.")


def _arrivals(day: ItineraryDay):
	"""Yield (activity, earliest minute it can start or None)."""
	free_at: int | None = None
	for index, activity in enumerate(day.activities):
		leg = day.legs[index - 1] if index else None
		if free_at is not None and leg is not None:
			free_at += leg.minutes
		yield activity, free_at
		# Read after the caller may have changed this stop's time.
		if activity.start_time is not None:
			free_at = _minutes(activity.start_time) + _stay(activity)


def _fix_times(day: ItineraryDay, placed: str | None, pinned: str | None, day_start: int) -> None:
	for index, (activity, earliest) in enumerate(_arrivals(day)):
		if activity.locked or activity.id == pinned:
			continue
		if activity.id == placed:
			_place(day, index, earliest, day_start)
		elif activity.start_time and earliest is not None and _minutes(activity.start_time) < earliest:
			_set_start(activity, earliest)


def _night_start(activity: ItineraryActivity) -> int | None:
	return night_start(activity.location or activity.title)


def _place(day: ItineraryDay, index: int, earliest: int | None, day_start: int) -> None:
	"""Give the dropped stop its time: right after the one before it."""
	activity = day.activities[index]
	own = _minutes(activity.start_time) if activity.start_time else None
	following = day.activities[index + 1] if index + 1 < len(day.activities) else None
	if activity.is_meal and own is not None and own >= (earliest or 0):
		# A meal keeps its hour when that pushes nobody.
		leg = day.legs[index] if following else None
		leaves = own + _stay(activity) + (leg.minutes if leg else 0)
		if following is None or following.start_time is None or leaves <= _minutes(following.start_time):
			return
	if (opens := _night_start(activity)) is not None:
		_set_start(activity, max(opens, earliest or 0))
	elif index == 0:
		_set_start(activity, day_start)
	elif earliest is not None:
		_set_start(activity, earliest)
	elif own is None:
		_set_start(activity, day_start)


def _meal_problem(activity: ItineraryActivity, meal_times) -> str | None:
	if not activity.is_meal or activity.category == "cafe" or activity.start_time is None:
		return None
	start = _minutes(activity.start_time)
	named = next(
		(i for i, meal in enumerate(_MEALS) if activity.title.lower().startswith(meal.lower())), None
	)
	usual = meal_times if named is None else (meal_times[named],)
	if min(abs(start - _minutes(value)) for value in usual) <= MEAL_TOLERANCE_MINUTES:
		return None
	label = _MEALS[named] if named is not None else "Bữa ăn"
	return f"{label} lúc {_text(start)} lệch xa giờ ăn thường ngày"


def _hours_problem(activity: ItineraryActivity, hours: dict | None, weekday: int | None) -> str | None:
	if activity.start_time is None:
		return None
	start = _minutes(activity.start_time)
	ranges = open_ranges(hours, weekday) if weekday is not None else None
	if ranges is None:
		opens = _night_start(activity)
		if opens is None or start >= opens:
			return None
		return f"{activity.location or activity.title} lúc {_text(start)} còn sớm, chợ đêm thường từ {_text(opens)} mới đông"
	if not ranges:
		return f"{activity.location or activity.title} đóng cửa ngày này"
	current = next(((opens, closes) for opens, closes in ranges if opens <= start < closes), None)
	if current is None:
		later = [opens for opens, _ in ranges if opens > start]
		detail = f"tới {_text(later[0])} mới mở" if later else "đã hết giờ mở cửa"
		return f"{activity.location or activity.title} đóng cửa lúc {_text(start)}, {detail}"
	left = current[1] - start
	if current != (0, 1440) and left < _stay(activity):
		return f"{activity.location or activity.title} đóng cửa lúc {_text(current[1] % 1440)}, chỉ kịp ở lại {_length(left)}"
	return None


def _problems(
	itinerary: Itinerary, days: list[int], context: EditContext, *, meals: bool = True
) -> dict[tuple, str]:
	found: dict[tuple, str] = {}
	for number in days:
		day = _get_day(itinerary, number)
		weekday = weekday_of(itinerary, number)
		end = 0
		for activity, earliest in _arrivals(day):
			if activity.start_time is None:
				continue
			start = _minutes(activity.start_time)
			end = max(end, start + _stay(activity))
			if earliest is not None and start < earliest:
				found[("late", activity.id)] = (
					f"Không kịp tới {activity.title} lúc {_text(start)}, thiếu {_length(earliest - start)}"
				)
			meal = _meal_problem(activity, context.meal_times) if meals else None
			if meal:
				found[("meal", activity.id)] = meal
			closed = _hours_problem(activity, context.hours.get(activity.place_id or ""), weekday)
			if closed:
				found[("closed", activity.id)] = closed
		if end > LATE_END_MINUTES:
			when = f"lúc {_text(end)}" if end < 1440 else "sau nửa đêm"
			found[("day_end", number)] = f"Ngày {number} kết thúc {when}, khá muộn"
	return found


def web_note(address: str, on_map: bool) -> str:
	"""For a place found on the web: nothing else in the trip keeps its address."""
	return " ".join([*([f"{address.rstrip('.')}."] if address else []), *([ROUGHLY] if on_map else [])])


def _place_stop(place: Place, old: ItineraryActivity | None = None) -> ItineraryActivity:
	title = place.name
	if old and old.is_meal and place.category == "food":
		label = meal_label(old.title)
		title = f"{label} tại {place.name}" if label else place.name
	return ItineraryActivity(
		day_number=old.day_number if old else 1,
		title=title,
		start_time=old.start_time if old else None,
		end_time=old.end_time if old else None,
		location=place.name,
		is_meal=bool(old and old.is_meal and place.category == "food"),
		lat=place.lat,
		lon=place.lon,
		place_id=place.place_id or None,
		rating=place.rating,
		reviews=place.reviews,
		thumbnail=place.thumbnail,
		category=place.category,
		id=old.id if old else new_stop_id(),
		note=(old.note if old else "") or (web_note(place.address, place.lat is not None) if place.source_url else ""),
		locked=old.locked if old else False,
	)


def _new_time(value: str) -> time:
	parsed = parse_hhmm(value)
	if parsed is None:
		raise EditError("Giờ chưa đúng, hãy nhập dạng 09:30.")
	return parsed


def _update(activity: ItineraryActivity, op: dict) -> None:
	if op.get("title") is not None:
		if not op["title"].strip():
			raise EditError("Tên điểm không được để trống.")
		activity.title = op["title"].strip()
	if op.get("note") is not None:
		activity.note = op["note"].strip()
	if op.get("locked") is not None:
		activity.locked = op["locked"]
	if op.get("must") is not None:
		activity.must = op["must"]
	if "price_min" in op or "price_max" in op:
		prices = op.get("price_min"), op.get("price_max")
		if prices != (activity.price_min, activity.price_max):
			activity.set_price(*prices, own=not op.get("price_guessed"))
	if op.get("start_time") is not None:
		stay, had_end = _stay(activity), activity.end_time is not None
		activity.start_time = _new_time(op["start_time"])
		if had_end:
			activity.end_time = _clock(_minutes(activity.start_time) + stay)
	if op.get("stay_minutes") is not None:
		if activity.start_time is None:
			raise EditError("Hãy đặt giờ bắt đầu trước khi đặt thời gian ở lại.")
		activity.end_time = _clock(_minutes(activity.start_time) + op["stay_minutes"])


def _run(original: Itinerary, op: dict, context: EditContext) -> _Outcome:
	itinerary = copy.deepcopy(original)
	kind = op["type"]
	placed = pinned = None
	starts: dict[int, int] = {}
	for day in itinerary.days:
		first = next((a.start_time for a in day.activities if a.start_time), None)
		starts[day.day_number] = _minutes(first) if first else DAY_START_MINUTES

	if kind == "add":
		day = _get_day(itinerary, op["day"])
		if op.get("place") is not None:
			subject = _place_stop(op["place"])
		else:
			title = (op.get("title") or "").strip()
			if not title:
				raise EditError("Hãy nhập tên điểm.")
			subject = ItineraryActivity(
				day_number=day.day_number,
				title=title,
				id=new_stop_id(),
				lat=op.get("lat"),
				lon=op.get("lon"),
				category=op.get("category"),
				note=web_note(op["address"], op.get("lat") is not None) if op.get("address") else "",
			)
		subject.day_number = day.day_number
		day.activities.insert(max(0, op["index"]), subject)
		if op.get("start_time"):
			subject.start_time = _new_time(op["start_time"])
			pinned = subject.id
		else:
			placed = subject.id
		days = [day.day_number]
	elif kind == "arrange":
		day, subject = _get_day(itinerary, op["day"]), None
		_arrange(day, op["order"])
		days = [day.day_number]
	elif kind == "arrange_trip":
		subject = None
		_arrange_trip(itinerary, op["days"])
		days = [day.day_number for day in itinerary.days]
	elif kind == "late":
		subject = None
		days = _late(itinerary, op, starts, context)
	else:
		day, index = _find(itinerary, op["id"])
		subject = day.activities[index]
		days = [day.day_number]
		if kind == "move":
			target = _get_day(itinerary, op["day"])
			day.activities.pop(index)
			target.activities.insert(max(0, op["index"]), subject)
			subject.day_number = target.day_number
			if op.get("start_time"):
				_update(subject, {"start_time": op["start_time"]})
				pinned = subject.id
			else:
				placed = subject.id
			if target is not day:
				if not any(a.start_time for a in target.activities if a is not subject) and subject.start_time:
					starts[target.day_number] = _minutes(subject.start_time)
				days.append(target.day_number)
		elif kind == "remove":
			day.activities.pop(index)
			subject = None
		elif kind == "replace":
			subject = _place_stop(op["place"], subject)
			day.activities[index] = subject
		elif kind == "update":
			_update(subject, op)
			if op.get("start_time") is not None:
				pinned = subject.id
		else:
			raise EditError("Thao tác này chưa được hỗ trợ.")

	estimated = False
	for number in days:
		estimated = _retime(_get_day(itinerary, number), context, placed, pinned, starts[number]) or estimated
	if kind == "add" and op.get("place") is not None:
		subject.is_meal = is_real_meal_slot(subject.start_time, subject.category)
	problems = _problems(itinerary, days, context)
	_warn(itinerary, days, problems)
	return _Outcome(itinerary, days, subject, _travel(itinerary, days), problems, estimated)


def _retime(day: ItineraryDay, context: EditContext, placed: str | None, pinned: str | None, start: int) -> bool:
	"""Work out the travel times and push what overlaps. True when a travel time is only an estimate."""
	day.legs, estimated = context.travel.legs(day.activities, context.transport)
	_fix_times(day, placed, pinned, start)
	# These describe the order before the edit.
	day.suggestion = None
	day.duration_matrix = None
	day.distance_matrix = None
	return estimated


def _warn(itinerary: Itinerary, days: list[int], problems: dict[tuple, str]) -> None:
	for number in days:
		day = _get_day(itinerary, number)
		ids = {activity.id for activity in day.activities} | {number}
		day.warnings = [text for key, text in problems.items() if key[1] in ids]


def _arrange(day: ItineraryDay, order: list[str]) -> None:
	"""Put the stops in this order. The start times stay where they are and the stops change places."""
	stops = {activity.id: activity for activity in day.activities}
	if sorted(order) != sorted(stops):
		raise EditError("Ngày này vừa thay đổi, hãy bấm Sắp lại ngày lần nữa.")
	_refill(day, [stops[stop_id] for stop_id in order])


def _refill(day: ItineraryDay, stops: list[ItineraryActivity], starts: list[time | None] | None = None) -> None:
	"""Give the day these stops, at the hours it has now."""
	starts = starts or [activity.start_time for activity in day.activities]
	day.activities = stops
	for activity, start in zip(stops, starts):
		activity.day_number = day.day_number
		if activity.start_time == start:
			continue
		stay = _stay(activity)
		if activity.end_time is not None:
			activity.end_time = _clock(_minutes(start) + stay) if start else None
		activity.description = retime_description(activity.description, activity.start_time, start)
		activity.start_time = start


def _arrange_trip(itinerary: Itinerary, order: list[list[str]]) -> None:
	"""Put all stops of the trip in this order. Every day keeps its hours, and so how many stops it has."""
	stops = {activity.id: activity for day in itinerary.days for activity in day.activities}
	if [len(ids) for ids in order] != [len(day.activities) for day in itinerary.days] or sorted(
		stop_id for ids in order for stop_id in ids
	) != sorted(stops):
		raise EditError("Lịch vừa thay đổi, hãy bấm Sắp lại cả chuyến lần nữa.")
	starts = [[activity.start_time for activity in day.activities] for day in itinerary.days]
	for day, ids, hours in zip(itinerary.days, order, starts):
		had = {activity.id for activity in day.activities if not activity.is_meal}
		_refill(day, [stops[stop_id] for stop_id in ids], hours)
		if had - set(ids):
			# Its old name may be about a place that is on another day now.
			seen = [stop for stop in day.activities if not stop.is_meal]
			seen.sort(key=lambda stop: stop.category != "sight")
			day.title = " và ".join(stop.location or stop.title for stop in seen[:2])


def _late(itinerary: Itinerary, op: dict, starts: dict[int, int], context: EditContext) -> list[int]:
	"""Give the rest of a day these times, and take out what was given up. Returns the days that changed."""
	day = _get_day(itinerary, op["day"])
	ids = [stop["id"] for stop in op["stops"]]
	gone = [stop["id"] for stop in op["dropped"]]
	stops = {activity.id: activity for activity in day.activities}
	rest = [stop_id for stop_id in stops if stop_id in {*ids, *gone}]
	# All there is from the first of them on, each once and in the order of the day.
	if (
		not ids
		or sorted([*ids, *gone]) != sorted(rest)
		or rest != list(stops)[-len(rest) :]
		or ids != [stop_id for stop_id in rest if stop_id not in gone]
	):
		raise EditError("Ngày này vừa thay đổi, hãy bấm Đang trễ lần nữa.")
	for new in op["stops"]:
		activity, start = stops[new["id"]], new.get("start_time")
		if not start or activity.start_time is None:
			continue
		start, had = _new_time(start), activity.end_time is not None or new["stay_minutes"] != _stay(activity)
		activity.description = retime_description(activity.description, activity.start_time, start)
		activity.start_time = start
		if had:
			activity.end_time = _clock(_minutes(start) + new["stay_minutes"])
	day.activities = [activity for activity in day.activities if activity.id not in gone]
	days = {day.day_number}
	for place in op["dropped"]:
		stop = stops[place["id"]]
		if place.get("day") is None:
			_set_aside(itinerary, stop)
			continue
		target = _get_day(itinerary, place["day"])
		if target is day:
			raise EditError("Hãy chọn một ngày khác cho điểm này.")
		target.activities.insert(max(0, place.get("index") or 0), stop)
		stop.day_number = target.day_number
		_retime(target, context, stop.id, None, starts[target.day_number])
		days.add(target.day_number)
	return sorted(days)


def _set_aside(itinerary: Itinerary, stop: ItineraryActivity) -> None:
	"""Keep a stop that no day has room for among the other places."""
	name = stop.location or stop.title
	if any(option.name == name or (stop.place_id and option.place_id == stop.place_id) for option in itinerary.options):
		return
	itinerary.options.insert(
		0,
		ItineraryOption(
			name=name,
			place_id=stop.place_id,
			lat=stop.lat,
			lon=stop.lon,
			rating=stop.rating,
			reviews=stop.reviews,
			thumbnail=stop.thumbnail,
			category=stop.category,
		),
	)


def set_day(
	itinerary: Itinerary, number: int, title: str, activities: list[ItineraryActivity], context: EditContext
) -> Itinerary:
	"""Return a copy in which this day holds these stops instead."""
	changed = ensure_ids(copy.deepcopy(itinerary))
	day = _get_day(changed, number)
	day.title, day.activities = title, copy.deepcopy(activities)
	for activity in day.activities:
		activity.day_number = number
		activity.id = activity.id or new_stop_id()
	context.travel.load(day.activities, context.transport)
	_retime(day, context, None, None, DAY_START_MINUTES)
	_warn(changed, [number], _problems(changed, [number], context))
	return changed


def _name(stop: ItineraryActivity) -> str:
	return normalize_name(stop.location or stop.title)


def free_for(itinerary: Itinerary, number: int, wanted: list[ItineraryActivity]) -> list[ItineraryActivity]:
	"""Those of these stops that fit beside the day's own: another place, and nothing planned at that time."""
	stops = [stop for day in itinerary.days for stop in day.activities]
	ids, names = {stop.place_id for stop in stops if stop.place_id}, {_name(stop) for stop in stops}

	def free(new: ItineraryActivity) -> bool:
		if new.start_time is None or new.place_id in ids or _name(new) in names:
			return False
		start = _minutes(new.start_time)
		for stop in _get_day(itinerary, number).activities:
			if stop.start_time is None:
				continue
			taken = _minutes(stop.start_time)
			if start < taken + _stay(stop) and taken < start + _stay(new):
				return False
			if new.is_meal and stop.is_meal and abs(taken - start) <= MEAL_TOLERANCE_MINUTES:
				return False
		return True

	return [stop for stop in wanted if free(stop)]


def fill_day(
	itinerary: Itinerary, number: int, title: str, wanted: list[ItineraryActivity], context: EditContext
) -> Itinerary:
	"""Return a copy with these stops added where the day is still free. Its own stops stay."""
	day, added = _get_day(itinerary, number), free_for(itinerary, number, wanted)
	if not added:
		raise EditError(f"Ngày {number} không còn chỗ trống cho các gợi ý này.")
	stops = list(day.activities)
	for new in added:
		before = [i + 1 for i, stop in enumerate(stops) if stop.start_time and stop.start_time <= new.start_time]
		stops.insert(max(before, default=0), new)
	return set_day(itinerary, number, day.title or title, stops, context)


def check_days(itinerary: Itinerary, hours: dict[str, dict]) -> None:
	"""Warn about closed places and late ends in a new trip. Its times stay as they are."""
	ensure_ids(itinerary)
	for day in itinerary.days:
		day.legs = day.legs or [None] * max(0, len(day.activities) - 1)
	context = EditContext(travel=None, transport="", meal_times=(), hours=hours)
	for day in itinerary.days:
		found = _problems(itinerary, [day.day_number], context, meals=False)
		day.warnings += [text for (kind, _), text in found.items() if kind != "late"]


@dataclass(frozen=True)
class Arrangement:
	order: list[str]
	saved_minutes: int
	total_minutes: int
	estimated: bool
	stops: list[ItineraryActivity]


def _segments(day: ItineraryDay) -> list[range]:
	"""Runs of neighbouring stops that may change places: no meals, locked stops or unknown locations."""
	found, start = [], None
	for index, stop in enumerate([*day.activities, None]):
		free = stop and not stop.locked and not stop.is_meal and stop.lat is not None and stop.lon is not None
		if free and start is None:
			start = index
		elif not free and start is not None:
			found += [range(i, min(i + MAX_ARRANGED, index)) for i in range(start, index, MAX_ARRANGED)]
			start = None
	return [segment for segment in found if len(segment) > 1]


def arrange_day(itinerary: Itinerary, number: int, context: EditContext) -> Arrangement | None:
	"""A shorter way round this day that causes no new problem. None when it is not worth changing."""
	before = ensure_ids(copy.deepcopy(itinerary))
	day = _get_day(before, number)
	context.travel.load(day.activities, context.transport)
	stops = {activity.id: activity for activity in day.activities}
	current = [activity.id for activity in day.activities]

	minutes: dict[tuple[str, str], int] = {}
	for a in current:
		for b in current:
			leg = context.travel.legs([stops[a], stops[b]], context.transport)[0][0]
			minutes[a, b] = leg.minutes if leg else 0

	def length(order: list[str]) -> int:
		return sum(minutes[pair] for pair in zip(order, order[1:]))

	def run(order: list[str]) -> _Outcome:
		return _run(before, {"type": "arrange", "day": number, "order": order}, context)

	first = run(current)
	allowed = first.problems.keys()
	best, outcome = current, first
	for segment in _segments(day):
		options = (
			[*best[: segment.start], *part, *best[segment.stop :]]
			for part in permutations(best[segment.start : segment.stop])
		)
		for order in heapq.nsmallest(ARRANGE_TRIES, options, key=length):
			if length(order) >= length(best):
				break
			tried = run(order)
			if tried.problems.keys() <= allowed:
				best, outcome = order, tried
				break
	saved = length(current) - length(best)
	if saved < GOOD_SAVING_MINUTES:
		return None
	return Arrangement(
		best, saved, outcome.minutes, outcome.estimated, _get_day(outcome.itinerary, number).activities
	)


def _travel(itinerary: Itinerary, days: list[int]) -> int:
	return sum(leg.minutes for number in days for leg in _get_day(itinerary, number).legs if leg)


def _moved_times(before: Itinerary, after: _Outcome) -> str | None:
	old = {a.id: a.start_time for day in before.days for a in day.activities}
	moved = [
		f"{a.title} sang {a.start_time.strftime('%H:%M')}"
		for number in after.days
		for a in _get_day(after.itinerary, number).activities
		if a.id in old and old[a.id] and a.start_time != old[a.id] and (not after.subject or a.id != after.subject.id)
	]
	if not moved:
		return None
	more = f" và {len(moved) - 2} điểm nữa" if len(moved) > 2 else ""
	return f"Đã lùi {', '.join(moved[:2])}{more}"


def _cost(before: Itinerary, after: _Outcome) -> int:
	"""Travel, plus how far meals are pushed, plus a sight that would be seen in the dark."""
	old = {a.id: a.start_time for day in before.days for a in day.activities if a.is_meal and a.start_time}
	pushed = sum(
		abs(_minutes(a.start_time) - _minutes(old[a.id]))
		for number in after.days
		for a in _get_day(after.itinerary, number).activities
		if a.id in old
	)
	new = after.subject
	late = new.start_time and _minutes(new.start_time) >= DARK_MINUTES
	dark = new.category == "sight" and late and _night_start(new) is None
	return after.minutes + pushed + (DARK_COST if dark else 0)


def _just_ate(outcome: _Outcome) -> bool:
	"""Whether the new restaurant is right before or after another meal."""
	new = outcome.subject
	if new.category != "food" or new.start_time is None or _night_start(new) is not None:
		return False
	return any(
		abs(_minutes(stop.start_time) - _minutes(new.start_time)) < FOOD_GAP_MINUTES
		for number in outcome.days
		for stop in _get_day(outcome.itinerary, number).activities
		if stop is not new and stop.start_time and (stop.category == "food" or stop.is_meal)
	)


def apply_edit(itinerary: Itinerary, op: dict, context: EditContext) -> EditResult:
	"""Return a changed copy. Raises EditError when the edit does not fit the trip.

	An "add" without an index goes where it fits best in its day.
	"""
	before = ensure_ids(copy.deepcopy(itinerary))
	place = op.get("place")
	if place is not None and place.hours:
		context = EditContext(
			context.travel, context.transport, context.meal_times, {**context.hours, place.place_id: place.hours}
		)

	quiet = op["type"] == "update" and op.get("start_time") is None and op.get("stay_minutes") is None
	if quiet:
		day, index = _find(before, op["id"])
		_update(day.activities[index], op)
		return EditResult(before, None)

	numbers = {op["day"]} if "day" in op else set()
	if op["type"] == "arrange_trip":
		numbers = {day.day_number for day in before.days}
		stops = {stop.id: stop for day in before.days for stop in day.activities}
		load_days([day.activities for day in before.days], context)
		load_days([[stops[stop_id] for stop_id in ids if stop_id in stops] for ids in op["days"]], context)
	if op["type"] == "late":
		numbers |= {stop["day"] for stop in op["dropped"] if stop.get("day") is not None}
		gone = {stop["id"] for stop in op["dropped"]}
		moved = [stop for stop in _get_day(before, op["day"]).activities if stop.id in gone]
		load_days([[*_get_day(before, number).activities, *moved] for number in sorted(numbers)], context)
		# They have seen what it does, and a day that runs late is no worse for being put right.
		return EditResult(_run(before, op, context).itinerary, None)
	if "id" in op:
		numbers.add(_find(before, op["id"])[0].day_number)
	involved = [a for number in numbers for a in _get_day(before, number).activities]
	if place is not None:
		involved.append(_place_stop(place))
	elif op.get("lat") is not None and op.get("lon") is not None:
		involved.append(ItineraryActivity(day_number=1, title="", lat=op["lat"], lon=op["lon"]))
	if op["type"] != "arrange_trip":
		context.travel.load(involved, context.transport)

	# Measured the same way as the result, so old rounding or estimates do not look like a change.
	measured = copy.deepcopy(before)
	for number in numbers:
		day = _get_day(measured, number)
		day.legs, _ = context.travel.legs(day.activities, context.transport)
	old_minutes = _travel(measured, sorted(numbers))
	old_problems = _problems(measured, sorted(numbers), context)

	def score(outcome: _Outcome) -> tuple[int, int]:
		return len(outcome.problems.keys() - old_problems.keys()), outcome.minutes

	def verdict(outcome: _Outcome) -> str:
		added, minutes = score(outcome)
		if added or minutes - old_minutes >= BAD_EXTRA_MINUTES:
			return "bad"
		return "good" if old_minutes - minutes >= GOOD_SAVING_MINUTES else "ok"

	chosen = op["type"] == "add" and op.get("index") is None
	if chosen:
		def fit(index: int) -> tuple[int, bool, int, int]:
			outcome = _run(before, {**op, "index": index}, context)
			# When it makes no difference, the later place pushes fewer stops.
			return score(outcome)[0], _just_ate(outcome), _cost(before, outcome), -index

		op = {**op, "index": min(range(len(_get_day(before, op["day"]).activities) + 1), key=fit)}

	result = _run(before, op, context)
	change = result.minutes - old_minutes
	if change:
		word = "Thêm" if change > 0 else "Bớt"
		total = f"tổng {_length(result.minutes)}" if change > 0 else f"còn {_length(result.minutes)}"
		reasons = [f"{word} {_length(abs(change))} di chuyển ({total})"]
	else:
		reasons = ["Thời gian di chuyển không đổi"]
	reasons += [text for key, text in result.problems.items() if key not in old_problems]
	# After arranging, most times are different; the list itself shows them.
	shifted = None if op["type"] in ("arrange", "arrange_trip") else _moved_times(before, result)
	if shifted:
		reasons.append(shifted)
	subject = result.subject
	if subject and subject.place_id and context.hours.get(subject.place_id) is None:
		reasons.append(f"Chưa rõ giờ mở cửa của {subject.title}")
	if result.estimated:
		reasons.append("Đường đi là ước lượng theo khoảng cách, vì chưa lấy được đường thật")

	suggestion = None
	outcome_verdict = verdict(result)
	if outcome_verdict == "bad" and op["type"] in ("move", "add") and not chosen:
		target = _get_day(result.itinerary, op["day"])
		tried = [(score(_run(before, {**op, "index": i}, context)), i) for i in range(len(target.activities))]
		old_place = None
		if op["type"] == "move":
			old_day, old_index = _find(before, op["id"])
			if old_day.day_number == op["day"]:
				old_place = old_index
				tried[old_index] = ((0, old_minutes), old_index)
		(best_added, best_minutes), best = min(tried)
		added, minutes = score(result)
		if best == old_place:
			reasons.append("Trong ngày này, chỗ cũ là hợp nhất")
		elif best_added < added or (best_added == added and minutes - best_minutes >= GOOD_SAVING_MINUTES):
			gains = []
			if minutes > best_minutes:
				gains.append(f"đỡ {_length(minutes - best_minutes)} di chuyển")
			if best_added < added:
				gains.append("ít vướng hơn")
			suggestion = Suggestion(
				op["day"], best, f"Đặt ở vị trí {best + 1} trong ngày {op['day']} thì hợp hơn: {', '.join(gains)}."
			)
	return EditResult(result.itinerary, Advice(outcome_verdict, reasons, suggestion))
