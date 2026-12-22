"""Read the opening hours saved from Google Maps."""

import re

_DAY_KEYS = (
	("thứ hai", "monday"),
	("thứ ba", "tuesday"),
	("thứ tư", "wednesday"),
	("thứ năm", "thursday"),
	("thứ sáu", "friday"),
	("thứ bảy", "saturday"),
	("chủ nhật", "sunday"),
)
_RANGE_RE = re.compile(r"(\d{1,2}):(\d{2})\s*[–—-]\s*(\d{1,2}):(\d{2})")
_NOTE_RE = re.compile(r"\([^)]*\)")


def open_ranges(hours: dict | None, weekday: int) -> list[tuple[int, int]] | None:
	"""Open periods in minutes after midnight (Monday is 0). [] is closed, None is unknown.

	A period that runs past midnight ends after 1440.
	"""
	if not isinstance(hours, dict):
		return None
	by_day = {str(key).strip().lower(): value for key, value in hours.items()}
	text = next((by_day[key] for key in _DAY_KEYS[weekday] if by_day.get(key)), None)
	if not isinstance(text, str):
		return None
	text = _NOTE_RE.sub("", text).strip().lower()
	if text in ("mở cửa cả ngày", "open 24 hours"):
		return [(0, 1440)]
	if text in ("đóng cửa", "closed"):
		return []
	ranges = []
	for match in _RANGE_RE.finditer(text):
		start, end = (int(match[i]) * 60 + int(match[i + 1]) for i in (1, 3))
		ranges.append((start, end if end > start else end + 1440))
	return ranges or None
