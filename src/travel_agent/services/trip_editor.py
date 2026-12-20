"""Pure editing helpers for inserting places and building itineraries from tour stops."""

from datetime import date, time
import re

from travel_agent.models.chat_schemas import TourStop
from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	ItineraryOption,
)
from travel_agent.models.place import Place, normalize_name

_HHMM_RE = re.compile(r"^\s*(\d{1,2})(?:[:hH](\d{2})?)\s*$")
_DEFAULT_TITLES = {
	"food": "Ăn tại {name}",
	"cafe": "Cà phê {name}",
	"sight": "Tham quan {name}",
}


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
) -> ItineraryActivity:
	default_tpl = _DEFAULT_TITLES.get(place.category, "Tham quan {name}")
	activity_title = title if title is not None else default_tpl.format(name=place.name)
	location = place.address or place.name
	time_prefix = f"{start.strftime('%H:%M')} " if start is not None else ""
	description = f"{time_prefix}{activity_title} | {location}".strip()
	return ItineraryActivity(
		day_number=day_number,
		title=activity_title,
		description=description,
		start_time=start,
		location=location,
		is_meal=place.category in ("food", "cafe"),
		lat=place.lat,
		lon=place.lon,
		place_id=place.place_id,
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


def add_place_to_day(
	itinerary: Itinerary,
	place: Place,
	day_number: int,
	action: str,
	start: time,
	replace_index: int | None,
	price_min: int | None = None,
	price_max: int | None = None,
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
			price_min=price_min,
			price_max=price_max,
		)
		return target_day

	new_activity = place_to_activity(
		place,
		day_number,
		start,
		price_min=price_min,
		price_max=price_max,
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
