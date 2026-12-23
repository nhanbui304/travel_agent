"""Pure editing helpers for inserting places and building itineraries from tour stops."""

from datetime import date, time
import math
import re

from travel_agent.models.chat_schemas import TourStop
from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	ItineraryOption,
)
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_search_service import haversine_km

_HHMM_RE = re.compile(r"^\s*(\d{1,2})(?:[:hH](\d{2})?)\s*$")
_DEFAULT_TITLES = {
	"food": "Ăn tại {name}",
	"cafe": "Cà phê {name}",
	"sight": "Tham quan {name}",
}
_MEAL_WINDOWS: tuple[tuple[int, int], ...] = (
	(6 * 60 + 30, 9 * 60 + 30),    # breakfast 06:30–09:30
	(11 * 60, 13 * 60 + 30),       # lunch 11:00–13:30
	(17 * 60 + 30, 20 * 60 + 30),  # dinner 17:30–20:30
)


def is_real_meal_slot(start: time | None, category: str | None) -> bool:
	"""True only when ``category == 'food'`` and ``start`` falls in breakfast/lunch/dinner."""
	if start is None or category != "food":
		return False
	minutes = start.hour * 60 + start.minute
	return any(lo <= minutes <= hi for lo, hi in _MEAL_WINDOWS)


def recheck_meal_slot(activity: ItineraryActivity) -> None:
	"""Keep is_meal and auto Ghé/Ăn tại titles aligned with meal windows for food stops."""
	if activity.category != "food":
		return
	final_meal = is_real_meal_slot(activity.start_time, activity.category)
	if final_meal == activity.is_meal:
		return
	activity.is_meal = final_meal
	place_name = (activity.location or "").strip()
	if not place_name:
		return
	if final_meal and activity.title == f"Ghé {place_name}":
		activity.title = f"Ăn tại {place_name}"
	elif not final_meal and activity.title == f"Ăn tại {place_name}":
		activity.title = f"Ghé {place_name}"
	else:
		return
	time_prefix = f"{activity.start_time.strftime('%H:%M')} " if activity.start_time is not None else ""
	activity.description = f"{time_prefix}{activity.title} | {place_name}".strip()


def parse_hhmm(text: str) -> time | None:
	if not text:
		return None
	match = _HHMM_RE.match(text)
	if not match:
		return None
	hour = int(match.group(1))
	minute = int(match.group(2) or 0)
	if hour > 23 or minute > 59:
		return None
	return time(hour=hour, minute=minute)


def place_to_activity(
	place: Place,
	day_number: int,
	start: time | None,
	title: str | None = None,
	price_min: int | None = None,
	price_max: int | None = None,
	*,
	location: str | None = None,
	is_meal: bool | None = None,
) -> ItineraryActivity:
	default_tpl = _DEFAULT_TITLES.get(place.category, "Tham quan {name}")
	activity_title = title if title is not None else default_tpl.format(name=place.name)
	activity_location = location if location is not None else (place.address or place.name)
	activity_is_meal = is_meal if is_meal is not None else (place.category in ("food", "cafe"))
	time_prefix = f"{start.strftime('%H:%M')} " if start is not None else ""
	description = f"{time_prefix}{activity_title} | {activity_location}".strip()
	return ItineraryActivity(
		day_number=day_number,
		title=activity_title,
		description=description,
		start_time=start,
		location=activity_location,
		is_meal=activity_is_meal,
		lat=place.lat,
		lon=place.lon,
		place_id=place.place_id or None,
		rating=place.rating,
		reviews=place.reviews,
		thumbnail=place.thumbnail,
		category=place.category,
		price_min=price_min,
		price_max=price_max,
	)


def option_to_place(option: ItineraryOption, city: str) -> Place:
	return Place(
		place_id=option.place_id or normalize_name(option.name) or option.name,
		name=option.name,
		category=option.category or "sight",
		city=city,
		lat=option.lat,
		lon=option.lon,
		rating=option.rating,
		reviews=option.reviews,
		thumbnail=option.thumbnail,
	)


def _sort_activities_preserving_untimed(activities: list[ItineraryActivity]) -> list[ItineraryActivity]:
	keyed: list[tuple[int, int, ItineraryActivity]] = []
	last_minutes = -1
	for idx, act in enumerate(activities):
		if act.start_time is not None:
			last_minutes = act.start_time.hour * 60 + act.start_time.minute
		keyed.append((last_minutes, idx, act))
	keyed.sort(key=lambda item: (item[0], item[1]))
	return [item[2] for item in keyed]


def _round_to_5(minutes: int) -> int:
	clamped = max(0, min(23 * 60 + 55, minutes))
	return int(round(clamped / 5.0) * 5)


def _minutes_to_time(minutes: int) -> time:
	rounded = _round_to_5(minutes)
	rounded = max(0, min(23 * 60 + 55, rounded))
	return time(hour=rounded // 60, minute=rounded % 60)


def pick_nearest_day(
	itinerary: Itinerary,
	lat: float | None,
	lon: float | None,
) -> tuple[int, float | None]:
	"""Return (day_number, distance_km) of the day with the closest scheduled stop."""
	if not itinerary.days:
		return (1, None)
	default_day = itinerary.days[0].day_number
	if lat is None or lon is None:
		return (default_day, None)

	target = (float(lat), float(lon))
	best_day = default_day
	best_km: float | None = None
	for day in itinerary.days:
		for act in day.activities:
			if act.lat is None or act.lon is None:
				continue
			km = haversine_km(target, (float(act.lat), float(act.lon)))
			if best_km is None or km < best_km:
				best_km = km
				best_day = day.day_number
	return (best_day, best_km)


def pick_insertion_slot(
	day: ItineraryDay,
	lat: float | None,
	lon: float | None,
) -> time:
	"""Pick a 5-min-rounded start time at the least-detour insertion position in ``day``."""
	acts = day.activities
	if not acts:
		return time(9, 0)

	def _to_min(t: time) -> int:
		return t.hour * 60 + t.minute

	placed: list[tuple[int, float, float]] = [
		(idx, float(act.lat), float(act.lon))
		for idx, act in enumerate(acts)
		if act.lat is not None and act.lon is not None
	]
	if lat is None or lon is None or not placed:
		timed = [_to_min(a.start_time) for a in acts if a.start_time is not None]
		if not timed:
			return time(9, 0)
		return _minutes_to_time(min(22 * 60, timed[-1] + 90))

	target = (float(lat), float(lon))
	best_k = 0
	best_detour = math.inf
	n_placed = len(placed)
	for k in range(n_placed + 1):
		if k == 0:
			detour = haversine_km(target, (placed[0][1], placed[0][2]))
		elif k == n_placed:
			detour = haversine_km((placed[-1][1], placed[-1][2]), target)
		else:
			a = (placed[k - 1][1], placed[k - 1][2])
			b = (placed[k][1], placed[k][2])
			detour = haversine_km(a, target) + haversine_km(target, b) - haversine_km(a, b)
		if detour < best_detour - 1e-9:
			best_detour = detour
			best_k = k
		elif abs(detour - best_detour) <= 1e-9 and n_placed == 1 and k == 1:
			# With a single stop in the day, prefer inserting after it if it's in the morning/early afternoon.
			only_time = acts[placed[0][0]].start_time
			if only_time is None or _to_min(only_time) <= 14 * 60:
				best_k = k

	prev_time: time | None = None
	if best_k > 0:
		for i in range(placed[best_k - 1][0], -1, -1):
			if acts[i].start_time is not None:
				prev_time = acts[i].start_time
				break

	next_time: time | None = None
	if best_k < n_placed:
		for i in range(placed[best_k][0], len(acts)):
			if acts[i].start_time is not None:
				next_time = acts[i].start_time
				break

	if prev_time is not None and next_time is not None:
		p_min = _to_min(prev_time)
		n_min = _to_min(next_time)
		mid = _round_to_5((p_min + n_min) // 2)
		if p_min < n_min and mid <= p_min and p_min + 5 <= n_min:
			mid = _round_to_5(p_min + 5)
		return _minutes_to_time(mid)
	if next_time is not None:
		n_min = _to_min(next_time)
		slot = n_min - 60 if n_min >= 8 * 60 else max(0, n_min - 30)
		return _minutes_to_time(slot)
	if prev_time is not None:
		return _minutes_to_time(min(22 * 60, _to_min(prev_time) + 90))
	return time(9, 0)


def add_place_to_day(
	itinerary: Itinerary,
	place: Place,
	day_number: int,
	action: str,
	start: time,
	replace_index: int | None,
	price_min: int | None = None,
	price_max: int | None = None,
	*,
	title: str | None = None,
	location: str | None = None,
	is_meal: bool | None = None,
) -> ItineraryDay:
	target_day = next((day for day in itinerary.days if day.day_number == day_number), None)
	if target_day is None:
		raise ValueError(f"Không tìm thấy ngày {day_number}")

	if (
		action == "replace"
		and replace_index is not None
		and 0 <= replace_index < len(target_day.activities)
	):
		old = target_day.activities[replace_index]
		kept_time = old.start_time if old.start_time is not None else start
		target_day.activities[replace_index] = place_to_activity(
			place,
			day_number,
			kept_time,
			title=title,
			price_min=price_min,
			price_max=price_max,
			location=location,
			is_meal=is_meal,
		)
		return target_day

	new_activity = place_to_activity(
		place,
		day_number,
		start,
		title=title,
		price_min=price_min,
		price_max=price_max,
		location=location,
		is_meal=is_meal,
	)
	target_day.activities.append(new_activity)
	target_day.activities = _sort_activities_preserving_untimed(target_day.activities)
	return target_day


def build_itinerary_from_stops(
	stops: list[TourStop],
	resolved: dict[str, Place],
	start_date: date,
) -> Itinerary:
	max_day = max((max(1, stop.day) for stop in stops), default=1)
	by_day: dict[int, list[ItineraryActivity]] = {d: [] for d in range(1, max_day + 1)}

	for stop in stops:
		day_num = max(1, stop.day)
		start = parse_hhmm(stop.time)
		stop_name = stop.name.strip()
		place = resolved.get(stop.name) or resolved.get(stop_name)
		if place is not None:
			activity = place_to_activity(place, day_num, start, title=stop_name or place.name)
			if stop.note:
				activity.description = stop.note
		else:
			activity = ItineraryActivity(
				day_number=day_num,
				title=stop_name,
				description=stop.note or "",
				start_time=start,
				location=stop_name or None,
			)
		by_day[day_num].append(activity)

	days = [
		ItineraryDay(
			day_number=day_num,
			title=f"Ngày {day_num}",
			activities=_sort_activities_preserving_untimed(by_day[day_num]),
		)
		for day_num in range(1, max_day + 1)
	]
	return Itinerary(days=days, start_date=start_date)
