import re
from datetime import time

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.place import Place, normalize_name


# "08:00", "8h30", "08:00 SA", "2 PM". SA/CH/AM/PM must be a standalone word so that
# e.g. "07:00 CHĂM ..." is read as 07:00, not 19:00.
_MERIDIEM = r"(?P<meridiem>a\.?m\.?|p\.?m\.?|sa|ch)(?![^\W\d_])"
_TIME_PATTERN = re.compile(
	r"(?<!\d)(?P<hour>\d{1,2})(?:(?:[:hH](?P<minute>\d{2}))(?:\s*" + _MERIDIEM + r")?"
	r"|\s*" + _MERIDIEM.replace("meridiem", "meridiem_only") + r")",
	re.IGNORECASE,
)
_DAY_PATTERN = re.compile(
	r"^\s*#{0,6}\s*\**(?:Day|Ngày)\s+(?P<number>\d+)"
	r"\s*(?::\s*|-\s+)?(?P<title>.*?)\**\s*$",
	re.IGNORECASE,
)
_ACTIVITY_PATTERN = re.compile(r"^\s*[-*]\s+(?P<content>.+?)\s*$")
_TIMED_ACTIVITY_PATTERN = re.compile(
	r"^\s*(?P<content>\d{1,2}(?:[:hH]\d{2}|\s*(?:a\.?m\.?|p\.?m\.?|sa|ch)(?![^\W\d_])).+?)\s*$",
	re.IGNORECASE,
)
_SOURCE_LINK_PATTERN = re.compile(r"\s*\(?\[(?:nguồn|source)[^\]]*\]\([^)]*\)\)?", re.IGNORECASE)
_MARKDOWN_LINK_PATTERN = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_CORRECTION_PATTERN = re.compile(r"(?:→|->)\s*Sửa lại\s*:\s*(?P<replacement>.+)$", re.IGNORECASE)
_META_NOTE_PATTERN = re.compile(
	r"\s*\((?:cần|phải|đúng là|trùng lặp|lỗi|cần làm rõ|cần xác thực).*?\)",
	re.IGNORECASE,
)
_NON_ACTIVITY_PREFIX_PATTERN = re.compile(
	r"^\s*(?:url|lưu ý|ghi chú|thời gian tự do|kết thúc chuyến)\s*[:：]",
	re.IGNORECASE,
)
_CLEANUP_TOKEN_PATTERN = re.compile(
	r"\b(?:old quarter|souvenirs|basement|déjeuner|visit|explore|lunch|breakfast)\b",
	re.IGNORECASE,
)
_FOREIGN_CHARACTER_PATTERN = re.compile(r"[\u3400-\u9fff\ud800-\udfff]")
_MEAL_PATTERN = re.compile(r"^ăn\s+(?:sáng|trưa|tối|khuya)\b", re.IGNORECASE)
_LOCATION_SPLIT_PATTERN = re.compile(r"\s*\|\s*")


def needs_itinerary_cleanup(plan_text: str) -> bool:
	"""Detect common small-model output problems without judging valid place names."""
	return bool(
		_CLEANUP_TOKEN_PATTERN.search(plan_text)
		or _FOREIGN_CHARACTER_PATTERN.search(plan_text)
		or re.search(r"URL\s*:\s*\*", plan_text, re.IGNORECASE)
		or re.search(r"\b(?:1[3-9]|2[0-3]):\d{2}\s*(?:SA|AM|CH|PM)\b", plan_text, re.IGNORECASE)
	)


def _parse_time(value: str) -> time | None:
	match = _TIME_PATTERN.search(value)
	if not match:
		return None

	hour = int(match.group("hour"))
	minute = int(match.group("minute") or 0)
	meridiem = (match.group("meridiem") or match.group("meridiem_only") or "").lower().replace(".", "")
	if minute > 59:
		return None
	if not meridiem:
		return time(hour=hour, minute=minute) if hour <= 23 else None
	if hour < 1 or hour > 12:
		# "13:30 CH" style: the model already used 24h, keep it.
		return time(hour=hour, minute=minute) if 13 <= hour <= 23 else None
	if meridiem in {"pm", "ch"} and hour != 12:
		hour += 12
	if meridiem in {"am", "sa"} and hour == 12:
		hour = 0
	return time(hour=hour, minute=minute)


def _clean_markdown(value: str) -> str:
	return value.strip().strip("*").strip()


def _clean_title(value: str) -> str:
	value = _SOURCE_LINK_PATTERN.sub("", _clean_markdown(value))
	return _MARKDOWN_LINK_PATTERN.sub(r"\1", value).strip()


def _clean_activity_content(value: str) -> str:
	correction_match = _CORRECTION_PATTERN.search(value)
	if correction_match:
		value = correction_match.group("replacement")
	return _META_NOTE_PATTERN.sub("", value).strip()


def _is_meal(title: str) -> bool:
	return bool(_MEAL_PATTERN.match(title.strip()))


def _split_title_and_location(value: str) -> tuple[str, str]:
	cleaned = _clean_title(value)
	if "|" in cleaned:
		raw_title, raw_location = _LOCATION_SPLIT_PATTERN.split(cleaned, maxsplit=1)
		title = _clean_title(raw_title).strip("|").strip()
		location = _clean_title(raw_location).strip("|").strip()
		if title:
			return title, location or title
		return location, location
	return cleaned, cleaned


def parse_itinerary_text(plan_text: str) -> Itinerary:
	"""Parse the planner's Markdown-like output into calendar-ready data."""
	itinerary = Itinerary(raw_text=plan_text)
	current_day: ItineraryDay | None = None

	for line in plan_text.splitlines():
		day_match = _DAY_PATTERN.match(line)
		if day_match:
			current_day = ItineraryDay(
				day_number=int(day_match.group("number")),
				title=_clean_title(day_match.group("title")),
			)
			itinerary.days.append(current_day)
			continue

		activity_match = _ACTIVITY_PATTERN.match(line) or _TIMED_ACTIVITY_PATTERN.match(line)
		if not activity_match or current_day is None:
			continue

		content = _clean_activity_content(_clean_markdown(activity_match.group("content")))
		if _NON_ACTIVITY_PREFIX_PATTERN.match(content):
			continue
		time_match = _TIME_PATTERN.search(content)
		start_time = _parse_time(content) if time_match else None
		raw_title = content
		if time_match and start_time:
			raw_title = content[time_match.end():].lstrip(" :-–—")

		title, location = _split_title_and_location(raw_title)
		if not title:
			title, location = _split_title_and_location(content)

		current_day.activities.append(
			ItineraryActivity(
				day_number=current_day.day_number,
				title=title,
				description=content,
				start_time=start_time,
				location=location or None,
				is_meal=_is_meal(title),
			)
		)

	return itinerary


def match_place(
	location: str | None,
	candidates: list[Place],
	destination: str | None = None,
) -> Place | None:
	"""Match an activity location against catalog places by normalized name."""
	if not location or not candidates:
		return None
	target = normalize_name(location)
	if not target:
		return None

	blocked_cities = {normalize_name(place.city) for place in candidates if place.city}
	if destination:
		blocked_cities.add(normalize_name(destination))
	blocked_cities.discard("")
	if target in blocked_cities:
		return None

	indexed = [(place, normalize_name(place.name)) for place in candidates]
	for place, cand_norm in indexed:
		if cand_norm == target:
			return place

	padded_target = f" {target} "
	partial_matches: list[tuple[int, int, float, Place]] = []
	for place, cand_norm in indexed:
		if not cand_norm:
			continue
		shorter = target if len(target) <= len(cand_norm) else cand_norm
		if len(shorter) < 8 or len(shorter.split()) < 2:
			continue
		padded_cand = f" {cand_norm} "
		if padded_target in padded_cand or padded_cand in padded_target:
			partial_matches.append(
				(
					abs(len(cand_norm) - len(target)),
					-place.mentions,
					-(place.rating if place.rating is not None else -1.0),
					place,
				)
			)
	if partial_matches:
		partial_matches.sort(key=lambda item: (item[0], item[1], item[2]))
		return partial_matches[0][3]
	return None


def match_itinerary_places(
	itinerary: Itinerary,
	candidates: list[Place],
	destination: str | None = None,
) -> None:
	"""Populate coordinates and metadata on activities matching candidate places."""
	if not candidates:
		return
	for day in itinerary.days:
		for activity in day.activities:
			matched = match_place(activity.location, candidates, destination=destination)
			if matched is not None:
				activity.lat = matched.lat
				activity.lon = matched.lon
				activity.place_id = matched.place_id
				activity.rating = matched.rating
				activity.reviews = matched.reviews
				activity.thumbnail = matched.thumbnail
				activity.category = matched.category
