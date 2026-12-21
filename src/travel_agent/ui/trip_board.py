"""Interactive TripAdvisor-style place board + MapLibre GL JS map (Streamlit v2 component)."""

from collections.abc import Sequence
from datetime import date
import html
import re
from typing import Any
from urllib.parse import urlparse

import streamlit as st

from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	ItineraryOption,
	activity_price_kind,
	format_day_total,
	format_price,
)
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_links import day_directions_urls, place_url
from travel_agent.services.place_details import (
	MAX_FOOD_PHOTOS,
	MAX_FOOD_REVIEWS,
	MAX_SIGHT_PHOTOS,
	MAX_SIGHT_REVIEWS,
	PlaceDetails,
	details_to_dict,
	format_hours_summary,
	is_food_place,
	sized_photo_url,
)
from travel_agent.services.place_search import PlaceSearchResult
from travel_agent.services.plan_builder import clean_day_title
from travel_agent.services.trip_editor import pick_nearest_day

MAPLIBRE_CSS_URL = "https://unpkg.com/maplibre-gl@5.24.2/dist/maplibre-gl.css"
MAPLIBRE_CSS_SRI = "sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK"
MAPLIBRE_JS_URL = "https://unpkg.com/maplibre-gl@5.24.2/dist/maplibre-gl.js"
MAPLIBRE_JS_SRI = "sha384-X6kbdejl82fAIaiA17OIV7LfhWyT6rQvwuUjE6h1+vcrMM+DMjVkzy6lgHDrNksF"
MAP_STYLE_URL = "https://tiles.openfreemap.org/styles/positron"
WEBGL_FALLBACK_TEXT = "Trình duyệt không hiển thị được bản đồ"

SINGLE_DAY_COLOR = "#1f6f5c"
SEARCH_PIN_COLOR = "#2563eb"
DAY_COLORS: tuple[str, ...] = (
	"#1f6f5c",  # teal
	"#1d4ed8",  # blue
	"#b91c1c",  # red
	"#334155",  # slate
	"#9d174d",  # berry
)

_CATEGORY_LABELS: dict[str, str] = {
	"food": "Quán ăn",
	"cafe": "Cà phê",
	"sight": "Tham quan",
}
_LEADING_TIME_RE = re.compile(r"^\s*\d{1,2}[:hH]\d{2}(?::\d{2})?\s*[-–—:|]?\s*")

_PLACEHOLDER_SVG = (
	'<svg viewBox="0 0 24 24" width="28" height="28" fill="none" '
	'stroke="#7e9991" stroke-width="1.6" stroke-linecap="round" '
	'stroke-linejoin="round" aria-hidden="true">'
	'<rect x="3" y="4" width="18" height="16" rx="3"/>'
	'<circle cx="9" cy="10" r="2"/>'
	'<path d="m21 16-5-5-6 6-2-2-5 5"/>'
	"</svg>"
)

_SEARCH_SVG = (
	'<svg viewBox="0 0 20 20" width="15" height="15" fill="none" '
	'stroke="currentColor" stroke-width="1.9" stroke-linecap="round" '
	'stroke-linejoin="round" aria-hidden="true">'
	'<circle cx="9" cy="9" r="5.5"/>'
	'<path d="m13.2 13.2 3.8 3.8"/>'
	"</svg>"
)


def _esc(text: str) -> str:
	return html.escape(str(text), quote=True)


def _safe_http_url(url: str | None) -> str | None:
	if not url or not isinstance(url, str):
		return None
	cleaned = url.strip()
	if not cleaned or "\r" in cleaned or "\n" in cleaned:
		return None
	try:
		parsed = urlparse(cleaned)
	except ValueError:
		return None
	if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
		return None
	return cleaned


def _safe_https_url(url: str | None) -> str | None:
	cleaned = _safe_http_url(url)
	if not cleaned:
		return None
	if urlparse(cleaned).scheme.lower() != "https":
		return None
	return cleaned


def _format_rating(rating: float | None, reviews: int | None) -> str:
	if rating is None:
		return ""
	if reviews is None:
		return f"★ {rating:.1f}"
	if reviews >= 1000:
		reviews_label = f"{reviews / 1000:.1f}".rstrip("0").rstrip(".") + "k"
	else:
		reviews_label = str(reviews)
	return f"★ {rating:.1f} ({reviews_label})"


def _format_distance_approx(km: float | None) -> str:
	if km is None:
		return ""
	if km >= 1.0:
		return f"cách trung tâm ~{round(km)} km"
	val = f"{km:.1f}".replace(".", ",")
	return f"cách trung tâm ~{val} km"


def _format_nearest_stop(day_number: int, km: float | None) -> str:
	if km is None:
		return ""
	val = f"{km:.1f}".replace(".", ",")
	return f"cách điểm gần nhất ~{val} km (Ngày {day_number})"


def _meal_label(activity: ItineraryActivity) -> str:
	if not activity.is_meal:
		return ""
	lowered = activity.title.strip().lower()
	if lowered.startswith("ăn sáng"):
		return "Ăn sáng"
	if lowered.startswith("ăn trưa"):
		return "Ăn trưa"
	if lowered.startswith("ăn tối"):
		return "Ăn tối"
	if activity.category == "cafe":
		return ""
	if activity.start_time is not None:
		minutes = activity.start_time.hour * 60 + activity.start_time.minute
		if minutes < 10 * 60 + 30:
			return "Ăn sáng"
		if minutes < 15 * 60 + 30:
			return "Ăn trưa"
		return "Ăn tối"
	return "Bữa ăn"


def _category_label(category: str | None) -> str:
	if not category:
		return ""
	return _CATEGORY_LABELS.get(category, category)


def _option_letter(index: int) -> str:
	if 0 <= index < 26:
		return chr(ord("A") + index)
	return f"G{index - 25}"


def _day_color(day_index: int, is_all: bool) -> str:
	if not is_all:
		return SINGLE_DAY_COLOR
	return DAY_COLORS[day_index % len(DAY_COLORS)]


def _render_photo_html(thumbnail: str | None, alt: str, badge_html: str) -> str:
	safe_thumb = _safe_http_url(thumbnail)
	if safe_thumb:
		media = (
			f'<img class="tb-img" src="{_esc(safe_thumb)}" alt="{_esc(alt)}" '
			'loading="lazy" referrerpolicy="no-referrer">'
			f'<div class="tb-placeholder" hidden>{_PLACEHOLDER_SVG}</div>'
		)
	else:
		media = f'<div class="tb-placeholder">{_PLACEHOLDER_SVG}</div>'
	return f'<div class="tb-media">{media}{badge_html}</div>'


def _render_title_html(title: str, query_name: str, destination: str) -> str:
	raw_url = place_url(query_name, destination)
	safe_url = _safe_https_url(raw_url)
	if safe_url:
		return (
			f'<a class="tb-title" href="{_esc(safe_url)}" '
			f'target="_blank" rel="noopener noreferrer">{_esc(title)}</a>'
		)
	return f'<span class="tb-title">{_esc(title)}</span>'


def _render_day_select_html(day_numbers: Sequence[int], default_day: int, aria_label: str) -> str:
	if not day_numbers:
		return ""
	selected = default_day if default_day in day_numbers else day_numbers[0]
	opts = "".join(
		f'<option value="{n}"{" selected" if n == selected else ""}>Ngày {n}</option>'
		for n in day_numbers
	)
	return f'<select class="tb-day-select" aria-label="{_esc(aria_label)}">{opts}</select>'


def _norm_eq(a: str, b: str) -> bool:
	return bool(a and b and normalize_name(a) == normalize_name(b))


def _clean_extra_description(activity: ItineraryActivity) -> str:
	"""Strip echoed leading HH:MM, title and place name so old descriptions stay clean."""
	raw = (activity.description or "").strip()
	if not raw:
		return ""
	stripped = _LEADING_TIME_RE.sub("", raw).strip()
	if not stripped:
		return ""
	title = (activity.title or "").strip()
	place = (activity.location or "").strip()
	kept: list[str] = []
	for raw_seg in stripped.split("|"):
		seg = raw_seg.strip()
		if not seg or _norm_eq(seg, title) or _norm_eq(seg, place):
			continue
		candidate = seg
		if title and candidate.lower().startswith(title.lower()):
			rest = candidate[len(title) :].lstrip(" -–—:,.·")
			if not rest or _norm_eq(rest, place):
				continue
			candidate = rest
		if place and candidate.lower().startswith(place.lower()):
			rest = candidate[len(place) :].lstrip(" -–—:,.·")
			if not rest or _norm_eq(rest, title):
				continue
			candidate = rest
		if candidate and not _norm_eq(candidate, title) and not _norm_eq(candidate, place):
			kept.append(candidate)
	return " · ".join(kept)


def _price_line_text(activity: ItineraryActivity) -> str:
	formatted = format_price(
		activity.price_min,
		activity.price_max,
		activity_price_kind(activity),
	)
	if not formatted:
		return ""
	if formatted == "Miễn phí":
		return formatted
	return f"{formatted} · ước tính"


def _detail_data_attrs(
	*,
	source: str,
	place_id: str | None,
	name: str,
	category: str | None,
	is_meal: bool,
	address: str,
	rating: float | None,
	reviews: int | None,
	price_text: str,
	thumbnail: str | None,
	lat: float | None,
	lon: float | None,
) -> str:
	safe_thumb = _safe_http_url(thumbnail) or ""
	return (
		f' data-source="{_esc(source)}"'
		f' data-place-id="{_esc(place_id or "")}"'
		f' data-place-name="{_esc(name)}"'
		f' data-category="{_esc(category or "")}"'
		f' data-is-meal="{"1" if is_meal else "0"}"'
		f' data-address="{_esc(address or "")}"'
		f' data-rating="{_esc("" if rating is None else f"{rating:.1f}")}"'
		f' data-reviews="{_esc("" if reviews is None else str(reviews))}"'
		f' data-price-text="{_esc(price_text or "")}"'
		f' data-thumbnail="{_esc(safe_thumb)}"'
		f' data-lat="{_esc("" if lat is None else str(lat))}"'
		f' data-lon="{_esc("" if lon is None else str(lon))}"'
	)


def _render_activity_card(
	card_id: str,
	day_number: int,
	activity_index: int,
	number: int,
	color: str,
	activity: ItineraryActivity,
	destination: str,
) -> str:
	has_coords = activity.lat is not None and activity.lon is not None
	badge_html = (
		f'<span class="tb-badge" style="background:{_esc(color)}">{number}</span>'
	)
	photo_html = _render_photo_html(activity.thumbnail, activity.title, badge_html)

	meta_parts: list[str] = []
	if activity.start_time is not None:
		meta_parts.append(f'<span class="tb-time">{activity.start_time.strftime("%H:%M")}</span>')
	meal = _meal_label(activity)
	if meal:
		meta_parts.append(f'<span class="tb-chip tb-chip-meal">{_esc(meal)}</span>')
	cat = _category_label(activity.category)
	if cat:
		meta_parts.append(f'<span class="tb-chip">{_esc(cat)}</span>')
	remove_btn = (
		f'<button type="button" class="tb-btn-remove" '
		f'data-action="remove-activity" data-day="{day_number}" data-index="{activity_index}" '
		f'title="Bỏ khỏi lịch trình">✕ Bỏ</button>'
	)
	top_row_html = (
		'<div class="tb-card-top">'
		f'<div class="tb-meta">{"".join(meta_parts)}</div>'
		f"{remove_btn}"
		"</div>"
	)

	query_name = activity.location or activity.title
	title_html = _render_title_html(activity.title, query_name, destination)

	place_text = (activity.location or "").strip()
	place_html = (
		f'<div class="tb-place">{_esc(place_text)}</div>'
		if place_text and not _norm_eq(place_text, activity.title)
		else ""
	)

	info_parts: list[str] = []
	rating_text = _format_rating(activity.rating, activity.reviews)
	if rating_text:
		info_parts.append(f'<span class="tb-rating">{_esc(rating_text)}</span>')
	if not has_coords:
		info_parts.append('<span class="tb-no-loc">chưa có vị trí</span>')
	info_html = f'<div class="tb-info">{"".join(info_parts)}</div>' if info_parts else ""

	price_text = _price_line_text(activity)
	price_html = f'<div class="tb-price">{_esc(price_text)}</div>' if price_text else ""

	extra_desc = _clean_extra_description(activity)
	desc_html = f'<p class="tb-desc">{_esc(extra_desc)}</p>' if extra_desc else ""

	no_pin_attr = ' data-has-coords="0"' if not has_coords else ' data-has-coords="1"'
	detail_attrs = _detail_data_attrs(
		source="itinerary",
		place_id=activity.place_id,
		name=query_name,
		category=activity.category or ("food" if activity.is_meal else "sight"),
		is_meal=activity.is_meal,
		address=place_text,
		rating=activity.rating,
		reviews=activity.reviews,
		price_text=price_text,
		thumbnail=activity.thumbnail,
		lat=activity.lat,
		lon=activity.lon,
	)
	return (
		f'<article class="tb-card" data-id="{_esc(card_id)}" tabindex="0"{no_pin_attr}{detail_attrs}>'
		f"{photo_html}"
		'<div class="tb-body">'
		f"{top_row_html}{title_html}{place_html}{info_html}{price_html}{desc_html}"
		"</div></article>"
	)


def _render_option_card(
	card_id: str,
	option_index: int,
	letter: str,
	option: ItineraryOption,
	destination: str,
	day_numbers: Sequence[int],
	default_day: int,
) -> str:
	has_coords = option.lat is not None and option.lon is not None
	badge_html = f'<span class="tb-badge tb-badge-opt">{_esc(letter)}</span>'
	photo_html = _render_photo_html(option.thumbnail, option.name, badge_html)

	meta_parts: list[str] = []
	cat = _category_label(option.category)
	if cat:
		meta_parts.append(f'<span class="tb-chip">{_esc(cat)}</span>')
	dist_label = _format_distance_approx(option.distance_km)
	if dist_label:
		meta_parts.append(f'<span class="tb-dist">{_esc(dist_label)}</span>')
	meta_html = f'<div class="tb-meta">{"".join(meta_parts)}</div>' if meta_parts else ""

	title_html = _render_title_html(option.name, option.name, destination)

	info_parts: list[str] = []
	rating_text = _format_rating(option.rating, option.reviews)
	if rating_text:
		info_parts.append(f'<span class="tb-rating">{_esc(rating_text)}</span>')
	if not has_coords:
		info_parts.append('<span class="tb-no-loc">chưa có vị trí</span>')
	info_html = f'<div class="tb-info">{"".join(info_parts)}</div>' if info_parts else ""

	actions_html = ""
	if day_numbers:
		select_html = _render_day_select_html(day_numbers, default_day, f"Chọn ngày cho {option.name}")
		actions_html = (
			'<div class="tb-actions">'
			f"{select_html}"
			f'<button type="button" class="tb-btn tb-btn-primary" '
			f'data-action="add-option" data-index="{option_index}">＋ Thêm vào ngày</button>'
			"</div>"
		)

	no_pin_attr = ' data-has-coords="0"' if not has_coords else ' data-has-coords="1"'
	return (
		f'<article class="tb-card tb-card-opt" data-id="{_esc(card_id)}" tabindex="0"{no_pin_attr}>'
		f"{photo_html}"
		'<div class="tb-body">'
		f"{meta_html}{title_html}{info_html}{actions_html}"
		"</div></article>"
	)


def _scheduled_place_ids(itinerary: Itinerary) -> set[str]:
	return {
		act.place_id
		for day in itinerary.days
		for act in day.activities
		if act.place_id
	}


def _render_search_result_card(
	card_id: str,
	number: int,
	place: Place,
	destination: str,
	day_numbers: Sequence[int],
	nearest_day: int,
	nearest_km: float | None,
	in_trip: bool,
) -> str:
	badge_html = f'<span class="tb-badge tb-badge-search">{number}</span>'
	photo_html = _render_photo_html(place.thumbnail, place.name, badge_html)

	meta_parts: list[str] = []
	cat = _category_label(place.category)
	if cat:
		meta_parts.append(f'<span class="tb-chip">{_esc(cat)}</span>')
	if in_trip:
		meta_parts.append('<span class="tb-chip tb-chip-in-trip">✓ Đã có trong lịch</span>')
	meta_html = f'<div class="tb-meta">{"".join(meta_parts)}</div>' if meta_parts else ""

	title_html = _render_title_html(place.name, place.name, destination)

	info_parts: list[str] = []
	rating_text = _format_rating(place.rating, place.reviews)
	if rating_text:
		info_parts.append(f'<span class="tb-rating">{_esc(rating_text)}</span>')
	nearest_text = _format_nearest_stop(nearest_day, nearest_km)
	if nearest_text:
		info_parts.append(f'<span class="tb-nearest">{_esc(nearest_text)}</span>')
	info_html = f'<div class="tb-info">{"".join(info_parts)}</div>' if info_parts else ""

	addr = (place.address or "").strip()
	addr_html = f'<div class="tb-place">{_esc(addr)}</div>' if addr and not _norm_eq(addr, place.name) else ""

	select_html = _render_day_select_html(day_numbers, nearest_day, f"Chọn ngày cho {place.name}")
	actions_html = (
		'<div class="tb-actions">'
		f"{select_html}"
		f'<button type="button" class="tb-btn tb-btn-primary" '
		f'data-action="add-search" data-place-id="{_esc(place.place_id)}">＋ Thêm</button>'
		f'<button type="button" class="tb-btn tb-btn-ghost" '
		f'data-action="ask-assistant" data-place-id="{_esc(place.place_id)}" '
		f'data-name="{_esc(place.name)}">Hỏi trợ lý</button>'
		"</div>"
	)

	detail_attrs = _detail_data_attrs(
		source="search",
		place_id=place.place_id,
		name=place.name,
		category=place.category,
		is_meal=False,
		address=addr,
		rating=place.rating,
		reviews=place.reviews,
		price_text=place.price or "",
		thumbnail=place.thumbnail,
		lat=place.lat,
		lon=place.lon,
	)
	return (
		f'<article class="tb-card tb-card-search" data-id="{_esc(card_id)}" tabindex="0" data-has-coords="1"{detail_attrs}>'
		f"{photo_html}"
		'<div class="tb-body">'
		f"{meta_html}{title_html}{info_html}{addr_html}{actions_html}"
		"</div></article>"
	)


def _render_search_panel(
	search_result: PlaceSearchResult,
	itinerary: Itinerary,
	destination: str,
	day_numbers: Sequence[int],
) -> tuple[str, list[dict]]:
	scheduled_ids = _scheduled_place_ids(itinerary)
	cards_html: list[str] = []
	markers: list[dict] = []

	for idx, place in enumerate(search_result.places):
		card_id = f"sr-{idx}"
		number = idx + 1
		nearest_day, nearest_km = pick_nearest_day(itinerary, place.lat, place.lon)
		in_trip = place.place_id in scheduled_ids
		cards_html.append(
			_render_search_result_card(
				card_id=card_id,
				number=number,
				place=place,
				destination=destination,
				day_numbers=day_numbers,
				nearest_day=nearest_day,
				nearest_km=nearest_km,
				in_trip=in_trip,
			)
		)
		markers.append(
			{
				"id": card_id,
				"kind": "search",
				"label": str(number),
				"name": place.name,
				"lat": float(place.lat),
				"lon": float(place.lon),
				"color": SEARCH_PIN_COLOR,
			}
		)

	query_chip = (
		f'<span class="tb-search-query">“{_esc(search_result.query)}”</span>'
		if search_result.query
		else ""
	)
	count_html = (
		f'<span class="tb-search-count">{len(search_result.places)} kết quả</span>'
		if search_result.places
		else ""
	)
	header_html = (
		'<div class="tb-search-head">'
		'<button type="button" class="tb-back-btn" data-action="close-search">← Lịch trình</button>'
		'<div class="tb-search-head-title">Kết quả tìm '
		f"{query_chip}{count_html}"
		"</div>"
		"</div>"
	)

	if search_result.message and not cards_html:
		cls = "tb-search-msg tb-search-msg-err" if search_result.is_error else "tb-search-msg"
		body_html = f'<div class="{cls}">{_esc(search_result.message)}</div>'
	elif not cards_html:
		body_html = '<div class="tb-search-msg">Không tìm thấy kết quả phù hợp.</div>'
	else:
		body_html = f'<div class="tb-search-cards">{"".join(cards_html)}</div>'

	return f"{header_html}{body_html}", markers


def _render_day_actions_html(
	day: ItineraryDay,
	destination: str,
	transport: str,
) -> str:
	parts: list[str] = []
	for warning in day.warnings:
		parts.append(f'<div class="tb-warn">{_esc(warning)}</div>')

	day_locations = [a.location or a.title for a in day.activities]
	day_urls = day_directions_urls(day_locations, destination, transport)
	link_items: list[str] = []
	for part_idx, url in enumerate(day_urls, start=1):
		safe_url = _safe_https_url(url)
		if not safe_url:
			continue
		label = (
			f"Mở lộ trình ngày {day.day_number} trên Google Maps"
			if len(day_urls) == 1
			else f"Mở lộ trình ngày {day.day_number} trên Google Maps (chặng {part_idx}/{len(day_urls)})"
		)
		link_items.append(
			f'<a class="tb-btn tb-btn-ghost tb-action-link" href="{_esc(safe_url)}" '
			f'target="_blank" rel="noopener noreferrer">{_esc(label)}</a>'
		)
	if link_items:
		parts.append(f'<div class="tb-day-links">{"".join(link_items)}</div>')

	if day.suggestion:
		sugg_lines: list[str] = []
		for new_pos, old_idx in enumerate(day.suggestion.order):
			if not (0 <= old_idx < len(day.activities)):
				continue
			slot_time = day.activities[new_pos].start_time if new_pos < len(day.activities) else None
			time_str = slot_time.strftime("%H:%M") if slot_time else "—"
			sugg_lines.append(
				f'<li><span class="tb-time">{_esc(time_str)}</span> {_esc(day.activities[old_idx].title)}</li>'
			)
		suggested_locations = [
			day.activities[old_idx].location or day.activities[old_idx].title
			for old_idx in day.suggestion.order
			if 0 <= old_idx < len(day.activities)
		]
		suggested_urls = day_directions_urls(suggested_locations, destination, transport)
		sugg_links: list[str] = []
		for part_idx, url in enumerate(suggested_urls, start=1):
			safe_url = _safe_https_url(url)
			if not safe_url:
				continue
			label = (
				"Xem lộ trình đề xuất trên Google Maps"
				if len(suggested_urls) == 1
				else f"Xem lộ trình đề xuất (chặng {part_idx}/{len(suggested_urls)})"
			)
			sugg_links.append(
				f'<a class="tb-btn tb-btn-ghost tb-action-link" href="{_esc(safe_url)}" '
				f'target="_blank" rel="noopener noreferrer">{_esc(label)}</a>'
			)
		parts.append(
			'<div class="tb-suggestion">'
			f'<div class="tb-suggestion-title">Đổi thứ tự này tiết kiệm ~{int(day.suggestion.saved_minutes)} phút</div>'
			f'<ul class="tb-suggestion-list">{"".join(sugg_lines)}</ul>'
			'<div class="tb-actions">'
			f'<button type="button" class="tb-btn tb-btn-primary" '
			f'data-action="apply-route-suggestion" data-day="{day.day_number}">Áp dụng</button>'
			f'{"".join(sugg_links)}'
			"</div></div>"
		)

	return f'<div class="tb-day-actions">{"".join(parts)}</div>' if parts else ""


def _render_day_cards_and_legs(
	day: ItineraryDay,
	destination: str,
	color: str,
) -> tuple[str, list[dict]]:
	cards: list[str] = []
	markers: list[dict] = []
	for idx, activity in enumerate(day.activities):
		card_id = f"d{day.day_number}-{idx}"
		number = idx + 1
		cards.append(
			_render_activity_card(
				card_id,
				day.day_number,
				idx,
				number,
				color,
				activity,
				destination,
			)
		)
		if activity.lat is not None and activity.lon is not None:
			pin_name = (activity.location or "").strip() or activity.title
			markers.append(
				{
					"id": card_id,
					"kind": "day",
					"day": day.day_number,
					"label": str(number),
					"name": pin_name,
					"lat": float(activity.lat),
					"lon": float(activity.lon),
					"color": color,
					"single_color": SINGLE_DAY_COLOR,
					"all_color": color,
				}
			)
		if idx < len(day.legs) and day.legs[idx] is not None:
			leg = day.legs[idx]
			km_label = f"{leg.km:.1f}".replace(".", ",")
			cards.append(f'<div class="tb-leg">↓ {leg.minutes} phút · {km_label} km</div>')
	return "".join(cards), markers


def render_place_detail_html(
	details: PlaceDetails | dict[str, Any],
	*,
	is_food: bool,
	price_text: str = "",
) -> str:
	"""Render safe, escaped HTML for the inline place detail accordion (no repeated card header)."""
	d = details_to_dict(details) if isinstance(details, PlaceDetails) else dict(details or {})
	name = str(d.get("name") or "")
	address = str(d.get("address") or "")
	price_level = str(d.get("price_level") or "")
	description = str(d.get("description") or "").strip()
	description_auto = bool(d.get("description_auto"))
	hours_raw = d.get("hours") or []
	hours = [str(h).strip() for h in hours_raw if str(h).strip()]
	photos_raw = d.get("photos") or []
	max_photos = MAX_FOOD_PHOTOS if is_food else MAX_SIGHT_PHOTOS
	photos = [p for p in (_safe_http_url(u) for u in photos_raw) if p][:max_photos]
	reviews_raw = d.get("reviews") or []
	max_reviews = MAX_FOOD_REVIEWS if is_food else MAX_SIGHT_REVIEWS
	reviews = [r for r in reviews_raw if isinstance(r, dict) and str(r.get("text") or "").strip()][:max_reviews]
	menu_highlights_raw = d.get("menu_highlights") or []
	menu_url = _safe_https_url(d.get("menu_url"))
	maps_url = _safe_https_url(d.get("maps_url"))

	parts: list[str] = []

	if photos:
		photo_btns = []
		for idx, p_url in enumerate(photos):
			thumb_url = sized_photo_url(p_url) or p_url
			photo_btns.append(
				f'<button type="button" class="tb-detail-photo-btn" data-action="open-lightbox" '
				f'data-photo-idx="{idx}" data-full-src="{_esc(p_url)}" aria-label="Xem ảnh {idx + 1} của {_esc(name)}">'
				f'<img class="tb-detail-photo" src="{_esc(thumb_url)}" alt="{_esc(name)}" '
				'loading="lazy" referrerpolicy="no-referrer">'
				"</button>"
			)
		parts.append(f'<div class="tb-detail-photos">{"".join(photo_btns)}</div>')

	if is_food and price_level:
		parts.append(f'<div class="tb-detail-price-lvl-row"><span class="tb-detail-price-lvl">Mức giá: {_esc(price_level)}</span></div>')

	if description and (not is_food or not description_auto):
		auto_tag = ' <span class="tb-detail-auto">(tóm tắt tự động)</span>' if (not is_food and description_auto) else ""
		parts.append(f'<p class="tb-detail-desc">{_esc(description)}{auto_tag}</p>')

	if address:
		parts.append(f'<div class="tb-detail-row"><span class="tb-detail-label">Địa chỉ</span><span>{_esc(address)}</span></div>')

	if hours:
		hours_summary, cleaned_hours = format_hours_summary(hours)
		if hours_summary:
			if len(cleaned_hours) > 1:
				hour_items = "".join(f"<li>{_esc(h)}</li>" for h in cleaned_hours[:7])
				hours_html = (
					f'<div class="tb-detail-hours-summary">{_esc(hours_summary)}</div>'
					'<details class="tb-hours-details">'
					'<summary class="tb-hours-toggle">Xem giờ từng ngày</summary>'
					f'<ul class="tb-detail-hours">{hour_items}</ul>'
					"</details>"
				)
			else:
				hours_html = f'<div class="tb-detail-hours-summary">{_esc(hours_summary)}</div>'
			parts.append(f'<div class="tb-detail-block"><div class="tb-detail-label">Giờ mở cửa</div>{hours_html}</div>')

	if is_food:
		menu_items = [m for m in menu_highlights_raw if isinstance(m, dict) and str(m.get("title") or "").strip()]
		if menu_items:
			cards = []
			for m in menu_items[:8]:
				m_title = _esc(str(m.get("title") or "").strip())
				m_price = _esc(str(m.get("price") or "").strip())
				m_thumb_raw = _safe_http_url(m.get("thumbnail"))
				m_thumb = sized_photo_url(m_thumb_raw, width=120, height=120) if m_thumb_raw else ""
				img_html = (
					f'<img class="tb-menu-img" src="{_esc(m_thumb)}" alt="{m_title}" '
					'loading="lazy" referrerpolicy="no-referrer">'
					if m_thumb
					else ""
				)
				price_html = f'<span class="tb-menu-price">{m_price}</span>' if m_price else ""
				cards.append(
					f'<div class="tb-menu-item">{img_html}<div class="tb-menu-meta"><span class="tb-menu-title">{m_title}</span>{price_html}</div></div>'
				)
			menu_link_html = (
				f'<a class="tb-detail-ext-link" href="{_esc(menu_url)}" target="_blank" rel="noopener noreferrer">Xem menu</a>'
				if menu_url
				else ""
			)
			parts.append(
				'<div class="tb-detail-block">'
				f'<div class="tb-detail-label">Menu nổi bật</div>'
				f'<div class="tb-menu-list">{"".join(cards)}</div>'
				f"{menu_link_html}"
				"</div>"
			)
		elif menu_url:
			parts.append(
				'<div class="tb-detail-block">'
				'<div class="tb-detail-label">Menu</div>'
				f'<a class="tb-btn tb-btn-ghost tb-action-link" href="{_esc(menu_url)}" '
				'target="_blank" rel="noopener noreferrer">Xem menu</a>'
				"</div>"
			)

	if reviews:
		rev_cards = []
		for r in reviews:
			author = _esc(str(r.get("author_first_name") or "Khách"))
			r_rating = r.get("rating")
			r_star = f'★ {float(r_rating):.1f}'.replace(".0", "") if isinstance(r_rating, (int, float)) else ""
			r_date = str(r.get("relative_date") or "").strip()
			r_text = str(r.get("text") or "").strip()
			meta_parts = [f'<span class="tb-rev-author">{author}</span>']
			if r_star:
				meta_parts.append(f'<span class="tb-rev-star">{_esc(r_star)}</span>')
			if r_date:
				meta_parts.append(f'<span class="tb-rev-date">{_esc(r_date)}</span>')
			more_btn = '<button type="button" class="tb-rev-more" data-action="toggle-review" hidden>Xem thêm</button>'
			rev_cards.append(
				'<div class="tb-rev">'
				f'<div class="tb-rev-head">{"".join(meta_parts)}</div>'
				f'<p class="tb-rev-text">{_esc(r_text)}</p>'
				f"{more_btn}"
				"</div>"
			)
		parts.append(
			'<div class="tb-detail-block">'
			f'<div class="tb-detail-label">Đánh giá gần đây</div>'
			f"{''.join(rev_cards)}"
			"</div>"
		)

	if maps_url:
		parts.append(
			'<div class="tb-detail-footer">'
			f'<a class="tb-btn tb-btn-primary tb-action-link" href="{_esc(maps_url)}" '
			'target="_blank" rel="noopener noreferrer">Mở trên Google Maps</a>'
			"</div>"
		)

	return f'<div class="tb-detail-content">{"".join(parts)}</div>'


def render_place_detail_error_html() -> str:
	return (
		'<div class="tb-detail-error">'
		'<p>Không tải được thông tin địa điểm này</p>'
		'<button type="button" class="tb-btn tb-btn-ghost" data-action="retry-detail">Thử lại</button>'
		"</div>"
	)


def _build_place_detail_payload(place_detail: dict | None) -> dict | None:
	if not isinstance(place_detail, dict):
		return None
	status = str(place_detail.get("status") or "")
	key = str(place_detail.get("request_key") or "")
	if status == "error":
		return {
			"request_key": key,
			"status": "error",
			"html": render_place_detail_error_html(),
			"photos": [],
		}
	if status == "ready" and place_detail.get("details") is not None:
		details = place_detail["details"]
		is_food = bool(place_detail.get("is_food"))
		price_text = str(place_detail.get("price_text") or "")
		d_dict = details_to_dict(details) if isinstance(details, PlaceDetails) else dict(details)
		max_photos = MAX_FOOD_PHOTOS if is_food else MAX_SIGHT_PHOTOS
		safe_photos = [p for p in (_safe_http_url(u) for u in (d_dict.get("photos") or [])) if p][:max_photos]
		return {
			"request_key": key,
			"status": "ready",
			"html": render_place_detail_html(d_dict, is_food=is_food, price_text=price_text),
			"photos": safe_photos,
			"place_id": str(d_dict.get("place_id") or ""),
		}
	return None


def build_catalog_payload(catalog: Sequence[Place]) -> list[dict]:
	items: list[dict] = []
	seen: set[str] = set()
	for place in catalog:
		if not place.place_id or place.place_id in seen:
			continue
		seen.add(place.place_id)
		cat_label = _category_label(place.category)
		items.append(
			{
				"place_id": place.place_id,
				"name": place.name,
				"category": place.category,
				"category_label": cat_label,
				"rating_text": _format_rating(place.rating, place.reviews),
				"rating": float(place.rating) if place.rating is not None else 0.0,
				"reviews": int(place.reviews) if place.reviews is not None else 0,
				"norm_name": normalize_name(place.name),
				"norm_cat": normalize_name(f"{place.category} {cat_label}"),
			}
		)
	return items


def build_trip_board_payload(
	itinerary: Itinerary,
	destination: str,
	selected_day: int | str = "all",
	*,
	start_date: date | None = None,
	catalog: Sequence[Place] = (),
	search_result: PlaceSearchResult | None = None,
	transport: str = "motorbike",
	trip_key: str = "",
	selected_day_seq: int = 0,
	place_detail: dict | None = None,
) -> dict:
	"""Build JSON-serializable payload for the st.components.v2 trip board."""
	is_all = selected_day == "all"
	day_numbers = [d.day_number for d in itinerary.days]
	days_payload: list[dict] = []
	all_markers: list[dict] = []
	selected_sections_html: list[str] = []
	selected_markers: list[dict] = []

	for day_idx, day in enumerate(itinerary.days):
		all_color = _day_color(day_idx, True)
		cleaned_title = clean_day_title(day.title)
		title_suffix = f" · {cleaned_title}" if cleaned_title else ""
		heading = f"Ngày {day.day_number}{title_suffix}"
		day_total_text = format_day_total(day.activities)
		day_total_html = (
			f'<div class="tb-day-total">{_esc(day_total_text)}</div>'
			if day_total_text
			else ""
		)
		warn_html = "".join(f'<div class="tb-warn">{_esc(w)}</div>' for w in day.warnings)
		all_header_html = (
			'<div class="tb-sec-head">'
			f'<div class="tb-sec-title"><span class="tb-dot" style="background:{_esc(all_color)}"></span>'
			f"{_esc(heading)}</div>"
			f"{day_total_html}"
			f"{warn_html}"
			"</div>"
		)
		all_cards_html, day_all_markers = _render_day_cards_and_legs(day, destination, all_color)
		all_section_html = f'<section class="tb-section" data-day="{day.day_number}">{all_header_html}{all_cards_html}</section>'

		single_header_html = (
			'<div class="tb-sec-head">'
			f'<div class="tb-sec-title"><span class="tb-dot" style="background:{_esc(SINGLE_DAY_COLOR)}"></span>'
			f"{_esc(heading)}</div>"
			f"{day_total_html}"
			"</div>"
		)
		single_cards_html, _ = _render_day_cards_and_legs(day, destination, SINGLE_DAY_COLOR)
		day_actions_html = _render_day_actions_html(day, destination, transport)
		single_section_html = (
			f'<section class="tb-section" data-day="{day.day_number}">'
			f"{single_header_html}{single_cards_html}{day_actions_html}"
			"</section>"
		)

		days_payload.append(
			{
				"day_number": day.day_number,
				"label": f"Ngày {day.day_number}",
				"title": cleaned_title,
				"color": all_color,
				"all_html": all_section_html,
				"single_html": single_section_html,
				"markers": day_all_markers,
			}
		)
		all_markers.extend(day_all_markers)

		if is_all:
			selected_sections_html.append(all_section_html)
			selected_markers.extend(day_all_markers)
		elif day.day_number == selected_day:
			selected_sections_html.append(single_section_html)
			for m in day_all_markers:
				selected_markers.append({**m, "color": SINGLE_DAY_COLOR})

	options_html = ""
	option_markers: list[dict] = []
	if itinerary.options:
		opt_cards: list[str] = []
		for idx, option in enumerate(itinerary.options):
			card_id = f"opt-{idx}"
			letter = _option_letter(idx)
			default_day, _ = pick_nearest_day(itinerary, option.lat, option.lon)
			opt_cards.append(
				_render_option_card(
					card_id,
					idx,
					letter,
					option,
					destination,
					day_numbers,
					default_day,
				)
			)
			if option.lat is not None and option.lon is not None:
				opt_marker = {
					"id": card_id,
					"kind": "option",
					"day": None,
					"label": letter,
					"name": option.name,
					"lat": float(option.lat),
					"lon": float(option.lon),
					"color": "#d97706",
					"single_color": "#d97706",
					"all_color": "#d97706",
				}
				option_markers.append(opt_marker)
				selected_markers.append(opt_marker)
		options_html = (
			'<section class="tb-section tb-section-opt">'
			'<div class="tb-sec-head">'
			'<div class="tb-sec-title"><span class="tb-dot tb-dot-opt"></span>Gợi ý thêm</div>'
			"</div>"
			f'{"".join(opt_cards)}'
			"</section>"
		)
		selected_sections_html.append(options_html)

	empty_card_html = (
		'<div class="tb-empty">Chưa có hoạt động nào để hiển thị.</div>'
		if not selected_sections_html
		else ""
	)
	list_html = "".join(selected_sections_html) + empty_card_html

	search_payload = None
	if search_result is not None:
		results_html, search_markers = _render_search_panel(
			search_result,
			itinerary,
			destination,
			day_numbers,
		)
		search_payload = {
			"query": search_result.query,
			"results_html": results_html,
			"markers": search_markers,
			"message": search_result.message,
			"is_error": search_result.is_error,
		}
		view_key = f"search:{search_result.query}:{len(search_markers)}"
	else:
		day_marker_sig = ",".join(m["id"] for m in selected_markers if m["kind"] == "day")
		view_key = f"day:{selected_day}:{day_marker_sig}"

	resolved_trip_key = trip_key or f"{normalize_name(destination)}:{start_date or ''}:{len(itinerary.days)}"

	return {
		"style_url": MAP_STYLE_URL,
		"maplibre_js_url": MAPLIBRE_JS_URL,
		"maplibre_js_sri": MAPLIBRE_JS_SRI,
		"webgl_fallback_text": WEBGL_FALLBACK_TEXT,
		"destination": destination,
		"trip_key": resolved_trip_key,
		"day_options": ["all", *day_numbers],
		"selected_day": selected_day,
		"selected_day_seq": int(selected_day_seq),
		"view_key": view_key,
		"days": days_payload,
		"options_html": options_html,
		"option_markers": option_markers,
		"all_markers": all_markers + option_markers,
		"list_html": list_html,
		"markers": selected_markers,
		"search": search_payload,
		"catalog": build_catalog_payload(catalog),
		"place_detail": _build_place_detail_payload(place_detail),
	}


TRIP_BOARD_HTML = f"""
<link rel="stylesheet" href="{MAPLIBRE_CSS_URL}" integrity="{MAPLIBRE_CSS_SRI}" crossorigin="">
<div class="tb-root">
	<div class="tb-tabs-bar">
		<div class="tb-tabs" id="tb-tabs" role="tablist" aria-label="Chọn ngày">
			<div class="tb-tab-indicator" id="tb-tab-indicator" aria-hidden="true"></div>
		</div>
	</div>
	<div class="tb-wrap">
		<div class="tb-list" id="tb-list"></div>
		<div class="tb-map-col">
			<div class="tb-map-box">
				<div class="tb-search-wrap" id="tb-search-wrap">
					<div class="tb-search-bar">
						<span class="tb-search-icon" aria-hidden="true">{_SEARCH_SVG}</span>
						<input
							type="text"
							class="tb-search-input"
							id="tb-search-input"
							placeholder="Tìm quán, điểm tham quan…"
							autocomplete="off"
							aria-label="Tìm quán, điểm tham quan"
						>
						<button type="button" class="tb-search-clear" id="tb-search-clear" hidden aria-label="Xóa tìm kiếm">✕</button>
					</div>
					<div class="tb-suggest" id="tb-suggest" hidden role="listbox"></div>
				</div>
				<div id="tb-map"></div>
				<div class="tb-map-empty" id="tb-map-empty">Chưa có tọa độ để vẽ bản đồ.</div>
			</div>
			<div class="tb-legend">
				<span class="tb-legend-item"><span class="tb-legend-pin">1</span>Điểm trong lịch</span>
				<span class="tb-legend-item"><span class="tb-legend-pin tb-legend-pin-opt">A</span>Gợi ý thêm (chưa có trong lịch)</span>
				<span class="tb-legend-item" id="tb-legend-search" hidden><span class="tb-legend-pin tb-legend-pin-search">1</span>Kết quả tìm</span>
			</div>
		</div>
	</div>
	<div class="tb-lightbox" id="tb-lightbox" hidden role="dialog" aria-modal="true" aria-label="Xem ảnh địa điểm">
		<button type="button" class="tb-lb-close" id="tb-lb-close" aria-label="Đóng ảnh">✕</button>
		<button type="button" class="tb-lb-nav tb-lb-prev" id="tb-lb-prev" aria-label="Ảnh trước">‹</button>
		<img class="tb-lb-img" id="tb-lb-img" alt="Ảnh địa điểm" referrerpolicy="no-referrer">
		<button type="button" class="tb-lb-nav tb-lb-next" id="tb-lb-next" aria-label="Ảnh tiếp theo">›</button>
		<div class="tb-lb-count" id="tb-lb-count"></div>
	</div>
</div>
"""

TRIP_BOARD_CSS = """
:host {
	display: block;
	width: 100%;
	color: #16302a;
	font-family: "Be Vietnam Pro", system-ui, -apple-system, sans-serif;
}
* { box-sizing: border-box; }
.tb-root {
	width: 100%;
	color: #16302a;
	font-family: "Be Vietnam Pro", system-ui, -apple-system, sans-serif;
}
/* Day tabs with sliding indicator */
.tb-tabs-bar {
	margin: 0 0 10px;
}
.tb-tabs {
	position: relative;
	display: inline-flex;
	align-items: center;
	gap: 4px;
	max-width: 100%;
	overflow-x: auto;
	padding: 4px;
	border-radius: 11px;
	background: #eef4f1;
	border: 1px solid #d6e3dc;
	scrollbar-width: none;
}
.tb-tabs::-webkit-scrollbar { display: none; }
.tb-tab-indicator {
	position: absolute;
	top: 4px;
	bottom: 4px;
	left: 0;
	border-radius: 8px;
	background: #ffffff;
	border: 1px solid #c2d4cb;
	box-shadow: 0 1px 3px rgba(22, 48, 42, 0.08);
	pointer-events: none;
	transform: translateX(4px);
	width: 0;
	transition: transform 0.22s cubic-bezier(0.22, 1, 0.36, 1), width 0.22s cubic-bezier(0.22, 1, 0.36, 1);
	z-index: 0;
}
.tb-tab {
	position: relative;
	z-index: 1;
	flex: 0 0 auto;
	border: none;
	background: transparent;
	color: #4f6660;
	font-family: inherit;
	font-size: 13px;
	font-weight: 500;
	line-height: 1.3;
	padding: 6px 12px;
	border-radius: 8px;
	cursor: pointer;
	white-space: nowrap;
	transition: color 0.16s ease;
}
.tb-tab:hover { color: #16302a; }
.tb-tab:focus-visible {
	outline: 2px solid #1f6f5c;
	outline-offset: -2px;
}
.tb-tab.is-active {
	color: #1f6f5c;
	font-weight: 700;
}
.tb-wrap {
	container-type: inline-size;
	container-name: tb;
	display: flex;
	gap: 12px;
	height: 640px;
	width: 100%;
	padding: 2px;
	background: #fbfcfb;
	color: #16302a;
	font-family: "Be Vietnam Pro", system-ui, -apple-system, sans-serif;
}
.tb-list {
	flex: 0 0 45%;
	min-width: 0;
	height: 636px;
	overflow-y: auto;
	padding-right: 8px;
	padding-bottom: 72px;
	scrollbar-gutter: stable;
	scrollbar-width: thin;
	scrollbar-color: #c2d4cb transparent;
	opacity: 1;
	transform: translateY(0);
}
.tb-list.is-leaving {
	opacity: 0;
	transform: translateY(8px);
	transition: opacity 150ms ease, transform 150ms ease;
}
.tb-list.is-entering {
	opacity: 0;
	transform: translateY(8px);
	transition: none;
}
.tb-list.is-entered {
	opacity: 1;
	transform: translateY(0);
	transition: opacity 250ms ease, transform 250ms ease;
}
.tb-list::-webkit-scrollbar { width: 6px; }
.tb-list::-webkit-scrollbar-thumb { background: #c2d4cb; border-radius: 999px; }
.tb-list::-webkit-scrollbar-track { background: transparent; }

/* Inline accordion panel directly under the clicked card (height transition ~250ms) */
.tb-card.is-expanded {
	border-color: #1f6f5c;
	background: #f4f9f7;
	border-bottom-left-radius: 0;
	border-bottom-right-radius: 0;
	border-bottom-color: #d6e3dc;
}
.tb-accordion {
	display: grid;
	grid-template-rows: 0fr;
	opacity: 0;
	margin: 0;
	transition: grid-template-rows 250ms cubic-bezier(0.22, 1, 0.36, 1), opacity 200ms ease;
}
.tb-accordion.is-open {
	grid-template-rows: 1fr;
	opacity: 1;
}
.tb-accordion-inner {
	overflow: hidden;
	min-height: 0;
}
.tb-accordion-body {
	background: #fbfcfb;
	border: 1px solid #1f6f5c;
	border-top: none;
	border-radius: 0 0 12px 12px;
	padding: 12px;
	box-shadow: 0 4px 12px rgba(22, 48, 42, 0.08);
}
.tb-accordion + .tb-card { margin-top: 8px; }
.tb-accordion + .tb-leg { margin-top: 4px; }
.tb-detail-content {
	display: flex;
	flex-direction: column;
	gap: 10px;
}
.tb-detail-meta { display: flex; gap: 6px; align-items: center; }
.tb-detail-title {
	margin: 0;
	font-size: 17px;
	font-weight: 700;
	color: #16302a;
	line-height: 1.3;
}
.tb-detail-sub {
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 8px;
	font-size: 13px;
	color: #35524b;
}
.tb-detail-price-lvl-row { display: flex; align-items: center; }
.tb-detail-price-lvl {
	padding: 2px 8px;
	border-radius: 6px;
	background: #eef4f1;
	color: #35524b;
	font-size: 12px;
	font-weight: 500;
}
.tb-detail-price {
	font-size: 13px;
	font-weight: 600;
	color: #1f6f5c;
	font-variant-numeric: tabular-nums;
}
.tb-detail-photos {
	display: flex;
	gap: 8px;
	overflow-x: auto;
	padding-bottom: 4px;
	scrollbar-width: thin;
}
.tb-detail-photo-btn {
	flex: 0 0 160px;
	height: 112px;
	padding: 0;
	border: 1px solid #d6e3dc;
	border-radius: 10px;
	overflow: hidden;
	background: #eef4f1;
	cursor: zoom-in;
}
.tb-detail-photo-btn:focus-visible {
	outline: 2px solid #1f6f5c;
	outline-offset: 2px;
}
.tb-detail-photo {
	width: 100%;
	height: 100%;
	object-fit: cover;
	display: block;
}
.tb-detail-desc {
	margin: 0;
	font-size: 13.5px;
	line-height: 1.5;
	color: #16302a;
}
.tb-detail-auto {
	font-size: 11.5px;
	color: #6b7f79;
	font-style: italic;
}
.tb-detail-row {
	display: flex;
	flex-direction: column;
	gap: 2px;
	font-size: 13px;
	line-height: 1.45;
	color: #35524b;
}
.tb-detail-block {
	display: flex;
	flex-direction: column;
	gap: 6px;
	padding-top: 8px;
	border-top: 1px solid #e5eeea;
}
.tb-detail-label {
	font-size: 12.5px;
	font-weight: 600;
	color: #35524b;
}
.tb-detail-hours-summary {
	font-size: 12.5px;
	line-height: 1.45;
	color: #16302a;
}
.tb-hours-details {
	margin-top: 2px;
}
.tb-hours-toggle {
	cursor: pointer;
	font-size: 12px;
	font-weight: 600;
	color: #1f6f5c;
	list-style: none;
	display: inline-block;
}
.tb-hours-toggle::-webkit-details-marker { display: none; }
.tb-hours-toggle:hover { text-decoration: underline; }
.tb-detail-hours {
	margin: 4px 0 0;
	padding-left: 16px;
	font-size: 12.5px;
	line-height: 1.45;
	color: #35524b;
}
.tb-menu-list {
	display: grid;
	grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
	gap: 8px;
}
.tb-menu-item {
	display: flex;
	gap: 8px;
	align-items: center;
	padding: 6px;
	background: #ffffff;
	border: 1px solid #d6e3dc;
	border-radius: 9px;
}
.tb-menu-img {
	width: 44px;
	height: 44px;
	border-radius: 6px;
	object-fit: cover;
	flex-shrink: 0;
}
.tb-menu-meta {
	min-width: 0;
	display: flex;
	flex-direction: column;
	gap: 2px;
}
.tb-menu-title {
	font-size: 12.5px;
	font-weight: 600;
	color: #16302a;
	overflow-wrap: break-word;
}
.tb-menu-price {
	font-size: 11.5px;
	color: #1f6f5c;
	font-variant-numeric: tabular-nums;
}
.tb-detail-ext-link {
	align-self: flex-start;
	font-size: 12.5px;
	font-weight: 600;
	color: #1f6f5c;
	text-decoration: none;
}
.tb-detail-ext-link:hover { text-decoration: underline; }
.tb-rev {
	padding: 8px 10px;
	background: #ffffff;
	border: 1px solid #d6e3dc;
	border-radius: 10px;
}
.tb-rev-head {
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 6px;
	margin-bottom: 4px;
	font-size: 12px;
}
.tb-rev-author { font-weight: 700; color: #16302a; }
.tb-rev-star { color: #35524b; font-weight: 600; }
.tb-rev-date { color: #6b7f79; }
.tb-rev-text {
	margin: 0;
	font-size: 12.5px;
	line-height: 1.45;
	color: #35524b;
	display: -webkit-box;
	-webkit-line-clamp: 4;
	-webkit-box-orient: vertical;
	overflow: hidden;
}
.tb-rev-text.is-expanded {
	display: block;
	-webkit-line-clamp: unset;
}
.tb-rev-more {
	margin-top: 4px;
	padding: 0;
	border: none;
	background: transparent;
	color: #1f6f5c;
	font-family: inherit;
	font-size: 12px;
	font-weight: 600;
	cursor: pointer;
}
.tb-rev-more:hover { text-decoration: underline; }
.tb-detail-footer { padding-top: 6px; }
.tb-detail-error {
	padding: 18px 14px;
	border-radius: 10px;
	background: #fef2f2;
	border: 1px solid #fecaca;
	color: #991b1b;
	font-size: 13px;
	display: flex;
	flex-direction: column;
	gap: 10px;
	align-items: flex-start;
}
.tb-detail-error p { margin: 0; }
.tb-skel-wrap { display: flex; flex-direction: column; gap: 10px; padding: 4px 0; }
.tb-skel {
	border-radius: 8px;
	background: linear-gradient(90deg, #e7efeb 25%, #f2f7f4 50%, #e7efeb 75%);
	background-size: 200% 100%;
	animation: tb-shimmer 1.2s ease-in-out infinite;
}
.tb-skel-title { height: 22px; width: 70%; }
.tb-skel-sub { height: 14px; width: 42%; }
.tb-skel-photos { display: flex; gap: 8px; }
.tb-skel-photo { height: 108px; flex: 1 1 0; border-radius: 10px; }
.tb-skel-line { height: 13px; width: 100%; }
.tb-skel-line.short { width: 65%; }
@keyframes tb-shimmer {
	0% { background-position: 200% 0; }
	100% { background-position: -200% 0; }
}

/* Lightbox */
.tb-lightbox {
	position: fixed;
	inset: 0;
	z-index: 999999;
	background: rgba(15, 29, 25, 0.9);
	display: flex;
	align-items: center;
	justify-content: center;
	padding: 24px;
}
.tb-lightbox[hidden] { display: none; }
.tb-lb-img {
	max-width: min(92vw, 1080px);
	max-height: 84vh;
	border-radius: 10px;
	object-fit: contain;
	box-shadow: 0 12px 40px rgba(0, 0, 0, 0.45);
}
.tb-lb-close,
.tb-lb-nav {
	position: absolute;
	border: 1px solid rgba(255, 255, 255, 0.25);
	background: rgba(22, 48, 42, 0.72);
	color: #ffffff;
	width: 42px;
	height: 42px;
	border-radius: 999px;
	font-size: 20px;
	line-height: 1;
	cursor: pointer;
	display: inline-flex;
	align-items: center;
	justify-content: center;
}
.tb-lb-close:hover,
.tb-lb-nav:hover { background: rgba(31, 111, 92, 0.95); }
.tb-lb-close { top: 18px; right: 18px; font-size: 16px; }
.tb-lb-prev { left: 18px; top: 50%; transform: translateY(-50%); }
.tb-lb-next { right: 18px; top: 50%; transform: translateY(-50%); }
.tb-lb-count {
	position: absolute;
	bottom: 18px;
	left: 50%;
	transform: translateX(-50%);
	color: #ffffff;
	font-size: 13px;
	font-weight: 500;
	background: rgba(22, 48, 42, 0.72);
	padding: 4px 12px;
	border-radius: 999px;
}

.tb-map-col {
	flex: 1 1 55%;
	min-width: 0;
	height: 636px;
	display: flex;
	flex-direction: column;
	gap: 6px;
}
.tb-map-box {
	position: relative;
	width: 100%;
	height: 604px;
	border: 1px solid #d6e3dc;
	border-radius: 12px;
	overflow: hidden;
	background: #eef4f1;
}
#tb-map {
	width: 100%;
	height: 100%;
	z-index: 1;
}
.tb-map-empty {
	position: absolute;
	inset: 0;
	z-index: 2;
	display: none;
	align-items: center;
	justify-content: center;
	text-align: center;
	padding: 16px;
	color: #4f6660;
	font-size: 13px;
	background: #eef4f1;
}
/* Search overlay on top of map; leave top-right clear for zoom controls */
.tb-search-wrap {
	position: absolute;
	top: 10px;
	left: 10px;
	right: 54px;
	max-width: min(390px, calc(100% - 64px));
	z-index: 12;
}
.tb-search-bar {
	display: flex;
	align-items: center;
	gap: 6px;
	padding: 6px 10px;
	background: #ffffff;
	border: 1px solid #c2d4cb;
	border-radius: 10px;
	box-shadow: 0 3px 12px rgba(22, 48, 42, 0.14);
}
.tb-search-bar:focus-within {
	border-color: #1f6f5c;
	box-shadow: 0 0 0 2px rgba(31, 111, 92, 0.18), 0 3px 12px rgba(22, 48, 42, 0.16);
}
.tb-search-icon {
	display: inline-flex;
	align-items: center;
	justify-content: center;
	color: #4f6660;
	line-height: 1;
	flex-shrink: 0;
}
.tb-search-input {
	flex: 1 1 auto;
	min-width: 0;
	border: none;
	outline: none;
	background: transparent;
	color: #16302a;
	font-family: inherit;
	font-size: 13.5px;
	line-height: 1.4;
	padding: 2px 0;
}
.tb-search-input::placeholder { color: #6b7f79; }
.tb-search-clear {
	border: none;
	background: #eef4f1;
	color: #35524b;
	width: 22px;
	height: 22px;
	border-radius: 999px;
	font-size: 11px;
	cursor: pointer;
	display: inline-flex;
	align-items: center;
	justify-content: center;
	flex-shrink: 0;
}
.tb-search-clear:hover { background: #d6e3dc; color: #16302a; }
.tb-search-clear[hidden] { display: none; }
.tb-suggest {
	margin-top: 4px;
	background: #ffffff;
	border: 1px solid #c2d4cb;
	border-radius: 10px;
	box-shadow: 0 8px 24px rgba(22, 48, 42, 0.16);
	max-height: 280px;
	overflow-y: auto;
	padding: 4px 0;
}
.tb-suggest[hidden] { display: none; }
.tb-suggest-item {
	display: flex;
	align-items: center;
	justify-content: space-between;
	gap: 8px;
	width: 100%;
	padding: 7px 12px;
	border: none;
	background: transparent;
	color: #16302a;
	font-family: inherit;
	font-size: 13px;
	text-align: left;
	cursor: pointer;
	line-height: 1.35;
}
.tb-suggest-item:hover,
.tb-suggest-item.is-hi {
	background: #eef4f1;
}
.tb-suggest-name {
	font-weight: 500;
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
}
.tb-suggest-meta {
	font-size: 11.5px;
	color: #4f6660;
	flex-shrink: 0;
}
.tb-suggest-maps {
	border-top: 1px solid #e5eeea;
	color: #1d4ed8;
	font-weight: 600;
}
.tb-suggest-maps:first-child { border-top: none; }
.tb-search-head {
	position: sticky;
	top: 0;
	z-index: 6;
	background: #fbfcfb;
	padding: 4px 0 8px;
	margin-bottom: 8px;
	border-bottom: 1px solid #d6e3dc;
	display: flex;
	flex-direction: column;
	gap: 6px;
}
.tb-back-btn {
	align-self: flex-start;
	border: 1px solid #c2d4cb;
	background: #ffffff;
	color: #16302a;
	border-radius: 8px;
	padding: 4px 10px;
	font-family: inherit;
	font-size: 12.5px;
	font-weight: 600;
	cursor: pointer;
}
.tb-back-btn:hover { background: #eef4f1; border-color: #1f6f5c; color: #1f6f5c; }
.tb-back-btn:focus-visible { outline: 2px solid #1f6f5c; outline-offset: 2px; }
.tb-search-head-title {
	display: flex;
	align-items: baseline;
	flex-wrap: wrap;
	gap: 6px;
	font-size: 14px;
	font-weight: 700;
	color: #16302a;
}
.tb-search-query { font-weight: 600; color: #1d4ed8; }
.tb-search-count { font-size: 12px; font-weight: 500; color: #4f6660; }
.tb-search-msg {
	padding: 16px 14px;
	border-radius: 10px;
	background: #f4f7f6;
	border: 1px solid #d6e3dc;
	color: #35524b;
	font-size: 13px;
	line-height: 1.45;
}
.tb-search-msg-err {
	background: #fef2f2;
	border-color: #fecaca;
	color: #991b1b;
}
.tb-legend {
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 6px 16px;
	font-size: 12px;
	color: #4f6660;
	line-height: 1.3;
	padding: 0 4px;
}
.tb-legend-item {
	display: inline-flex;
	align-items: center;
	gap: 6px;
}
.tb-legend-item[hidden] { display: none; }
.tb-legend-pin {
	display: inline-flex;
	align-items: center;
	justify-content: center;
	width: 18px;
	height: 18px;
	border-radius: 999px;
	background: #1f6f5c;
	color: #ffffff;
	font-size: 10px;
	font-weight: 700;
	border: 1.5px solid #ffffff;
	box-shadow: 0 1px 3px rgba(22, 48, 42, 0.22);
}
.tb-legend-pin-opt {
	background: #fffbeb;
	color: #b45309;
	border: 2px solid #d97706;
}
.tb-legend-pin-search {
	background: #2563eb;
	color: #ffffff;
	border: 2px solid #ffffff;
	box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.3);
}
.tb-section { margin-bottom: 14px; }
.tb-section:last-child { margin-bottom: 4px; }
.tb-sec-head {
	position: sticky;
	top: 0;
	z-index: 5;
	background: #fbfcfb;
	padding: 4px 0 8px;
	margin-bottom: 8px;
	border-bottom: 1px solid #d6e3dc;
}
.tb-sec-title {
	display: flex;
	align-items: center;
	gap: 8px;
	font-size: 14px;
	font-weight: 700;
	color: #16302a;
	line-height: 1.35;
}
.tb-day-total {
	margin-top: 2px;
	font-size: 12px;
	font-weight: 500;
	line-height: 1.35;
	color: #4f6660;
	font-variant-numeric: tabular-nums;
}
.tb-dot {
	width: 10px;
	height: 10px;
	border-radius: 999px;
	flex-shrink: 0;
}
.tb-dot-opt {
	background: #fffbeb;
	border: 2px solid #d97706;
}
.tb-warn {
	margin-top: 4px;
	padding: 6px 10px;
	border-radius: 8px;
	background: #fffbeb;
	border: 1px solid #f59e0b66;
	color: #92400e;
	font-size: 12px;
	line-height: 1.4;
}
.tb-day-actions {
	margin-top: 12px;
	display: flex;
	flex-direction: column;
	gap: 8px;
}
.tb-day-links {
	display: flex;
	flex-wrap: wrap;
	gap: 6px;
}
.tb-action-link {
	display: inline-flex;
	align-items: center;
	text-decoration: none;
}
.tb-suggestion {
	padding: 10px 12px;
	border-radius: 10px;
	background: #eef4f1;
	border: 1px solid #c2d4cb;
	color: #16302a;
	font-size: 12.5px;
	line-height: 1.45;
}
.tb-suggestion-title {
	font-weight: 700;
	margin-bottom: 4px;
}
.tb-suggestion-list {
	margin: 0 0 8px 16px;
	padding: 0;
	font-size: 12px;
	color: #35524b;
}
.tb-suggestion-list li { margin-bottom: 2px; }
.tb-card {
	display: flex;
	gap: 12px;
	padding: 10px;
	background: #ffffff;
	border: 1px solid #d6e3dc;
	border-radius: 12px;
	cursor: pointer;
	outline: none;
	transition: border-color 0.14s ease, background-color 0.14s ease, box-shadow 0.14s ease;
}
.tb-card:hover,
.tb-card:focus-visible,
.tb-card.is-active {
	border-color: #1f6f5c;
	background: #f4f9f7;
	box-shadow: 0 2px 10px rgba(31, 111, 92, 0.12);
}
.tb-card-opt:hover,
.tb-card-opt:focus-visible,
.tb-card-opt.is-active {
	border-color: #d97706;
	background: #fffbeb;
	box-shadow: 0 2px 10px rgba(217, 119, 6, 0.14);
}
.tb-card-search:hover,
.tb-card-search:focus-visible,
.tb-card-search.is-active {
	border-color: #2563eb;
	background: #eff6ff;
	box-shadow: 0 2px 10px rgba(37, 99, 235, 0.14);
}
.tb-card + .tb-card,
.tb-leg + .tb-card { margin-top: 8px; }
.tb-media {
	position: relative;
	width: 112px;
	height: 104px;
	flex: 0 0 112px;
	border-radius: 8px;
	overflow: hidden;
	background: #eef4f1;
}
.tb-img {
	width: 100%;
	height: 100%;
	object-fit: cover;
	display: block;
}
.tb-placeholder {
	width: 100%;
	height: 100%;
	display: flex;
	align-items: center;
	justify-content: center;
	background: #eef4f1;
}
.tb-placeholder[hidden] { display: none; }
.tb-badge {
	position: absolute;
	top: 6px;
	left: 6px;
	min-width: 24px;
	height: 24px;
	padding: 0 6px;
	border-radius: 999px;
	color: #ffffff;
	font-size: 12px;
	font-weight: 700;
	line-height: 1;
	display: inline-flex;
	align-items: center;
	justify-content: center;
	border: 2px solid #ffffff;
	box-shadow: 0 1px 4px rgba(22, 48, 42, 0.3);
	font-variant-numeric: tabular-nums;
}
.tb-badge-opt {
	background: #fffbeb;
	color: #b45309;
	border: 2px solid #d97706;
}
.tb-badge-search {
	background: #2563eb;
	color: #ffffff;
	border: 2px solid #ffffff;
	box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.35), 0 1px 4px rgba(37, 99, 235, 0.35);
}
.tb-body {
	flex: 1 1 auto;
	min-width: 0;
	display: flex;
	flex-direction: column;
	gap: 4px;
}
.tb-card-top {
	display: flex;
	align-items: flex-start;
	justify-content: space-between;
	gap: 6px;
}
.tb-meta {
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 4px 6px;
	font-size: 11.5px;
	line-height: 1.3;
}
.tb-time {
	font-weight: 700;
	color: #1f6f5c;
	font-variant-numeric: tabular-nums;
}
.tb-chip {
	display: inline-block;
	padding: 1px 7px;
	border-radius: 999px;
	background: #eef4f1;
	color: #35524b;
	font-weight: 500;
	border: 1px solid #d6e3dc;
}
.tb-chip-meal {
	background: #fef3c7;
	color: #92400e;
	border-color: #fde68a;
}
.tb-chip-in-trip {
	background: #ecfdf5;
	color: #065f46;
	border-color: #a7f3d0;
	font-weight: 600;
}
.tb-dist {
	color: #92400e;
	font-weight: 500;
}
.tb-nearest {
	color: #1d4ed8;
	font-weight: 500;
}
.tb-title {
	font-size: 14px;
	font-weight: 600;
	color: #16302a;
	text-decoration: none;
	line-height: 1.35;
	overflow-wrap: break-word;
}
a.tb-title:hover { color: #1f6f5c; text-decoration: underline; }
a.tb-title:focus-visible {
	outline: 2px solid #1f6f5c;
	outline-offset: 2px;
	border-radius: 3px;
}
.tb-place {
	font-size: 12px;
	font-weight: 500;
	color: #4f6660;
	line-height: 1.3;
	overflow-wrap: break-word;
}
.tb-info {
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 4px 10px;
	font-size: 12px;
	color: #4f6660;
	font-variant-numeric: tabular-nums;
}
.tb-rating { font-weight: 500; color: #35524b; }
.tb-price {
	font-size: 12px;
	font-weight: 500;
	line-height: 1.35;
	color: #1f6f5c;
	font-variant-numeric: tabular-nums;
}
.tb-no-loc {
	font-style: italic;
	color: #6b7f79;
}
.tb-desc {
	margin: 0;
	font-size: 12.5px;
	line-height: 1.4;
	color: #4f6660;
	display: -webkit-box;
	-webkit-line-clamp: 2;
	-webkit-box-orient: vertical;
	overflow: hidden;
}
.tb-actions {
	margin-top: 4px;
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 6px;
}
.tb-day-select {
	font-family: inherit;
	font-size: 12px;
	font-weight: 500;
	color: #16302a;
	background: #ffffff;
	border: 1px solid #c2d4cb;
	border-radius: 7px;
	padding: 4px 8px;
	cursor: pointer;
}
.tb-day-select:focus-visible {
	outline: 2px solid #1f6f5c;
	outline-offset: 1px;
}
.tb-btn {
	font-family: inherit;
	font-size: 12px;
	font-weight: 600;
	border-radius: 7px;
	padding: 4px 10px;
	cursor: pointer;
	line-height: 1.35;
	transition: background-color 0.14s ease, border-color 0.14s ease, color 0.14s ease;
}
.tb-btn-primary {
	background: #1f6f5c;
	color: #ffffff;
	border: 1px solid #1f6f5c;
}
.tb-btn-primary:hover { background: #185a4a; border-color: #185a4a; }
.tb-btn-ghost {
	background: #ffffff;
	color: #35524b;
	border: 1px solid #c2d4cb;
}
.tb-btn-ghost:hover { background: #eef4f1; border-color: #1f6f5c; color: #16302a; }
.tb-btn-remove {
	flex-shrink: 0;
	font-family: inherit;
	font-size: 11px;
	font-weight: 500;
	color: #6b7f79;
	background: transparent;
	border: 1px solid transparent;
	border-radius: 6px;
	padding: 2px 6px;
	cursor: pointer;
	line-height: 1.3;
}
.tb-btn-remove:hover,
.tb-btn-remove:focus-visible {
	color: #b91c1c;
	background: #fef2f2;
	border-color: #fecaca;
	outline: none;
}
.tb-leg {
	margin: 4px 0 0 18px;
	padding-left: 10px;
	border-left: 2px solid #d6e3dc;
	font-size: 12px;
	color: #4f6660;
	line-height: 1.7;
	font-variant-numeric: tabular-nums;
}
.tb-empty {
	padding: 20px;
	text-align: center;
	color: #4f6660;
	font-size: 13px;
	border: 1px dashed #d6e3dc;
	border-radius: 12px;
}
/* MapLibre pins: style inner node so MapLibre keeps outer translate() positioning intact */
.tb-pin-wrap {
	position: absolute;
	top: 0;
	left: 0;
	width: 28px;
	height: 28px;
	cursor: pointer;
	user-select: none;
}
.tb-pin {
	width: 28px;
	height: 28px;
	border-radius: 999px;
	display: flex;
	align-items: center;
	justify-content: center;
	color: #ffffff;
	font-family: "Be Vietnam Pro", system-ui, sans-serif;
	font-size: 12px;
	font-weight: 700;
	border: 2px solid #ffffff;
	box-shadow: 0 2px 6px rgba(22, 48, 42, 0.32);
	opacity: 1;
	transition: opacity 0.18s ease, transform 0.14s ease, background-color 0.18s ease, color 0.14s ease, border-color 0.14s ease;
	font-variant-numeric: tabular-nums;
}
.tb-pin-wrap.is-dimmed {
	pointer-events: none;
}
.tb-pin-wrap.is-dimmed .tb-pin {
	opacity: 0;
}
.tb-pin-wrap.is-soft-dimmed .tb-pin {
	opacity: 0.35;
}
.tb-pin-opt {
	background: #fffbeb;
	color: #b45309;
	border: 2.5px solid #d97706;
}
.tb-pin-search {
	background: #2563eb;
	color: #ffffff;
	border: 2.5px solid #ffffff;
	box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.28), 0 3px 8px rgba(37, 99, 235, 0.42);
}
.tb-pin-wrap.is-active .tb-pin {
	transform: scale(1.32);
	opacity: 1 !important;
	background: #ffffff !important;
	color: #16302a !important;
	border: 2.5px solid #16302a !important;
	box-shadow: 0 4px 12px rgba(22, 48, 42, 0.38);
}
.tb-tooltip {
	position: absolute;
	left: 50%;
	bottom: calc(100% + 10px);
	transform: translateX(-50%);
	background: #16302a;
	color: #ffffff;
	border-radius: 6px;
	padding: 4px 8px;
	font-family: "Be Vietnam Pro", system-ui, sans-serif;
	font-size: 12px;
	font-weight: 500;
	line-height: 1.3;
	box-shadow: 0 3px 10px rgba(22, 48, 42, 0.25);
	pointer-events: none;
	white-space: nowrap;
	max-width: 240px;
	overflow: hidden;
	text-overflow: ellipsis;
}
.tb-tooltip::after {
	content: "";
	position: absolute;
	top: 100%;
	left: 50%;
	transform: translateX(-50%);
	border: 5px solid transparent;
	border-top-color: #16302a;
}
.tb-tooltip[hidden] { display: none; }
.maplibregl-ctrl-attrib {
	font-family: "Be Vietnam Pro", system-ui, sans-serif;
	font-size: 10.5px;
}
@container tb (max-width: 1020px) {
	.tb-list { flex: 0 0 47%; }
	.tb-map-col { flex: 1 1 53%; }
	.tb-card { gap: 9px; padding: 8px; }
	.tb-media { width: 84px; height: 84px; flex: 0 0 84px; }
	.tb-title { font-size: 13.2px; }
}
@container tb (max-width: 760px) {
	.tb-wrap { gap: 8px; }
	.tb-list { flex: 0 0 48%; padding-right: 4px; }
	.tb-map-col { flex: 1 1 52%; }
	.tb-card { gap: 7px; padding: 7px; }
	.tb-media { width: 64px; height: 64px; flex: 0 0 64px; }
	.tb-badge { min-width: 20px; height: 20px; font-size: 10.5px; top: 4px; left: 4px; padding: 0 4px; }
	.tb-title { font-size: 12.6px; }
	.tb-meta { font-size: 10.5px; gap: 3px 4px; }
	.tb-info, .tb-place, .tb-price { font-size: 11px; }
}
@media (max-width: 860px) {
	.tb-wrap {
		flex-direction: column-reverse;
		height: auto;
		padding: 2px 4px 6px 2px;
	}
	.tb-list {
		flex: none;
		width: 100%;
		height: auto;
		max-height: none;
		overflow-y: visible;
		padding-right: 0;
		padding-bottom: 72px;
	}
	.tb-map-col {
		flex: none;
		width: 100%;
		height: auto;
	}
	.tb-map-box {
		height: 45vh;
		min-height: 280px;
		max-height: 440px;
	}
	.tb-search-wrap {
		right: 54px;
		max-width: none;
	}
	.tb-search-input {
		font-size: 15px;
	}
	.tb-suggest {
		max-height: 200px;
	}
	.tb-media {
		width: 92px;
		height: 92px;
		flex: 0 0 92px;
	}
}
@media (prefers-reduced-motion: reduce) {
	.tb-card,
	.tb-pin,
	.tb-btn,
	.tb-tab,
	.tb-tab-indicator,
	.tb-accordion,
	.tb-list.is-leaving,
	.tb-list.is-entering,
	.tb-list.is-entered {
		transition: none !important;
	}
	.tb-skel { animation: none !important; }
}
"""

TRIP_BOARD_JS = r"""
function loadMapLibre(url, sri) {
	if (window.maplibregl) return Promise.resolve(window.maplibregl);
	if (window.__tbMapLibrePromise) return window.__tbMapLibrePromise;
	window.__tbMapLibrePromise = new Promise(function(resolve, reject) {
		var existing = document.querySelector('script[data-tb-maplibre="1"]');
		if (existing) {
			existing.addEventListener("load", function() { resolve(window.maplibregl); });
			existing.addEventListener("error", function() { reject(new Error("MapLibre load failed")); });
			return;
		}
		var script = document.createElement("script");
		script.src = url;
		if (sri) script.integrity = sri;
		script.crossOrigin = "anonymous";
		script.dataset.tbMaplibre = "1";
		script.onload = function() { resolve(window.maplibregl); };
		script.onerror = function() {
			window.__tbMapLibrePromise = null;
			reject(new Error("MapLibre load failed"));
		};
		document.head.appendChild(script);
	});
	return window.__tbMapLibrePromise;
}

function shortHash(str) {
	var h = 5381;
	var s = String(str || "");
	for (var i = 0; i < s.length; i++) {
		h = ((h << 5) + h) ^ s.charCodeAt(i);
	}
	return (h >>> 0).toString(36);
}

function normVi(text) {
	return String(text || "")
		.toLowerCase()
		.replace(/đ/g, "d")
		.normalize("NFD")
		.replace(/[\u0300-\u036f]/g, "")
		.replace(/[^a-z0-9]+/g, " ")
		.trim();
}

function escText(str) {
	var d = document.createElement("div");
	d.textContent = String(str || "");
	return d.innerHTML;
}

function easeInOutCubic(t) {
	return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

function hasWebGL() {
	try {
		if (!window.WebGLRenderingContext) return false;
		var canvas = document.createElement("canvas");
		return !!(canvas.getContext("webgl2") || canvas.getContext("webgl") || canvas.getContext("experimental-webgl"));
	} catch (e) {
		return false;
	}
}

function storageKey(tripKey) {
	return "tb_selected_day:" + String(tripKey || "default");
}

function readStoredDay(tripKey, expectedSeq) {
	try {
		var raw = window.sessionStorage.getItem(storageKey(tripKey));
		if (!raw) return null;
		var parsed = JSON.parse(raw);
		if (parsed && parsed.seq === expectedSeq) return parsed.day;
	} catch (e) {}
	return null;
}

function writeStoredDay(tripKey, day, seq) {
	try {
		window.sessionStorage.setItem(storageKey(tripKey), JSON.stringify({ day: day, seq: seq }));
	} catch (e) {}
}

function formatDaySkeletonHtml() {
	return (
		'<div class="tb-detail-content">' +
		'<div class="tb-skel-wrap" aria-busy="true" aria-label="Đang tải thông tin địa điểm">' +
		'<div class="tb-skel-photos"><div class="tb-skel tb-skel-photo"></div><div class="tb-skel tb-skel-photo"></div></div>' +
		'<div class="tb-skel tb-skel-line"></div>' +
		'<div class="tb-skel tb-skel-line"></div>' +
		'<div class="tb-skel tb-skel-line short"></div>' +
		"</div></div>"
	);
}

function prefersReducedMotion() {
	return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

export default function(component) {
	var data = component.data || {};
	var root = component.parentElement;
	if (!root) return;

	var state = root.__tbState;

	function resolveDayValue(candidate, dayOptions) {
		if (candidate === "all") return "all";
		var num = parseInt(String(candidate), 10);
		if (!isNaN(num) && dayOptions.indexOf(num) !== -1) return num;
		if (dayOptions.indexOf("all") !== -1 && dayOptions.length > 1) return dayOptions[1];
		return dayOptions.length ? dayOptions[0] : "all";
	}

	if (!state) {
		state = {
			seq: 0,
			animGen: 0,
			animTimers: [],
			listAnimGen: 0,
			listAnimTimer: 0,
			map: null,
			mapInitialized: false,
			mapInitPending: false,
			markers: [],
			markerById: {},
			markerMetaById: {},
			wrapById: {},
			tipById: {},
			baseZById: {},
			cardById: {},
			activeId: null,
			lastViewKey: null,
			lastTripKey: null,
			lastDaySeq: -1,
			lastTabsSig: "",
			lastListSig: "",
			lastSearchOpen: false,
			lastSearchQuery: "",
			selectedDay: "all",
			catalog: [],
			suggestions: [],
			hiIndex: -1,
			openCardId: null,
			openCardIdentity: null,
			detailReqKey: "",
			detailReqPayload: null,
			lastRenderedDetailKey: "",
			detailBodyHtml: "",
			detailPhotos: [],
			accGen: 0,
			accRemoveTimer: 0,
			lightboxIdx: 0,
			setTriggerValue: component.setTriggerValue,
			data: data,
		};
		root.__tbState = state;

		state.els = {
			tabsEl: root.querySelector("#tb-tabs"),
			tabIndicatorEl: root.querySelector("#tb-tab-indicator"),
			listEl: root.querySelector("#tb-list"),
			mapEl: root.querySelector("#tb-map"),
			emptyEl: root.querySelector("#tb-map-empty"),
			searchWrap: root.querySelector("#tb-search-wrap"),
			searchInput: root.querySelector("#tb-search-input"),
			searchClear: root.querySelector("#tb-search-clear"),
			suggestEl: root.querySelector("#tb-suggest"),
			legendSearchEl: root.querySelector("#tb-legend-search"),
			lightboxEl: root.querySelector("#tb-lightbox"),
			lbImgEl: root.querySelector("#tb-lb-img"),
			lbCountEl: root.querySelector("#tb-lb-count"),
			lbCloseEl: root.querySelector("#tb-lb-close"),
			lbPrevEl: root.querySelector("#tb-lb-prev"),
			lbNextEl: root.querySelector("#tb-lb-next"),
		};

		var els0 = state.els;

		state.emit = function(type, extra) {
			state.seq += 1;
			var evId = Date.now().toString(36) + "-" + state.seq + "-" + Math.random().toString(36).slice(2, 7);
			var payload = Object.assign({ id: evId, type: type, selected_day: state.selectedDay }, extra || {});
			if (state.setTriggerValue) {
				state.setTriggerValue("action", payload);
			}
		};

		state.cancelMapAnim = function() {
			state.animGen += 1;
			for (var i = 0; i < state.animTimers.length; i++) {
				clearTimeout(state.animTimers[i]);
			}
			state.animTimers = [];
			if (state.map && state.map.stop) {
				try { state.map.stop(); } catch (e) {}
			}
		};

		state.scheduleAnim = function(gen, ms, fn) {
			var tid = setTimeout(function() {
				if (gen !== state.animGen || !root.isConnected) return;
				fn();
			}, ms);
			state.animTimers.push(tid);
		};

		state.isComfortablyInView = function(ll) {
			if (!state.map) return true;
			var b = state.map.getBounds();
			var west = b.getWest(), east = b.getEast(), south = b.getSouth(), north = b.getNorth();
			var padLng = (east - west) * 0.08;
			var padLat = (north - south) * 0.08;
			return ll.lng >= west + padLng && ll.lng <= east - padLng && ll.lat >= south + padLat && ll.lat <= north - padLat;
		};

		state.setActive = function(id, opts) {
			opts = opts || {};
			if (state.activeId === id && !opts.scrollCard && !opts.panMap) return;
			if (state.activeId && state.activeId !== id) {
				var prevCard = state.cardById[state.activeId];
				if (prevCard) prevCard.classList.remove("is-active");
				var prevWrap = state.wrapById[state.activeId];
				if (prevWrap) {
					prevWrap.classList.remove("is-active");
					prevWrap.style.zIndex = String(state.baseZById[state.activeId] || 1);
				}
				var prevTip = state.tipById[state.activeId];
				if (prevTip) prevTip.hidden = true;
			}
			state.activeId = id || null;
			if (!state.activeId) return;

			var card = state.cardById[state.activeId];
			if (card) {
				card.classList.add("is-active");
				if (opts.scrollCard && els0.listEl) {
					card.scrollIntoView({
						block: "nearest",
						behavior: prefersReducedMotion() ? "auto" : "smooth",
					});
				}
			}
			var wrap = state.wrapById[state.activeId];
			var marker = state.markerById[state.activeId];
			if (wrap && marker) {
				wrap.classList.add("is-active");
				wrap.style.zIndex = "2000";
				var tip = state.tipById[state.activeId];
				if (tip) tip.hidden = false;
				if (opts.panMap && state.map) {
					var ll = marker.getLngLat();
					if (!state.isComfortablyInView(ll)) {
						state.map.panTo(ll, { duration: prefersReducedMotion() ? 0 : 250 });
					}
				}
			}
		};

		state.updateTabIndicator = function() {
			var tabsEl = els0.tabsEl;
			var ind = els0.tabIndicatorEl;
			if (!tabsEl || !ind) return;
			var activeBtn = tabsEl.querySelector(".tb-tab.is-active");
			if (!activeBtn) {
				ind.style.width = "0px";
				return;
			}
			ind.style.width = activeBtn.offsetWidth + "px";
			ind.style.transform = "translateX(" + activeBtn.offsetLeft + "px)";
		};

		state.updateReviewClampButtons = function() {
			els0.listEl.querySelectorAll(".tb-rev").forEach(function(rev) {
				var textEl = rev.querySelector(".tb-rev-text");
				var btnEl = rev.querySelector(".tb-rev-more");
				if (!textEl || !btnEl) return;
				if (textEl.classList.contains("is-expanded")) {
					btnEl.hidden = false;
					btnEl.textContent = "Thu gọn";
					return;
				}
				var clamped = textEl.scrollHeight > textEl.clientHeight + 2;
				btnEl.hidden = !clamped;
				btnEl.textContent = "Xem thêm";
			});
		};

		state.matchesOpenIdentity = function(cardEl) {
			if (!cardEl || !state.openCardIdentity) return false;
			var cidPid = cardEl.getAttribute("data-place-id") || "";
			var cidName = cardEl.getAttribute("data-place-name") || "";
			return cidPid === (state.openCardIdentity.place_id || "") && cidName === (state.openCardIdentity.name || "");
		};

		state.bindListImagesAndCards = function() {
			function showPlaceholder(img) {
				img.style.display = "none";
				var next = img.nextElementSibling;
				if (next && next.classList.contains("tb-placeholder")) next.hidden = false;
			}
			els0.listEl.querySelectorAll(".tb-img").forEach(function(img) {
				img.addEventListener("error", function() { showPlaceholder(img); });
				if (img.complete && img.naturalWidth === 0) showPlaceholder(img);
			});
			state.cardById = {};
			els0.listEl.querySelectorAll(".tb-card[data-id]").forEach(function(card) {
				var cid = card.getAttribute("data-id");
				state.cardById[cid] = card;
				card.setAttribute("aria-expanded", "false");
			});
			// Re-attach open accordion only if positional card_id still refers to the same place.
			if (state.openCardId && state.detailBodyHtml) {
				var targetCard = state.cardById[state.openCardId];
				if (targetCard && state.matchesOpenIdentity(targetCard)) {
					state.mountAccordionAfterCard(targetCard, state.detailBodyHtml, false);
					if (state.markerById[state.openCardId]) {
						state.setActive(state.openCardId, { panMap: false });
					}
				} else {
					state.openCardId = null;
					state.openCardIdentity = null;
					state.detailReqKey = "";
					state.detailReqPayload = null;
					state.lastRenderedDetailKey = "";
					state.detailBodyHtml = "";
					state.detailPhotos = [];
				}
			}
		};

		state.buildListHtmlForDay = function(dayVal, d) {
			if (d.search) return d.search.results_html || "";
			var days = Array.isArray(d.days) ? d.days : [];
			var out = [];
			if (dayVal === "all") {
				for (var i = 0; i < days.length; i++) out.push(days[i].all_html || "");
			} else {
				for (var j = 0; j < days.length; j++) {
					if (days[j].day_number === dayVal) {
						out.push(days[j].single_html || "");
						break;
					}
				}
			}
			if (d.options_html) out.push(d.options_html);
			var htmlStr = out.join("");
			return htmlStr || '<div class="tb-empty">Chưa có hoạt động nào để hiển thị.</div>';
		};

		state.getMarkersForDay = function(dayVal, d) {
			var all = Array.isArray(d.all_markers) ? d.all_markers : [];
			var filtered = [];
			for (var i = 0; i < all.length; i++) {
				var m = all[i];
				if (m.kind === "option") {
					filtered.push(m);
				} else if (dayVal === "all" || m.day === dayVal) {
					filtered.push(m);
				}
			}
			return filtered;
		};

		state.applyMarkerVisibilityForDay = function(dayVal) {
			Object.keys(state.markerMetaById).forEach(function(id) {
				var m = state.markerMetaById[id];
				var wrap = state.wrapById[id];
				if (!wrap) return;
				var pin = wrap.querySelector(".tb-pin");
				if (m.kind === "search" || m.kind === "option") {
					wrap.classList.remove("is-dimmed", "is-soft-dimmed");
					return;
				}
				var visible = dayVal === "all" || m.day === dayVal;
				wrap.classList.toggle("is-dimmed", !visible);
				wrap.classList.remove("is-soft-dimmed");
				if (pin) {
					pin.style.background = dayVal === "all" ? (m.all_color || m.color) : (m.single_color || "#1f6f5c");
				}
			});
		};

		state.fitListInstant = function(fitList) {
			if (!state.map || !fitList || !fitList.length) return;
			if (fitList.length === 1) {
				state.map.jumpTo({ center: [fitList[0].lon, fitList[0].lat], zoom: 14, pitch: 0 });
				return;
			}
			var bounds = new window.maplibregl.LngLatBounds();
			fitList.forEach(function(m) { bounds.extend([m.lon, m.lat]); });
			state.map.fitBounds(bounds, {
				padding: { top: 72, bottom: 44, left: 44, right: 44 },
				maxZoom: 15,
				pitch: 0,
				duration: 0,
			});
		};

		state.runGtaDayTransition = function(prevDay, nextDay) {
			var d = state.data || {};
			var nextAll = state.getMarkersForDay(nextDay, d);
			var nextDayOnly = nextAll.filter(function(m) { return m.kind !== "option"; });
			var targetList = nextDayOnly.length ? nextDayOnly : nextAll;
			state.currentFitList = targetList;

			// Always cancel in-flight animations and update pin visibility even if target day has no pins.
			state.cancelMapAnim();
			state.applyMarkerVisibilityForDay(nextDay);
			if (!state.map || !targetList.length) return;
			if (!els0.mapEl || els0.mapEl.clientWidth === 0 || els0.mapEl.clientHeight === 0) return;

			// Ensure canvas dimensions match container before animating (avoids blank tile rectangles).
			state.map.resize();
			var myGen = state.animGen;

			if (prefersReducedMotion()) {
				state.fitListInstant(targetList);
				return;
			}

			// Restore previous day pins briefly during pull-out so fade transition reads clearly.
			state.applyMarkerVisibilityForDay(prevDay);

			var prevAll = state.getMarkersForDay(prevDay, d);
			var prevDayOnly = prevAll.filter(function(m) { return m.kind !== "option"; });
			var unionList = prevDayOnly.concat(targetList);
			if (!unionList.length) unionList = Array.isArray(d.all_markers) ? d.all_markers : targetList;

			// 1. Pull out wide (pitch 0, slightly lower zoom kept close so tiles stay loaded, ~650ms ease-in-out).
			var unionBounds = new window.maplibregl.LngLatBounds();
			unionList.forEach(function(m) { unionBounds.extend([m.lon, m.lat]); });
			var wideCam = state.map.cameraForBounds
				? state.map.cameraForBounds(unionBounds, { padding: { top: 72, bottom: 44, left: 44, right: 44 }, maxZoom: 14 })
				: null;
			if (wideCam) {
				state.map.easeTo({
					center: wideCam.center,
					zoom: Math.max(1, (typeof wideCam.zoom === "number" ? wideCam.zoom : 12) - 0.35),
					pitch: 0,
					duration: 650,
					easing: easeInOutCubic,
					essential: true,
				});
			} else {
				state.map.fitBounds(unionBounds, {
					padding: { top: 72, bottom: 44, left: 44, right: 44 },
					maxZoom: 13.5,
					pitch: 0,
					duration: 650,
					easing: easeInOutCubic,
				});
			}

			// 2. Hold ~150ms while old-day markers fade out and new-day markers fade in.
			state.scheduleAnim(myGen, 650, function() {
				state.applyMarkerVisibilityForDay(nextDay);
			});

			// 3. Dive in (~900ms) with subtle pitch (35-45 deg), then settle pitch to 0 (~400ms).
			state.scheduleAnim(myGen, 800, function() {
				var targetPitch = nextDay === "all" ? 35 : 38;
				if (targetList.length === 1) {
					state.map.flyTo({
						center: [targetList[0].lon, targetList[0].lat],
						zoom: 15,
						pitch: targetPitch,
						duration: 900,
						essential: true,
					});
				} else {
					var targetBounds = new window.maplibregl.LngLatBounds();
					targetList.forEach(function(m) { targetBounds.extend([m.lon, m.lat]); });
					var destCam = state.map.cameraForBounds
						? state.map.cameraForBounds(targetBounds, { padding: { top: 72, bottom: 44, left: 44, right: 44 }, maxZoom: 15 })
						: null;
					if (destCam) {
						state.map.flyTo({
							center: destCam.center,
							zoom: destCam.zoom,
							pitch: targetPitch,
							duration: 900,
							essential: true,
						});
					} else {
						state.map.fitBounds(targetBounds, {
							padding: { top: 72, bottom: 44, left: 44, right: 44 },
							maxZoom: 15,
							pitch: targetPitch,
							duration: 900,
						});
					}
				}
			});

			state.scheduleAnim(myGen, 1700, function() {
				state.map.easeTo({ pitch: 0, duration: 400, essential: true });
			});
		};

		state.swapListWithTransition = function(htmlStr, animate) {
			state.listAnimGen += 1;
			var myGen = state.listAnimGen;
			clearTimeout(state.listAnimTimer);
			els0.listEl.classList.remove("is-leaving", "is-entering", "is-entered");
			state.activeId = null;

			if (!animate || prefersReducedMotion()) {
				els0.listEl.innerHTML = htmlStr;
				els0.listEl.scrollTop = 0;
				state.bindListImagesAndCards();
				return;
			}

			els0.listEl.classList.add("is-leaving");
			state.listAnimTimer = setTimeout(function() {
				if (myGen !== state.listAnimGen || !root.isConnected) return;
				els0.listEl.innerHTML = htmlStr;
				els0.listEl.scrollTop = 0;
				state.bindListImagesAndCards();
				els0.listEl.classList.remove("is-leaving");
				els0.listEl.classList.add("is-entering");
				void els0.listEl.offsetWidth;
				els0.listEl.classList.remove("is-entering");
				els0.listEl.classList.add("is-entered");
				state.listAnimTimer = setTimeout(function() {
					if (myGen === state.listAnimGen) {
						els0.listEl.classList.remove("is-entered");
					}
				}, 260);
			}, 150);
		};

		state.switchDay = function(nextDay) {
			var d = state.data || {};
			var dayOpts = Array.isArray(d.day_options) ? d.day_options : ["all"];
			var target = resolveDayValue(nextDay, dayOpts);
			if (target === state.selectedDay && !d.search) return;

			var prevDay = state.selectedDay;
			state.selectedDay = target;
			writeStoredDay(d.trip_key, target, d.selected_day_seq || 0);

			if (state.openCardId) state.collapseAccordion(false);

			// Update tab buttons and slide indicator.
			if (els0.tabsEl) {
				els0.tabsEl.querySelectorAll(".tb-tab").forEach(function(btn) {
					var isAct = btn.getAttribute("data-day") === String(target);
					btn.classList.toggle("is-active", isAct);
					btn.setAttribute("aria-selected", isAct ? "true" : "false");
				});
				state.updateTabIndicator();
			}

			if (d.search) {
				// Clicking a day tab while search results are open closes search and returns to that day.
				state.emit("close_search", { selected_day: target });
				return;
			}

			var nextHtml = state.buildListHtmlForDay(target, d);
			state.lastListSig = "day:" + String(target) + ":" + shortHash(nextHtml);
			state.swapListWithTransition(nextHtml, true);
			state.runGtaDayTransition(prevDay, target);
			if (state.lastMarkerSig) {
				state.lastViewKey = "day:" + String(target) + ":" + state.lastMarkerSig;
			}
		};

		// Inline accordion helpers (one open card at a time, height transition ~250ms).
		state.ensureCardInView = function(cardEl) {
			if (!cardEl || !cardEl.scrollIntoView) return;
			cardEl.scrollIntoView({
				block: "nearest",
				behavior: prefersReducedMotion() ? "auto" : "smooth",
			});
		};

		state.removeExistingAccordions = function(animate) {
			state.accGen += 1;
			var myGen = state.accGen;
			clearTimeout(state.accRemoveTimer);
			els0.listEl.querySelectorAll(".tb-card.is-expanded").forEach(function(c) {
				c.classList.remove("is-expanded");
				c.setAttribute("aria-expanded", "false");
			});
			var existing = els0.listEl.querySelectorAll(".tb-accordion");
			if (!existing.length) return;
			if (!animate || prefersReducedMotion()) {
				existing.forEach(function(el) { el.remove(); });
				return;
			}
			existing.forEach(function(el) { el.classList.remove("is-open"); });
			state.accRemoveTimer = setTimeout(function() {
				if (myGen !== state.accGen) return;
				existing.forEach(function(el) { if (el.parentNode && !el.classList.contains("is-open")) el.remove(); });
			}, 260);
		};

		state.mountAccordionAfterCard = function(cardEl, bodyHtml, animate) {
			if (!cardEl) return null;
			var cardId = cardEl.getAttribute("data-id") || "";
			var current = cardEl.nextElementSibling;
			if (current && current.classList.contains("tb-accordion") && current.getAttribute("data-for") === cardId) {
				var curBody = current.querySelector(".tb-accordion-body");
				if (curBody) curBody.innerHTML = bodyHtml;
				cardEl.classList.add("is-expanded");
				cardEl.setAttribute("aria-expanded", "true");
				if (!current.classList.contains("is-open")) {
					if (animate && !prefersReducedMotion()) void current.offsetHeight;
					current.classList.add("is-open");
				}
				requestAnimationFrame(function() { state.updateReviewClampButtons(); });
				return current;
			}
			var acc = document.createElement("div");
			acc.className = "tb-accordion";
			acc.setAttribute("data-for", cardId);
			acc.setAttribute("role", "region");
			acc.setAttribute("aria-label", "Chi tiết địa điểm");
			var inner = document.createElement("div");
			inner.className = "tb-accordion-inner";
			var body = document.createElement("div");
			body.className = "tb-accordion-body";
			body.innerHTML = bodyHtml;
			inner.appendChild(body);
			acc.appendChild(inner);
			cardEl.insertAdjacentElement("afterend", acc);
			cardEl.classList.add("is-expanded");
			cardEl.setAttribute("aria-expanded", "true");
			if (animate && !prefersReducedMotion()) {
				void acc.offsetHeight;
			}
			acc.classList.add("is-open");
			requestAnimationFrame(function() { state.updateReviewClampButtons(); });
			return acc;
		};

		state.openAccordionLoading = function(cardEl, req) {
			state.closeLightbox();
			state.removeExistingAccordions(true);
			state.openCardId = req.card_id;
			state.openCardIdentity = { place_id: req.place_id || "", name: req.name || "" };
			state.detailReqKey = req.request_key;
			state.detailReqPayload = req;
			state.lastRenderedDetailKey = "";
			state.detailPhotos = [];
			state.detailBodyHtml = formatDaySkeletonHtml();
			state.mountAccordionAfterCard(cardEl, state.detailBodyHtml, true);
			state.ensureCardInView(cardEl);
			if (!prefersReducedMotion()) {
				var openGen = state.accGen;
				setTimeout(function() {
					if (openGen === state.accGen && state.openCardId === req.card_id && cardEl.isConnected) {
						state.ensureCardInView(cardEl);
					}
				}, 270);
			}
			if (req.card_id) state.setActive(req.card_id, { panMap: true });
		};

		state.collapseAccordion = function(emitClose) {
			state.closeLightbox();
			var prevOpenId = state.openCardId;
			state.openCardId = null;
			state.openCardIdentity = null;
			state.detailReqKey = "";
			state.detailReqPayload = null;
			state.lastRenderedDetailKey = "";
			state.detailBodyHtml = "";
			state.detailPhotos = [];
			state.removeExistingAccordions(true);
			if (prevOpenId && state.activeId === prevOpenId) state.setActive(null);
			if (emitClose) state.emit("close_place_detail", {});
		};

		state.renderLightbox = function() {
			if (!state.detailPhotos.length) return;
			var idx = ((state.lightboxIdx % state.detailPhotos.length) + state.detailPhotos.length) % state.detailPhotos.length;
			state.lightboxIdx = idx;
			els0.lbImgEl.src = state.detailPhotos[idx];
			els0.lbCountEl.textContent = (idx + 1) + " / " + state.detailPhotos.length;
			var single = state.detailPhotos.length <= 1;
			els0.lbPrevEl.hidden = single;
			els0.lbNextEl.hidden = single;
			els0.lightboxEl.hidden = false;
		};

		state.closeLightbox = function() {
			els0.lightboxEl.hidden = true;
			els0.lbImgEl.removeAttribute("src");
		};

		els0.lbCloseEl.addEventListener("click", state.closeLightbox);
		els0.lbPrevEl.addEventListener("click", function() { state.lightboxIdx -= 1; state.renderLightbox(); });
		els0.lbNextEl.addEventListener("click", function() { state.lightboxIdx += 1; state.renderLightbox(); });
		els0.lightboxEl.addEventListener("click", function(ev) {
			if (ev.target === els0.lightboxEl) state.closeLightbox();
		});

		// Day tab click delegation (client-side only, zero Streamlit rerun).
		els0.tabsEl.addEventListener("click", function(ev) {
			var btn = ev.target && ev.target.closest ? ev.target.closest(".tb-tab[data-day]") : null;
			if (!btn) return;
			state.switchDay(btn.getAttribute("data-day"));
		});

		// Card hover/focus delegation.
		els0.listEl.addEventListener("mouseover", function(ev) {
			var card = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-id]") : null;
			if (card) state.setActive(card.getAttribute("data-id"), { panMap: true });
		});
		els0.listEl.addEventListener("mouseout", function(ev) {
			var card = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-id]") : null;
			if (!card) return;
			var rel = ev.relatedTarget;
			if (rel && card.contains(rel)) return;
			if (state.activeId === card.getAttribute("data-id")) {
				state.setActive(state.openCardId || null);
			}
		});
		els0.listEl.addEventListener("focusin", function(ev) {
			var card = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-id]") : null;
			if (card) state.setActive(card.getAttribute("data-id"), { panMap: true });
		});
		els0.listEl.addEventListener("focusout", function(ev) {
			var card = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-id]") : null;
			if (!card) return;
			if (!card.contains(ev.relatedTarget) && state.activeId === card.getAttribute("data-id")) {
				state.setActive(state.openCardId || null);
			}
		});

		// Action button, accordion controls & card click delegation inside list.
		els0.listEl.addEventListener("click", function(ev) {
			// Handle interactions inside the expanded accordion without collapsing the card.
			var insideAcc = ev.target && ev.target.closest ? ev.target.closest(".tb-accordion") : null;
			if (insideAcc) {
				var photoBtn = ev.target.closest('[data-action="open-lightbox"]');
				if (photoBtn) {
					state.lightboxIdx = parseInt(photoBtn.getAttribute("data-photo-idx") || "0", 10) || 0;
					state.renderLightbox();
					return;
				}
				var revBtn = ev.target.closest('[data-action="toggle-review"]');
				if (revBtn) {
					var revText = revBtn.previousElementSibling;
					if (revText && revText.classList.contains("tb-rev-text")) {
						var exp = revText.classList.toggle("is-expanded");
						revBtn.textContent = exp ? "Thu gọn" : "Xem thêm";
					}
					return;
				}
				var retryBtn = ev.target.closest('[data-action="retry-detail"]');
				if (retryBtn && state.detailReqPayload) {
					var retryKey = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 7);
					var retryPayload = Object.assign({}, state.detailReqPayload, { request_key: retryKey, retry: true });
					state.detailReqKey = retryKey;
					state.detailReqPayload = retryPayload;
					state.detailBodyHtml = formatDaySkeletonHtml();
					state.lastRenderedDetailKey = "";
					var accBody = insideAcc.querySelector(".tb-accordion-body");
					if (accBody) accBody.innerHTML = state.detailBodyHtml;
					state.emit("open_place_detail", retryPayload);
				}
				return;
			}

			var btn = ev.target && ev.target.closest ? ev.target.closest("[data-action]") : null;
			if (btn) {
				ev.stopPropagation();
				var action = btn.getAttribute("data-action");
				if (action === "close-search") {
					state.emit("close_search", {});
					return;
				}
				if (action === "add-search") {
					var card = btn.closest(".tb-card");
					var sel = card ? card.querySelector(".tb-day-select") : null;
					var dayNum = sel ? parseInt(sel.value, 10) : 1;
					state.emit("add_search_place", {
						place_id: btn.getAttribute("data-place-id") || "",
						day: dayNum,
					});
					return;
				}
				if (action === "ask-assistant") {
					state.emit("ask_assistant", {
						place_id: btn.getAttribute("data-place-id") || "",
						name: btn.getAttribute("data-name") || "",
					});
					return;
				}
				if (action === "add-option") {
					var optCard = btn.closest(".tb-card");
					var optSel = optCard ? optCard.querySelector(".tb-day-select") : null;
					var optDay = optSel ? parseInt(optSel.value, 10) : 1;
					state.emit("add_option", {
						option_index: parseInt(btn.getAttribute("data-index") || "0", 10),
						day: optDay,
					});
					return;
				}
				if (action === "remove-activity") {
					state.emit("remove_activity", {
						day: parseInt(btn.getAttribute("data-day") || "1", 10),
						activity_index: parseInt(btn.getAttribute("data-index") || "0", 10),
					});
					return;
				}
				if (action === "apply-route-suggestion") {
					state.emit("apply_route_suggestion", {
						day: parseInt(btn.getAttribute("data-day") || "1", 10),
					});
					return;
				}
			}

			// Ignore clicks on links, form controls, or buttons inside cards.
			if (ev.target && ev.target.closest && ev.target.closest("a, button, select, input, label")) {
				return;
			}
			var clickedCard = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-place-name]") : null;
			if (!clickedCard) return;
			var cid = clickedCard.getAttribute("data-id") || "";
			if (cid && cid === state.openCardId) {
				state.collapseAccordion(true);
				return;
			}
			var pid = clickedCard.getAttribute("data-place-id") || "";
			var pName = clickedCard.getAttribute("data-place-name") || "";
			var reqKey = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 7);
			var reqPayload = {
				request_key: reqKey,
				place_id: pid,
				name: pName,
				category: clickedCard.getAttribute("data-category") || "",
				is_meal: clickedCard.getAttribute("data-is-meal") === "1",
				address: clickedCard.getAttribute("data-address") || "",
				rating: clickedCard.getAttribute("data-rating") || "",
				reviews: clickedCard.getAttribute("data-reviews") || "",
				price_text: clickedCard.getAttribute("data-price-text") || "",
				thumbnail: clickedCard.getAttribute("data-thumbnail") || "",
				card_id: cid,
				source: clickedCard.getAttribute("data-source") || "itinerary",
			};
			state.openAccordionLoading(clickedCard, reqPayload);
			state.emit("open_place_detail", reqPayload);
		});

		// Global Escape / Arrow handling for lightbox and open accordion.
		state.onKeydown = function(ev) {
			if (!root.isConnected) return;
			if (!els0.lightboxEl.hidden) {
				if (ev.key === "Escape") {
					ev.preventDefault();
					state.closeLightbox();
				} else if (ev.key === "ArrowLeft") {
					ev.preventDefault();
					state.lightboxIdx -= 1;
					state.renderLightbox();
				} else if (ev.key === "ArrowRight") {
					ev.preventDefault();
					state.lightboxIdx += 1;
					state.renderLightbox();
				}
				return;
			}
			if (ev.key === "Escape" && state.openCardId) {
				ev.preventDefault();
				state.collapseAccordion(true);
			}
		};
		window.addEventListener("keydown", state.onKeydown);

		// Client-side catalog autocomplete (no server call per keystroke).
		function hideSuggest() {
			els0.suggestEl.hidden = true;
			state.suggestions = [];
			state.hiIndex = -1;
		}
		function updateClearBtn() {
			els0.searchClear.hidden = !(els0.searchInput.value && els0.searchInput.value.length > 0);
		}
		function filterCatalog(rawQuery) {
			var q = normVi(rawQuery);
			if (q.length < 2) return [];
			var tokens = q.split(" ").filter(Boolean);
			var scored = [];
			for (var i = 0; i < state.catalog.length; i++) {
				var item = state.catalog[i];
				var haystack = (item.norm_name || "") + " " + (item.norm_cat || "");
				var ok = true;
				for (var t = 0; t < tokens.length; t++) {
					if (haystack.indexOf(tokens[t]) === -1) { ok = false; break; }
				}
				if (!ok) continue;
				var prefix = (item.norm_name || "").indexOf(q) === 0 ? 1 : 0;
				scored.push({ item: item, prefix: prefix });
			}
			scored.sort(function(a, b) {
				if (b.prefix !== a.prefix) return b.prefix - a.prefix;
				if ((b.item.rating || 0) !== (a.item.rating || 0)) return (b.item.rating || 0) - (a.item.rating || 0);
				return (b.item.reviews || 0) - (a.item.reviews || 0);
			});
			return scored.slice(0, 8).map(function(s) { return s.item; });
		}
		function renderSuggestions() {
			var raw = (els0.searchInput.value || "").trim();
			updateClearBtn();
			if (raw.length < 2) { hideSuggest(); return; }
			var matches = filterCatalog(raw);
			state.suggestions = matches;
			state.hiIndex = -1;
			els0.suggestEl.textContent = "";

			matches.forEach(function(item, idx) {
				var btn = document.createElement("button");
				btn.type = "button";
				btn.className = "tb-suggest-item";
				btn.setAttribute("role", "option");
				btn.dataset.suggestIdx = String(idx);

				var nameSpan = document.createElement("span");
				nameSpan.className = "tb-suggest-name";
				nameSpan.textContent = item.name || "";

				var metaSpan = document.createElement("span");
				metaSpan.className = "tb-suggest-meta";
				var parts = [];
				if (item.category_label) parts.push(item.category_label);
				if (item.rating_text) parts.push(item.rating_text);
				metaSpan.textContent = parts.join(" · ");

				btn.appendChild(nameSpan);
				btn.appendChild(metaSpan);
				btn.addEventListener("mousedown", function(ev) {
					ev.preventDefault();
					els0.searchInput.value = item.name || raw;
					updateClearBtn();
					hideSuggest();
					state.emit("pick_catalog", {
						place_id: item.place_id,
						query: item.name || raw,
					});
				});
				els0.suggestEl.appendChild(btn);
			});

			var mapsBtn = document.createElement("button");
			mapsBtn.type = "button";
			mapsBtn.className = "tb-suggest-item tb-suggest-maps";
			mapsBtn.setAttribute("role", "option");
			mapsBtn.dataset.suggestIdx = String(matches.length);
			mapsBtn.textContent = "Tìm trên Google Maps: " + raw;
			mapsBtn.addEventListener("mousedown", function(ev) {
				ev.preventDefault();
				hideSuggest();
				state.emit("search", { query: raw });
			});
			els0.suggestEl.appendChild(mapsBtn);
			els0.suggestEl.hidden = false;
		}
		function highlightSuggest(nextIdx) {
			var items = els0.suggestEl.querySelectorAll(".tb-suggest-item");
			if (!items.length) return;
			if (nextIdx < 0) nextIdx = items.length - 1;
			if (nextIdx >= items.length) nextIdx = 0;
			state.hiIndex = nextIdx;
			items.forEach(function(el, i) { el.classList.toggle("is-hi", i === nextIdx); });
		}

		els0.searchInput.addEventListener("input", renderSuggestions);
		els0.searchInput.addEventListener("focus", function() {
			if ((els0.searchInput.value || "").trim().length >= 2) renderSuggestions();
		});
		els0.searchInput.addEventListener("keydown", function(ev) {
			var raw = (els0.searchInput.value || "").trim();
			if (ev.key === "ArrowDown" && !els0.suggestEl.hidden) {
				ev.preventDefault(); highlightSuggest(state.hiIndex + 1); return;
			}
			if (ev.key === "ArrowUp" && !els0.suggestEl.hidden) {
				ev.preventDefault(); highlightSuggest(state.hiIndex - 1); return;
			}
			if (ev.key === "Escape") { hideSuggest(); return; }
			if (ev.key === "Enter") {
				ev.preventDefault();
				if (!raw) return;
				if (!els0.suggestEl.hidden && state.hiIndex >= 0 && state.hiIndex < state.suggestions.length) {
					var picked = state.suggestions[state.hiIndex];
					els0.searchInput.value = picked.name || raw;
					updateClearBtn();
					hideSuggest();
					state.emit("pick_catalog", {
						place_id: picked.place_id,
						query: picked.name || raw,
					});
					return;
				}
				hideSuggest();
				state.emit("search", { query: raw });
			}
		});
		els0.searchClear.addEventListener("click", function() {
			els0.searchInput.value = "";
			updateClearBtn();
			hideSuggest();
			els0.searchInput.focus();
		});
		root.addEventListener("mousedown", function(ev) {
			if (els0.searchWrap && !els0.searchWrap.contains(ev.target)) {
				hideSuggest();
			}
		});

		if (window.ResizeObserver && els0.mapEl) {
			state.lastMapWidth = els0.mapEl.clientWidth || 0;
			state.resizeObserver = new ResizeObserver(function() {
				state.updateTabIndicator();
				state.updateReviewClampButtons();
				var w = els0.mapEl.clientWidth || 0;
				if (state.map) {
					state.map.resize();
					if (w > 0 && state.lastMapWidth > 0 && Math.abs(w - state.lastMapWidth) > 40) {
						state.lastMapWidth = w;
						clearTimeout(state.resizeFitTimer);
						state.resizeFitTimer = setTimeout(function() {
							if (state.map && state.currentFitList && state.currentFitList.length) {
								state.map.resize();
								state.fitListInstant(state.currentFitList);
							}
						}, 80);
					} else if (w > 0) {
						state.lastMapWidth = w;
					}
				} else if (!state.mapInitialized && !state.mapInitPending) {
					state.lastMapWidth = w;
					state.syncMap();
				}
			});
			state.resizeObserver.observe(els0.mapEl);
		}
		if (document.fonts && document.fonts.ready) {
			document.fonts.ready.then(function() {
				if (root.isConnected) state.updateTabIndicator();
			});
		}
	}

	// Update per-render state.
	state.setTriggerValue = component.setTriggerValue;
	state.data = data;
	state.catalog = Array.isArray(data.catalog) ? data.catalog : [];

	var els = state.els;
	var dayOptions = Array.isArray(data.day_options) ? data.day_options : ["all"];
	var tripKey = String(data.trip_key || "");
	var daySeq = typeof data.selected_day_seq === "number" ? data.selected_day_seq : 0;

	if (tripKey !== state.lastTripKey) {
		var stored = readStoredDay(tripKey, daySeq);
		state.selectedDay = resolveDayValue(stored !== null ? stored : data.selected_day, dayOptions);
		state.lastTripKey = tripKey;
		state.lastDaySeq = daySeq;
		state.lastListSig = "";
		if (state.openCardId) state.collapseAccordion(false);
	} else if (daySeq !== state.lastDaySeq) {
		state.selectedDay = resolveDayValue(data.selected_day, dayOptions);
		state.lastDaySeq = daySeq;
		writeStoredDay(tripKey, state.selectedDay, daySeq);
		if (state.openCardId) state.collapseAccordion(false);
	} else {
		state.selectedDay = resolveDayValue(state.selectedDay, dayOptions);
	}

	// Rebuild day tabs only when day options change.
	var daysArr = Array.isArray(data.days) ? data.days : [];
	var tabsSig = dayOptions.join(",");
	if (tabsSig !== state.lastTabsSig) {
		state.lastTabsSig = tabsSig;
		els.tabsEl.querySelectorAll(".tb-tab").forEach(function(n) { n.remove(); });
		var allBtn = document.createElement("button");
		allBtn.type = "button";
		allBtn.className = "tb-tab";
		allBtn.setAttribute("role", "tab");
		allBtn.setAttribute("data-day", "all");
		allBtn.textContent = "Tất cả ngày";
		els.tabsEl.appendChild(allBtn);
		daysArr.forEach(function(day) {
			var b = document.createElement("button");
			b.type = "button";
			b.className = "tb-tab";
			b.setAttribute("role", "tab");
			b.setAttribute("data-day", String(day.day_number));
			b.textContent = day.label || ("Ngày " + day.day_number);
			els.tabsEl.appendChild(b);
		});
	}
	els.tabsEl.querySelectorAll(".tb-tab").forEach(function(btn) {
		var isAct = btn.getAttribute("data-day") === String(state.selectedDay);
		btn.classList.toggle("is-active", isAct);
		btn.setAttribute("aria-selected", isAct ? "true" : "false");
	});
	requestAnimationFrame(function() { state.updateTabIndicator(); });

	// Sync search input state.
	var isSearchOpen = !!(data.search);
	var searchQuery = isSearchOpen ? String(data.search.query || "") : "";
	if (isSearchOpen !== state.lastSearchOpen || searchQuery !== state.lastSearchQuery) {
		if (isSearchOpen && searchQuery) {
			els.searchInput.value = searchQuery;
		} else if (!isSearchOpen && state.lastSearchOpen) {
			els.searchInput.value = "";
		}
		els.searchClear.hidden = !(els.searchInput.value && els.searchInput.value.length > 0);
		state.lastSearchOpen = isSearchOpen;
		state.lastSearchQuery = searchQuery;
	}

	// Render list HTML (initial or updated data).
	var desiredHtml = state.buildListHtmlForDay(state.selectedDay, data);
	var listSig = (isSearchOpen ? "search:" + searchQuery + ":" : "day:" + String(state.selectedDay) + ":") + shortHash(desiredHtml);
	if (listSig !== state.lastListSig) {
		state.lastListSig = listSig;
		state.swapListWithTransition(desiredHtml, false);
	}

	// Sync place detail payload from Python into the open card's inline accordion.
	var detailData = data.place_detail || null;
	if (detailData && detailData.request_key && detailData.request_key === state.detailReqKey && state.openCardId) {
		if (detailData.request_key !== state.lastRenderedDetailKey) {
			state.lastRenderedDetailKey = detailData.request_key;
			state.detailPhotos = Array.isArray(detailData.photos) ? detailData.photos : [];
			state.detailBodyHtml = detailData.html || "";
			var openCardEl = state.cardById[state.openCardId];
			if (openCardEl && state.matchesOpenIdentity(openCardEl)) {
				state.mountAccordionAfterCard(openCardEl, state.detailBodyHtml, false);
				requestAnimationFrame(function() { state.ensureCardInView(openCardEl); });
			}
		}
	}

	var baseAllMarkers = Array.isArray(data.all_markers) ? data.all_markers : (Array.isArray(data.markers) ? data.markers : []);
	var searchMarkers = (isSearchOpen && Array.isArray(data.search.markers)) ? data.search.markers : [];
	var mountedMarkers = baseAllMarkers.concat(searchMarkers);
	if (els.legendSearchEl) {
		els.legendSearchEl.hidden = searchMarkers.length === 0;
	}

	function showMapFallback(text) {
		if (els.emptyEl) {
			els.emptyEl.textContent = text;
			els.emptyEl.style.display = "flex";
		}
	}
	function hideMapFallback() {
		if (els.emptyEl) els.emptyEl.style.display = "none";
	}

	var activeMarkers = isSearchOpen && searchMarkers.length > 0
		? searchMarkers
		: state.getMarkersForDay(state.selectedDay, data).filter(function(m) { return m.kind !== "option"; });
	var fallbackFit = state.getMarkersForDay(state.selectedDay, data);
	state.currentFitList = activeMarkers.length > 0 ? activeMarkers : (fallbackFit.length > 0 ? fallbackFit : mountedMarkers);

	function resizeAndFit() {
		if (!state.map || !root.isConnected) return;
		state.map.resize();
		state.fitListInstant(state.currentFitList);
	}

	function scheduleResizeAndFit() {
		if (state.fitRaf) cancelAnimationFrame(state.fitRaf);
		if (state.fitTimer) clearTimeout(state.fitTimer);
		state.fitRaf = requestAnimationFrame(function() {
			state.fitRaf = requestAnimationFrame(function() {
				state.fitRaf = 0;
				resizeAndFit();
			});
		});
		state.fitTimer = setTimeout(function() {
			state.fitTimer = 0;
			resizeAndFit();
		}, 120);
	}

	function renderAllMarkers() {
		if (!state.map) return;
		state.markers.forEach(function(mk) { mk.remove(); });
		state.markers = [];
		state.markerById = {};
		state.markerMetaById = {};
		state.wrapById = {};
		state.tipById = {};
		state.baseZById = {};

		var rank = { option: 0, day: 1, search: 2 };
		var ordered = mountedMarkers.slice().sort(function(a, b) {
			return (rank[a.kind] || 0) - (rank[b.kind] || 0);
		});

		ordered.forEach(function(m) {
			var isOpt = m.kind === "option";
			var isSearch = m.kind === "search";
			var baseZ = isSearch ? 20 : (isOpt ? 1 : 10);

			var wrap = document.createElement("div");
			wrap.className = "tb-pin-wrap";
			wrap.style.zIndex = String(baseZ);

			var pin = document.createElement("div");
			pin.className = isSearch ? "tb-pin tb-pin-search" : (isOpt ? "tb-pin tb-pin-opt" : "tb-pin");
			if (!isOpt && !isSearch) {
				pin.style.background = state.selectedDay === "all" ? (m.all_color || m.color) : (m.single_color || "#1f6f5c");
			}
			pin.textContent = String(m.label || "");

			var tip = document.createElement("div");
			tip.className = "tb-tooltip";
			tip.textContent = m.name || "";
			tip.hidden = true;

			wrap.appendChild(pin);
			wrap.appendChild(tip);

			var marker = new window.maplibregl.Marker({ element: wrap, anchor: "center" })
				.setLngLat([m.lon, m.lat])
				.addTo(state.map);

			state.markers.push(marker);
			state.markerById[m.id] = marker;
			state.markerMetaById[m.id] = m;
			state.wrapById[m.id] = wrap;
			state.tipById[m.id] = tip;
			state.baseZById[m.id] = baseZ;

			wrap.addEventListener("mouseenter", function() {
				state.setActive(m.id, { scrollCard: true });
			});
			wrap.addEventListener("mouseleave", function() {
				if (state.activeId === m.id) state.setActive(null);
			});
			wrap.addEventListener("click", function(ev) {
				ev.stopPropagation();
				state.setActive(m.id, { scrollCard: true });
			});
		});

		state.applyMarkerVisibilityForDay(state.selectedDay);
		if (state.openCardId && state.markerById[state.openCardId]) {
			state.setActive(state.openCardId, { panMap: false });
		}
	}

	var markerSig = mountedMarkers.map(function(m) {
		return m.id + ":" + m.lat + ":" + m.lon + ":" + m.kind + ":" + (m.label || "");
	}).join("|");

	state.syncMap = function() {
		if (!mountedMarkers.length) {
			showMapFallback("Chưa có tọa độ để vẽ bản đồ.");
			return;
		}
		hideMapFallback();
		if (state.mapInitialized && state.map) {
			var nextViewKey = String(isSearchOpen ? "search:" + searchQuery : "day:" + state.selectedDay) + ":" + markerSig;
			if (markerSig !== state.lastMarkerSig) {
				state.lastMarkerSig = markerSig;
				renderAllMarkers();
				state.lastViewKey = nextViewKey;
				resizeAndFit();
				scheduleResizeAndFit();
			} else if (nextViewKey !== state.lastViewKey) {
				state.lastViewKey = nextViewKey;
				state.applyMarkerVisibilityForDay(state.selectedDay);
				if (state.openCardId && state.markerById[state.openCardId]) {
					state.setActive(state.openCardId, { panMap: false });
				}
				resizeAndFit();
			}
			return;
		}
		if (state.mapInitPending) return;
		if (!els.mapEl || els.mapEl.clientWidth === 0 || els.mapEl.clientHeight === 0) {
			requestAnimationFrame(function() { state.syncMap(); });
			return;
		}
		if (!hasWebGL()) {
			showMapFallback(data.webgl_fallback_text || "Trình duyệt không hiển thị được bản đồ");
			return;
		}
		state.mapInitPending = true;
		loadMapLibre(data.maplibre_js_url, data.maplibre_js_sri)
			.then(function(maplibregl) {
				state.mapInitPending = false;
				if (!maplibregl || !root.isConnected) return;
				if (state.mapInitialized && state.map) {
					state.syncMap();
					return;
				}
				try {
					var initList = state.currentFitList && state.currentFitList.length ? state.currentFitList : mountedMarkers;
					var mapOpts = {
						container: els.mapEl,
						style: data.style_url,
						attributionControl: false,
						maxTileCacheSize: 200,
					};
					if (initList.length === 1) {
						mapOpts.center = [initList[0].lon, initList[0].lat];
						mapOpts.zoom = 14;
					} else {
						var initBounds = new maplibregl.LngLatBounds();
						initList.forEach(function(m) { initBounds.extend([m.lon, m.lat]); });
						mapOpts.bounds = initBounds;
						mapOpts.fitBoundsOptions = {
							padding: { top: 72, bottom: 44, left: 44, right: 44 },
							maxZoom: 15,
						};
					}
					state.map = new maplibregl.Map(mapOpts);
				} catch (err) {
					showMapFallback(data.webgl_fallback_text || "Trình duyệt không hiển thị được bản đồ");
					return;
				}
				state.mapInitialized = true;
				// Zoom control top-right so mobile bottom-left launcher never covers +/- buttons.
				state.map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
				state.map.addControl(new maplibregl.AttributionControl({ compact: false }), "bottom-right");
				state.map.on("click", function() { state.setActive(null); });
				state.map.on("load", function() { resizeAndFit(); });
				state.map.once("idle", function() { if (state.map) state.map.resize(); });
				state.lastMarkerSig = markerSig;
				state.lastViewKey = String(isSearchOpen ? "search:" + searchQuery : "day:" + state.selectedDay) + ":" + markerSig;
				renderAllMarkers();
				resizeAndFit();
				scheduleResizeAndFit();
			})
			.catch(function() {
				state.mapInitPending = false;
				showMapFallback(data.webgl_fallback_text || "Trình duyệt không hiển thị được bản đồ");
			});
	};

	state.syncMap();

	return function() {
		setTimeout(function() {
			if (!root.isConnected) {
				state.cancelMapAnim();
				clearTimeout(state.accRemoveTimer);
				clearTimeout(state.listAnimTimer);
				if (state.fitRaf) cancelAnimationFrame(state.fitRaf);
				if (state.fitTimer) clearTimeout(state.fitTimer);
				if (state.resizeFitTimer) clearTimeout(state.resizeFitTimer);
				if (state.onKeydown) {
					window.removeEventListener("keydown", state.onKeydown);
				}
				if (state.resizeObserver) {
					state.resizeObserver.disconnect();
					state.resizeObserver = null;
				}
				if (state.map) {
					state.map.remove();
					state.map = null;
				}
				state.mapInitialized = false;
			}
		}, 0);
	};
}
"""

_trip_board_component = st.components.v2.component(
	"trip_board",
	html=TRIP_BOARD_HTML,
	css=TRIP_BOARD_CSS,
	js=TRIP_BOARD_JS,
	isolate_styles=True,
)


def render_trip_board(
	itinerary: Itinerary,
	destination: str,
	selected_day: int | str = "all",
	*,
	start_date: date | None = None,
	catalog: Sequence[Place] = (),
	search_result: PlaceSearchResult | None = None,
	transport: str = "motorbike",
	trip_key: str = "",
	selected_day_seq: int = 0,
	place_detail: dict | None = None,
) -> dict | None:
	"""Mount the v2 trip board component and return the triggered action event, if any."""
	payload = build_trip_board_payload(
		itinerary,
		destination,
		selected_day,
		start_date=start_date,
		catalog=catalog,
		search_result=search_result,
		transport=transport,
		trip_key=trip_key,
		selected_day_seq=selected_day_seq,
		place_detail=place_detail,
	)
	result = _trip_board_component(
		key="trip_board",
		data=payload,
		height="content",
		on_action_change=lambda: None,
	)
	if result is None:
		return None
	action = result.get("action") if hasattr(result, "get") else getattr(result, "action", None)
	return action if isinstance(action, dict) else None
