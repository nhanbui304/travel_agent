"""Interactive TripAdvisor-style place board + MapLibre GL JS map (Streamlit v2 component)."""

from collections.abc import Sequence
from datetime import date
import html
import re
from urllib.parse import urlparse

import streamlit as st

from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryOption,
	activity_price_kind,
	format_day_total,
	format_price,
)
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_links import place_url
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


def _esc(text: str) -> str:
	return html.escape(text, quote=True)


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
	safe_url = _safe_http_url(raw_url)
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

	title_html = _render_title_html(
		activity.title,
		activity.location or activity.title,
		destination,
	)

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
	return (
		f'<article class="tb-card" data-id="{_esc(card_id)}" tabindex="0"{no_pin_attr}>'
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

	return (
		f'<article class="tb-card tb-card-search" data-id="{_esc(card_id)}" tabindex="0" data-has-coords="1">'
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
) -> dict:
	"""Build JSON-serializable payload for the st.components.v2 trip board."""
	is_all = selected_day == "all"
	day_numbers = [d.day_number for d in itinerary.days]
	if is_all:
		days_to_show = list(itinerary.days)
	else:
		days_to_show = [d for d in itinerary.days if d.day_number == selected_day]

	sections_html: list[str] = []
	markers: list[dict] = []

	for day_idx, day in enumerate(days_to_show):
		color = _day_color(day_idx, is_all)
		day_total_text = format_day_total(day.activities)
		day_total_html = (
			f'<div class="tb-day-total">{_esc(day_total_text)}</div>'
			if day_total_text
			else ""
		)
		header_html = ""
		if is_all or day_total_html:
			cleaned_title = clean_day_title(day.title)
			title_suffix = f" · {cleaned_title}" if cleaned_title else ""
			heading = f"Ngày {day.day_number}{title_suffix}"
			warn_html = (
				"".join(f'<div class="tb-warn">⚠️ {_esc(w)}</div>' for w in day.warnings)
				if is_all
				else ""
			)
			header_html = (
				'<div class="tb-sec-head">'
				f'<div class="tb-sec-title"><span class="tb-dot" style="background:{_esc(color)}"></span>'
				f"{_esc(heading)}</div>"
				f"{day_total_html}"
				f"{warn_html}"
				"</div>"
			)

		cards: list[str] = []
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
						"label": str(number),
						"name": pin_name,
						"lat": float(activity.lat),
						"lon": float(activity.lon),
						"color": color,
					}
				)
			if idx < len(day.legs) and day.legs[idx] is not None:
				leg = day.legs[idx]
				km_label = f"{leg.km:.1f}".replace(".", ",")
				cards.append(f'<div class="tb-leg">↓ {leg.minutes} phút · {km_label} km</div>')

		sections_html.append(f'<section class="tb-section">{header_html}{"".join(cards)}</section>')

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
				markers.append(
					{
						"id": card_id,
						"kind": "option",
						"label": letter,
						"name": option.name,
						"lat": float(option.lat),
						"lon": float(option.lon),
						"color": "#d97706",
					}
				)
		sections_html.append(
			'<section class="tb-section tb-section-opt">'
			'<div class="tb-sec-head">'
			'<div class="tb-sec-title"><span class="tb-dot tb-dot-opt"></span>Gợi ý thêm</div>'
			"</div>"
			f'{"".join(opt_cards)}'
			"</section>"
		)

	empty_card_html = (
		'<div class="tb-empty">Chưa có hoạt động nào để hiển thị.</div>'
		if not sections_html
		else ""
	)
	list_html = "".join(sections_html) + empty_card_html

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
		day_marker_sig = ",".join(m["id"] for m in markers if m["kind"] == "day")
		view_key = f"day:{selected_day}:{day_marker_sig}"

	return {
		"style_url": MAP_STYLE_URL,
		"maplibre_js_url": MAPLIBRE_JS_URL,
		"maplibre_js_sri": MAPLIBRE_JS_SRI,
		"webgl_fallback_text": WEBGL_FALLBACK_TEXT,
		"destination": destination,
		"selected_day": selected_day,
		"view_key": view_key,
		"list_html": list_html,
		"markers": markers,
		"search": search_payload,
		"catalog": build_catalog_payload(catalog),
	}


TRIP_BOARD_HTML = f"""
<link rel="stylesheet" href="{MAPLIBRE_CSS_URL}" integrity="{MAPLIBRE_CSS_SRI}" crossorigin="">
<div class="tb-wrap">
	<div class="tb-list" id="tb-list"></div>
	<div class="tb-map-col">
		<div class="tb-map-box">
			<div class="tb-search-wrap" id="tb-search-wrap">
				<div class="tb-search-bar">
					<span class="tb-search-icon" aria-hidden="true">🔍</span>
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
"""

TRIP_BOARD_CSS = """
:host {
	display: block;
	width: 100%;
	color: #16302a;
	font-family: "Be Vietnam Pro", system-ui, -apple-system, sans-serif;
}
* { box-sizing: border-box; }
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
	scrollbar-gutter: stable;
	scrollbar-width: thin;
	scrollbar-color: #c2d4cb transparent;
}
.tb-list::-webkit-scrollbar { width: 6px; }
.tb-list::-webkit-scrollbar-thumb { background: #c2d4cb; border-radius: 999px; }
.tb-list::-webkit-scrollbar-track { background: transparent; }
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
/* Search overlay on top of map */
.tb-search-wrap {
	position: absolute;
	top: 10px;
	left: 10px;
	right: 10px;
	max-width: 390px;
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
	font-size: 14px;
	line-height: 1;
	flex-shrink: 0;
	opacity: 0.75;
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
	padding: 4px 8px;
	border-radius: 6px;
	background: #fffbeb;
	border: 1px solid #f59e0b66;
	color: #92400e;
	font-size: 12px;
	line-height: 1.35;
}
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
	transition: transform 0.14s ease, background-color 0.14s ease, color 0.14s ease, border-color 0.14s ease;
	font-variant-numeric: tabular-nums;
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
	.tb-card, .tb-pin, .tb-btn { transition: none; }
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

function normVi(text) {
	return String(text || "")
		.toLowerCase()
		.replace(/đ/g, "d")
		.normalize("NFD")
		.replace(/[\u0300-\u036f]/g, "")
		.replace(/[^a-z0-9]+/g, " ")
		.trim();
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

export default function(component) {
	var data = component.data || {};
	var root = component.parentElement;
	if (!root) return;

	var state = root.__tbState;
	var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

	if (!state) {
		state = {
			seq: 0,
			map: null,
			mapInitialized: false,
			mapInitPending: false,
			markers: [],
			markerById: {},
			wrapById: {},
			tipById: {},
			baseZById: {},
			cardById: {},
			activeId: null,
			lastViewKey: null,
			lastSearchOpen: false,
			lastSearchQuery: "",
			catalog: [],
			suggestions: [],
			hiIndex: -1,
			setTriggerValue: component.setTriggerValue,
			data: data,
		};
		root.__tbState = state;

		var listEl = root.querySelector("#tb-list");
		var mapEl = root.querySelector("#tb-map");
		var emptyEl = root.querySelector("#tb-map-empty");
		var searchWrap = root.querySelector("#tb-search-wrap");
		var searchInput = root.querySelector("#tb-search-input");
		var searchClear = root.querySelector("#tb-search-clear");
		var suggestEl = root.querySelector("#tb-suggest");
		var legendSearchEl = root.querySelector("#tb-legend-search");

		state.els = {
			listEl: listEl,
			mapEl: mapEl,
			emptyEl: emptyEl,
			searchWrap: searchWrap,
			searchInput: searchInput,
			searchClear: searchClear,
			suggestEl: suggestEl,
			legendSearchEl: legendSearchEl,
		};

		state.emit = function(type, extra) {
			state.seq += 1;
			var evId = Date.now().toString(36) + "-" + state.seq + "-" + Math.random().toString(36).slice(2, 7);
			var payload = Object.assign({ id: evId, type: type }, extra || {});
			if (state.setTriggerValue) {
				state.setTriggerValue("action", payload);
			}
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
				if (opts.scrollCard && listEl) {
					card.scrollIntoView({
						block: "nearest",
						behavior: reduceMotion ? "auto" : "smooth",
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
						state.map.panTo(ll, { duration: reduceMotion ? 0 : 250 });
					}
				}
			}
		};

		// Card hover/focus delegation (no Streamlit rerun on hover).
		listEl.addEventListener("mouseover", function(ev) {
			var card = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-id]") : null;
			if (card) state.setActive(card.getAttribute("data-id"), { panMap: true });
		});
		listEl.addEventListener("mouseout", function(ev) {
			var card = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-id]") : null;
			if (!card) return;
			var rel = ev.relatedTarget;
			if (rel && card.contains(rel)) return;
			if (state.activeId === card.getAttribute("data-id")) state.setActive(null);
		});
		listEl.addEventListener("focusin", function(ev) {
			var card = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-id]") : null;
			if (card) state.setActive(card.getAttribute("data-id"), { panMap: true });
		});
		listEl.addEventListener("focusout", function(ev) {
			var card = ev.target && ev.target.closest ? ev.target.closest(".tb-card[data-id]") : null;
			if (!card) return;
			if (!card.contains(ev.relatedTarget) && state.activeId === card.getAttribute("data-id")) {
				state.setActive(null);
			}
		});

		// Action button delegation inside cards & results panel.
		listEl.addEventListener("click", function(ev) {
			var btn = ev.target && ev.target.closest ? ev.target.closest("[data-action]") : null;
			if (!btn) return;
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
			}
		});

		// Client-side catalog autocomplete (no server call per keystroke).
		function hideSuggest() {
			suggestEl.hidden = true;
			state.suggestions = [];
			state.hiIndex = -1;
		}

		function updateClearBtn() {
			searchClear.hidden = !(searchInput.value && searchInput.value.length > 0);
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
					if (haystack.indexOf(tokens[t]) === -1) {
						ok = false;
						break;
					}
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
			var raw = (searchInput.value || "").trim();
			updateClearBtn();
			if (raw.length < 2) {
				hideSuggest();
				return;
			}
			var matches = filterCatalog(raw);
			state.suggestions = matches;
			state.hiIndex = -1;
			suggestEl.textContent = "";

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
					searchInput.value = item.name || raw;
					updateClearBtn();
					hideSuggest();
					state.emit("pick_catalog", {
						place_id: item.place_id,
						query: item.name || raw,
					});
				});
				suggestEl.appendChild(btn);
			});

			var mapsBtn = document.createElement("button");
			mapsBtn.type = "button";
			mapsBtn.className = "tb-suggest-item tb-suggest-maps";
			mapsBtn.setAttribute("role", "option");
			mapsBtn.dataset.suggestIdx = String(matches.length);
			mapsBtn.textContent = "🔍 Tìm trên Google Maps: " + raw;
			mapsBtn.addEventListener("mousedown", function(ev) {
				ev.preventDefault();
				hideSuggest();
				state.emit("search", { query: raw });
			});
			suggestEl.appendChild(mapsBtn);
			suggestEl.hidden = false;
		}

		function highlightSuggest(nextIdx) {
			var items = suggestEl.querySelectorAll(".tb-suggest-item");
			if (!items.length) return;
			if (nextIdx < 0) nextIdx = items.length - 1;
			if (nextIdx >= items.length) nextIdx = 0;
			state.hiIndex = nextIdx;
			items.forEach(function(el, i) {
				el.classList.toggle("is-hi", i === nextIdx);
			});
		}

		searchInput.addEventListener("input", renderSuggestions);
		searchInput.addEventListener("focus", function() {
			if ((searchInput.value || "").trim().length >= 2) renderSuggestions();
		});
		searchInput.addEventListener("keydown", function(ev) {
			var raw = (searchInput.value || "").trim();
			if (ev.key === "ArrowDown" && !suggestEl.hidden) {
				ev.preventDefault();
				highlightSuggest(state.hiIndex + 1);
				return;
			}
			if (ev.key === "ArrowUp" && !suggestEl.hidden) {
				ev.preventDefault();
				highlightSuggest(state.hiIndex - 1);
				return;
			}
			if (ev.key === "Escape") {
				hideSuggest();
				return;
			}
			if (ev.key === "Enter") {
				ev.preventDefault();
				if (!raw) return;
				if (!suggestEl.hidden && state.hiIndex >= 0 && state.hiIndex < state.suggestions.length) {
					var picked = state.suggestions[state.hiIndex];
					searchInput.value = picked.name || raw;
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
		searchClear.addEventListener("click", function() {
			searchInput.value = "";
			updateClearBtn();
			hideSuggest();
			searchInput.focus();
		});
		root.addEventListener("mousedown", function(ev) {
			if (searchWrap && !searchWrap.contains(ev.target)) {
				hideSuggest();
			}
		});

		if (window.ResizeObserver && mapEl) {
			state.lastMapWidth = mapEl.clientWidth || 0;
			state.resizeObserver = new ResizeObserver(function() {
				var w = mapEl.clientWidth || 0;
				if (state.map) {
					state.map.resize();
					if (w > 0 && state.lastMapWidth > 0 && Math.abs(w - state.lastMapWidth) > 40) {
						state.lastMapWidth = w;
						clearTimeout(state.resizeFitTimer);
						state.resizeFitTimer = setTimeout(function() {
							if (state.map && state.currentFitList && state.currentFitList.length) {
								state.map.resize();
								if (state.currentFitList.length === 1) {
									state.map.jumpTo({ center: [state.currentFitList[0].lon, state.currentFitList[0].lat], zoom: 14 });
								} else {
									var b = new window.maplibregl.LngLatBounds();
									state.currentFitList.forEach(function(m) { b.extend([m.lon, m.lat]); });
									state.map.fitBounds(b, { padding: { top: 72, bottom: 44, left: 44, right: 44 }, maxZoom: 15, duration: 0 });
								}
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
			state.resizeObserver.observe(mapEl);
		}
	}

	// Update per-render state.
	state.setTriggerValue = component.setTriggerValue;
	state.data = data;
	state.catalog = Array.isArray(data.catalog) ? data.catalog : [];

	var els = state.els;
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

	// Render list HTML (either itinerary or search results panel).
	state.activeId = null;
	els.listEl.innerHTML = isSearchOpen ? (data.search.results_html || "") : (data.list_html || "");
	els.listEl.scrollTop = 0;

	// Image error fallbacks.
	function showPlaceholder(img) {
		img.style.display = "none";
		var next = img.nextElementSibling;
		if (next && next.classList.contains("tb-placeholder")) next.hidden = false;
	}
	els.listEl.querySelectorAll(".tb-img").forEach(function(img) {
		img.addEventListener("error", function() { showPlaceholder(img); });
		if (img.complete && img.naturalWidth === 0) showPlaceholder(img);
	});

	state.cardById = {};
	els.listEl.querySelectorAll(".tb-card[data-id]").forEach(function(card) {
		state.cardById[card.getAttribute("data-id")] = card;
	});

	var baseMarkers = Array.isArray(data.markers) ? data.markers : [];
	var searchMarkers = (isSearchOpen && Array.isArray(data.search.markers)) ? data.search.markers : [];
	var allMarkers = baseMarkers.concat(searchMarkers);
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

	function fitMarkersOnMap(fitList) {
		if (!state.map || !fitList || !fitList.length) return;
		if (fitList.length === 1) {
			state.map.jumpTo({ center: [fitList[0].lon, fitList[0].lat], zoom: 14 });
			return;
		}
		var bounds = new window.maplibregl.LngLatBounds();
		fitList.forEach(function(m) { bounds.extend([m.lon, m.lat]); });
		state.map.fitBounds(bounds, {
			padding: { top: 72, bottom: 44, left: 44, right: 44 },
			maxZoom: 15,
			duration: 0,
		});
	}

	var dayMarkers = baseMarkers.filter(function(m) { return m.kind !== "option"; });
	var activeFitList = (isSearchOpen && searchMarkers.length > 0)
		? searchMarkers
		: (dayMarkers.length > 0 ? dayMarkers : baseMarkers);
	state.currentFitList = activeFitList;

	function resizeAndFit() {
		if (!state.map || !root.isConnected) return;
		state.map.resize();
		fitMarkersOnMap(state.currentFitList);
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

	function renderMarkersAndFit() {
		if (!state.map) return;
		state.markers.forEach(function(mk) { mk.remove(); });
		state.markers = [];
		state.markerById = {};
		state.wrapById = {};
		state.tipById = {};
		state.baseZById = {};

		var rank = { option: 0, day: 1, search: 2 };
		var ordered = allMarkers.slice().sort(function(a, b) {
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
			if (!isOpt && !isSearch && m.color) pin.style.background = m.color;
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

		state.lastViewKey = data.view_key || "";
		resizeAndFit();
		scheduleResizeAndFit();
	}

	state.syncMap = function() {
		if (!allMarkers.length) {
			showMapFallback("Chưa có tọa độ để vẽ bản đồ.");
			return;
		}
		hideMapFallback();
		if (state.mapInitialized && state.map) {
			renderMarkersAndFit();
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
					renderMarkersAndFit();
					return;
				}
				try {
					var initList = state.currentFitList && state.currentFitList.length ? state.currentFitList : allMarkers;
					var mapOpts = {
						container: els.mapEl,
						style: data.style_url,
						attributionControl: false,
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
				state.map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-left");
				state.map.addControl(new maplibregl.AttributionControl({ compact: false }), "bottom-right");
				state.map.on("click", function() { state.setActive(null); });
				state.map.on("load", function() { resizeAndFit(); });
				state.map.once("idle", function() { if (state.map) state.map.resize(); });
				renderMarkersAndFit();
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
				if (state.fitRaf) cancelAnimationFrame(state.fitRaf);
				if (state.fitTimer) clearTimeout(state.fitTimer);
				if (state.resizeFitTimer) clearTimeout(state.resizeFitTimer);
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
) -> dict | None:
	"""Mount the v2 trip board component and return the triggered action event, if any."""
	payload = build_trip_board_payload(
		itinerary,
		destination,
		selected_day,
		start_date=start_date,
		catalog=catalog,
		search_result=search_result,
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
