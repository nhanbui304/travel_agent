"""Self-contained TripAdvisor-style place board + MapLibre GL JS map component."""

from datetime import date
import html
import json
import re
from urllib.parse import urlparse

import streamlit.components.v1 as components

from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryOption,
	activity_price_kind,
	format_day_total,
	format_price,
)
from travel_agent.models.place import normalize_name
from travel_agent.services.maps_links import place_url
from travel_agent.services.plan_builder import clean_day_title

MAPLIBRE_CSS_URL = "https://unpkg.com/maplibre-gl@5.24.2/dist/maplibre-gl.css"
MAPLIBRE_CSS_SRI = "sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK"
MAPLIBRE_JS_URL = "https://unpkg.com/maplibre-gl@5.24.2/dist/maplibre-gl.js"
MAPLIBRE_JS_SRI = "sha384-X6kbdejl82fAIaiA17OIV7LfhWyT6rQvwuUjE6h1+vcrMM+DMjVkzy6lgHDrNksF"
MAP_STYLE_URL = "https://tiles.openfreemap.org/styles/positron"
WEBGL_FALLBACK_TEXT = "Trình duyệt không hiển thị được bản đồ"

SINGLE_DAY_COLOR = "#1f6f5c"
DAY_COLORS: tuple[str, ...] = (
	"#1f6f5c",  # teal
	"#1d4ed8",  # blue
	"#b91c1c",  # red
	"#334155",  # slate
	"#9d174d",  # berry
)
BOARD_IFRAME_HEIGHT = 652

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
	meta_html = f'<div class="tb-meta">{"".join(meta_parts)}</div>' if meta_parts else ""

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
		f"{meta_html}{title_html}{place_html}{info_html}{price_html}{desc_html}"
		"</div></article>"
	)


def _render_option_card(
	card_id: str,
	letter: str,
	option: ItineraryOption,
	destination: str,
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

	no_pin_attr = ' data-has-coords="0"' if not has_coords else ' data-has-coords="1"'
	return (
		f'<article class="tb-card tb-card-opt" data-id="{_esc(card_id)}" tabindex="0"{no_pin_attr}>'
		f"{photo_html}"
		'<div class="tb-body">'
		f"{meta_html}{title_html}{info_html}"
		"</div></article>"
	)


def _safe_json_for_script(data: object) -> str:
	return (
		json.dumps(data, ensure_ascii=False)
		.replace("</", "<\\/")
		.replace("\u2028", "\\u2028")
		.replace("\u2029", "\\u2029")
	)


def build_trip_board_html(
	itinerary: Itinerary,
	destination: str,
	selected_day: int | str = "all",
	*,
	start_date: date | None = None,
) -> str:
	"""Build one self-contained HTML string with linked place cards and a MapLibre map."""
	is_all = selected_day == "all"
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
			cards.append(_render_activity_card(card_id, number, color, activity, destination))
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
			opt_cards.append(_render_option_card(card_id, letter, option, destination))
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

	markers_json = _safe_json_for_script(markers)
	style_url_json = _safe_json_for_script(MAP_STYLE_URL)
	webgl_fallback_json = _safe_json_for_script(WEBGL_FALLBACK_TEXT)
	empty_map_style = "" if markers else "display:flex;"
	empty_card_html = (
		'<div class="tb-empty">Chưa có hoạt động nào để hiển thị.</div>'
		if not sections_html
		else ""
	)

	return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="preconnect" href="https://tiles.openfreemap.org" crossorigin>
<link rel="preconnect" href="https://unpkg.com" crossorigin>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{MAPLIBRE_CSS_URL}" integrity="{MAPLIBRE_CSS_SRI}" crossorigin="">
<style>
* {{ box-sizing: border-box; }}
html, body {{
	margin: 0;
	padding: 0;
	background: #fbfcfb;
	color: #16302a;
	font-family: "Be Vietnam Pro", system-ui, -apple-system, sans-serif;
	overflow: hidden;
}}
.tb-wrap {{
	display: flex;
	gap: 12px;
	height: 640px;
	width: 100%;
	padding: 2px;
}}
.tb-list {{
	flex: 0 0 45%;
	min-width: 0;
	height: 636px;
	overflow-y: auto;
	padding-right: 8px;
	scrollbar-gutter: stable;
	scrollbar-width: thin;
	scrollbar-color: #c2d4cb transparent;
}}
.tb-list::-webkit-scrollbar {{ width: 6px; }}
.tb-list::-webkit-scrollbar-thumb {{ background: #c2d4cb; border-radius: 999px; }}
.tb-list::-webkit-scrollbar-track {{ background: transparent; }}
.tb-map-col {{
	flex: 1 1 55%;
	min-width: 0;
	height: 636px;
	display: flex;
	flex-direction: column;
	gap: 6px;
}}
.tb-map-box {{
	position: relative;
	width: 100%;
	height: 604px;
	border: 1px solid #d6e3dc;
	border-radius: 12px;
	overflow: hidden;
	background: #eef4f1;
}}
#tb-map {{
	width: 100%;
	height: 100%;
	z-index: 1;
}}
.tb-map-empty {{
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
}}
.tb-legend {{
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 6px 16px;
	font-size: 12px;
	color: #4f6660;
	line-height: 1.3;
	padding: 0 4px;
}}
.tb-legend-item {{
	display: inline-flex;
	align-items: center;
	gap: 6px;
}}
.tb-legend-pin {{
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
}}
.tb-legend-pin-opt {{
	background: #fffbeb;
	color: #b45309;
	border: 2px solid #d97706;
}}
.tb-section {{ margin-bottom: 14px; }}
.tb-section:last-child {{ margin-bottom: 4px; }}
.tb-sec-head {{
	position: sticky;
	top: 0;
	z-index: 5;
	background: #fbfcfb;
	padding: 4px 0 8px;
	margin-bottom: 8px;
	border-bottom: 1px solid #d6e3dc;
}}
.tb-sec-title {{
	display: flex;
	align-items: center;
	gap: 8px;
	font-size: 14px;
	font-weight: 700;
	color: #16302a;
	line-height: 1.35;
}}
.tb-day-total {{
	margin-top: 2px;
	font-size: 12px;
	font-weight: 500;
	line-height: 1.35;
	color: #4f6660;
	font-variant-numeric: tabular-nums;
}}
.tb-dot {{
	width: 10px;
	height: 10px;
	border-radius: 999px;
	flex-shrink: 0;
}}
.tb-dot-opt {{
	background: #fffbeb;
	border: 2px solid #d97706;
}}
.tb-warn {{
	margin-top: 4px;
	padding: 4px 8px;
	border-radius: 6px;
	background: #fffbeb;
	border: 1px solid #f59e0b66;
	color: #92400e;
	font-size: 12px;
	line-height: 1.35;
}}
.tb-card {{
	display: flex;
	gap: 12px;
	padding: 10px;
	background: #ffffff;
	border: 1px solid #d6e3dc;
	border-radius: 12px;
	cursor: pointer;
	outline: none;
	transition: border-color 0.14s ease, background-color 0.14s ease, box-shadow 0.14s ease;
}}
.tb-card:hover,
.tb-card:focus-visible,
.tb-card.is-active {{
	border-color: #1f6f5c;
	background: #f4f9f7;
	box-shadow: 0 2px 10px rgba(31, 111, 92, 0.12);
}}
.tb-card-opt:hover,
.tb-card-opt:focus-visible,
.tb-card-opt.is-active {{
	border-color: #d97706;
	background: #fffbeb;
	box-shadow: 0 2px 10px rgba(217, 119, 6, 0.14);
}}
.tb-card + .tb-card,
.tb-leg + .tb-card {{ margin-top: 8px; }}
.tb-media {{
	position: relative;
	width: 112px;
	height: 104px;
	flex: 0 0 112px;
	border-radius: 8px;
	overflow: hidden;
	background: #eef4f1;
}}
.tb-img {{
	width: 100%;
	height: 100%;
	object-fit: cover;
	display: block;
}}
.tb-placeholder {{
	width: 100%;
	height: 100%;
	display: flex;
	align-items: center;
	justify-content: center;
	background: #eef4f1;
}}
.tb-placeholder[hidden] {{ display: none; }}
.tb-badge {{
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
}}
.tb-badge-opt {{
	background: #fffbeb;
	color: #b45309;
	border: 2px solid #d97706;
}}
.tb-body {{
	flex: 1 1 auto;
	min-width: 0;
	display: flex;
	flex-direction: column;
	gap: 4px;
}}
.tb-meta {{
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 4px 6px;
	font-size: 11.5px;
	line-height: 1.3;
}}
.tb-time {{
	font-weight: 700;
	color: #1f6f5c;
	font-variant-numeric: tabular-nums;
}}
.tb-chip {{
	display: inline-block;
	padding: 1px 7px;
	border-radius: 999px;
	background: #eef4f1;
	color: #35524b;
	font-weight: 500;
	border: 1px solid #d6e3dc;
}}
.tb-chip-meal {{
	background: #fef3c7;
	color: #92400e;
	border-color: #fde68a;
}}
.tb-dist {{
	color: #92400e;
	font-weight: 500;
}}
.tb-title {{
	font-size: 14px;
	font-weight: 600;
	color: #16302a;
	text-decoration: none;
	line-height: 1.35;
	overflow-wrap: break-word;
}}
a.tb-title:hover {{ color: #1f6f5c; text-decoration: underline; }}
a.tb-title:focus-visible {{
	outline: 2px solid #1f6f5c;
	outline-offset: 2px;
	border-radius: 3px;
}}
.tb-place {{
	font-size: 12px;
	font-weight: 500;
	color: #4f6660;
	line-height: 1.3;
	overflow-wrap: break-word;
}}
.tb-info {{
	display: flex;
	align-items: center;
	flex-wrap: wrap;
	gap: 4px 10px;
	font-size: 12px;
	color: #4f6660;
	font-variant-numeric: tabular-nums;
}}
.tb-rating {{ font-weight: 500; color: #35524b; }}
.tb-price {{
	font-size: 12px;
	font-weight: 500;
	line-height: 1.35;
	color: #1f6f5c;
	font-variant-numeric: tabular-nums;
}}
.tb-no-loc {{
	font-style: italic;
	color: #6b7f79;
}}
.tb-desc {{
	margin: 0;
	font-size: 12.5px;
	line-height: 1.4;
	color: #4f6660;
	display: -webkit-box;
	-webkit-line-clamp: 2;
	-webkit-box-orient: vertical;
	overflow: hidden;
}}
.tb-leg {{
	margin: 4px 0 0 18px;
	padding-left: 10px;
	border-left: 2px solid #d6e3dc;
	font-size: 12px;
	color: #4f6660;
	line-height: 1.7;
	font-variant-numeric: tabular-nums;
}}
.tb-empty {{
	padding: 20px;
	text-align: center;
	color: #4f6660;
	font-size: 13px;
	border: 1px dashed #d6e3dc;
	border-radius: 12px;
}}
/* MapLibre pins: style inner node so MapLibre keeps outer translate() positioning intact */
.tb-pin-wrap {{
	position: absolute;
	top: 0;
	left: 0;
	width: 28px;
	height: 28px;
	cursor: pointer;
	user-select: none;
}}
.tb-pin {{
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
}}
.tb-pin-opt {{
	background: #fffbeb;
	color: #b45309;
	border: 2.5px solid #d97706;
}}
.tb-pin-wrap.is-active .tb-pin {{
	transform: scale(1.32);
	background: #ffffff !important;
	color: #16302a !important;
	border: 2.5px solid #16302a !important;
	box-shadow: 0 4px 12px rgba(22, 48, 42, 0.38);
}}
.tb-tooltip {{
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
}}
.tb-tooltip::after {{
	content: "";
	position: absolute;
	top: 100%;
	left: 50%;
	transform: translateX(-50%);
	border: 5px solid transparent;
	border-top-color: #16302a;
}}
.tb-tooltip[hidden] {{ display: none; }}
.maplibregl-ctrl-attrib {{
	font-family: "Be Vietnam Pro", system-ui, sans-serif;
	font-size: 10.5px;
}}
@media (max-width: 860px) {{
	html, body {{ overflow-y: auto; }}
	.tb-wrap {{
		flex-direction: column;
		height: auto;
		padding: 2px 6px 6px 2px;
	}}
	.tb-list {{
		flex: none;
		width: 100%;
		height: auto;
		max-height: 360px;
		padding-right: 10px;
	}}
	.tb-map-col {{
		flex: none;
		width: 100%;
		height: auto;
	}}
	.tb-map-box {{
		height: 360px;
	}}
	.tb-media {{
		width: 92px;
		height: 92px;
		flex: 0 0 92px;
	}}
}}
@media (prefers-reduced-motion: reduce) {{
	.tb-card, .tb-pin {{ transition: none; }}
}}
</style>
</head>
<body>
<div class="tb-wrap">
	<div class="tb-list" id="tb-list">{"".join(sections_html)}{empty_card_html}</div>
	<div class="tb-map-col">
		<div class="tb-map-box">
			<div id="tb-map"></div>
			<div class="tb-map-empty" id="tb-map-empty" style="{empty_map_style}">Chưa có tọa độ để vẽ bản đồ.</div>
		</div>
		<div class="tb-legend">
			<span class="tb-legend-item"><span class="tb-legend-pin">1</span>Điểm trong lịch</span>
			<span class="tb-legend-item"><span class="tb-legend-pin tb-legend-pin-opt">A</span>Gợi ý thêm (chưa có trong lịch)</span>
		</div>
	</div>
</div>
<script src="{MAPLIBRE_JS_URL}" integrity="{MAPLIBRE_JS_SRI}" crossorigin=""></script>
<script>
(function() {{
	var markersData = {markers_json};
	var styleUrl = {style_url_json};
	var webglFallbackText = {webgl_fallback_json};
	var listEl = document.getElementById("tb-list");
	var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

	// Fallback to neutral placeholder when an external image fails to load.
	function showPlaceholder(img) {{
		img.style.display = "none";
		var next = img.nextElementSibling;
		if (next && next.classList.contains("tb-placeholder")) {{
			next.hidden = false;
		}}
	}}
	document.querySelectorAll(".tb-img").forEach(function(img) {{
		img.addEventListener("error", function() {{ showPlaceholder(img); }});
		if (img.complete && img.naturalWidth === 0) {{
			showPlaceholder(img);
		}}
	}});

	function showMapFallback(text) {{
		var emptyEl = document.getElementById("tb-map-empty");
		if (emptyEl) {{
			emptyEl.textContent = text;
			emptyEl.style.display = "flex";
		}}
	}}

	function hasWebGL() {{
		try {{
			if (!window.WebGLRenderingContext) return false;
			var canvas = document.createElement("canvas");
			return !!(canvas.getContext("webgl2") || canvas.getContext("webgl") || canvas.getContext("experimental-webgl"));
		}} catch (e) {{
			return false;
		}}
	}}

	var cardById = {{}};
	document.querySelectorAll(".tb-card[data-id]").forEach(function(card) {{
		cardById[card.getAttribute("data-id")] = card;
	}});

	var map = null;
	var markerById = {{}};
	var wrapById = {{}};
	var tipById = {{}};
	var baseZById = {{}};
	var activeId = null;

	function isComfortablyInView(ll) {{
		var b = map.getBounds();
		var west = b.getWest(), east = b.getEast(), south = b.getSouth(), north = b.getNorth();
		var padLng = (east - west) * 0.08;
		var padLat = (north - south) * 0.08;
		return ll.lng >= west + padLng && ll.lng <= east - padLng && ll.lat >= south + padLat && ll.lat <= north - padLat;
	}}

	function setActive(id, opts) {{
		opts = opts || {{}};
		if (activeId === id && !opts.scrollCard && !opts.panMap) {{
			return;
		}}
		if (activeId && activeId !== id) {{
			var prevCard = cardById[activeId];
			if (prevCard) prevCard.classList.remove("is-active");
			var prevWrap = wrapById[activeId];
			if (prevWrap) {{
				prevWrap.classList.remove("is-active");
				prevWrap.style.zIndex = String(baseZById[activeId] || 1);
			}}
			var prevTip = tipById[activeId];
			if (prevTip) prevTip.hidden = true;
		}}
		activeId = id || null;
		if (!activeId) return;

		var card = cardById[activeId];
		if (card) {{
			card.classList.add("is-active");
			if (opts.scrollCard && listEl) {{
				card.scrollIntoView({{
					block: "nearest",
					behavior: reduceMotion ? "auto" : "smooth",
				}});
			}}
		}}
		var wrap = wrapById[activeId];
		var marker = markerById[activeId];
		if (wrap && marker) {{
			wrap.classList.add("is-active");
			wrap.style.zIndex = "2000";
			var tip = tipById[activeId];
			if (tip) tip.hidden = false;
			if (opts.panMap && map) {{
				var ll = marker.getLngLat();
				if (!isComfortablyInView(ll)) {{
					map.panTo(ll, {{ duration: reduceMotion ? 0 : 250 }});
				}}
			}}
		}}
	}}

	document.querySelectorAll(".tb-card[data-id]").forEach(function(card) {{
		var id = card.getAttribute("data-id");
		card.addEventListener("mouseenter", function() {{
			setActive(id, {{ panMap: true }});
		}});
		card.addEventListener("mouseleave", function() {{
			if (activeId === id) setActive(null);
		}});
		card.addEventListener("focusin", function() {{
			setActive(id, {{ panMap: true }});
		}});
		card.addEventListener("focusout", function(ev) {{
			if (!card.contains(ev.relatedTarget) && activeId === id) {{
				setActive(null);
			}}
		}});
	}});

	if (markersData.length > 0) {{
		if (typeof maplibregl === "undefined" || !hasWebGL()) {{
			showMapFallback(webglFallbackText);
			return;
		}}

		var mapEl = document.getElementById("tb-map");
		var mapInitialized = false;

		function initMap() {{
			if (mapInitialized || !mapEl) return;
			if (mapEl.clientWidth === 0 || mapEl.clientHeight === 0) return;
			mapInitialized = true;

			try {{
				var dayMarkers = markersData.filter(function(m) {{ return m.kind !== "option"; }});
				var fitMarkers = dayMarkers.length > 0 ? dayMarkers : markersData;
				var mapOpts = {{
					container: "tb-map",
					style: styleUrl,
					attributionControl: false,
				}};
				if (fitMarkers.length === 1) {{
					mapOpts.center = [fitMarkers[0].lon, fitMarkers[0].lat];
					mapOpts.zoom = 14;
				}} else {{
					var bounds = new maplibregl.LngLatBounds();
					fitMarkers.forEach(function(m) {{
						bounds.extend([m.lon, m.lat]);
					}});
					mapOpts.bounds = bounds;
					mapOpts.fitBoundsOptions = {{ padding: 48, maxZoom: 15 }};
				}}
				map = new maplibregl.Map(mapOpts);
			}} catch (err) {{
				showMapFallback(webglFallbackText);
				return;
			}}

			map.addControl(new maplibregl.NavigationControl({{ showCompass: false }}), "top-left");
			map.addControl(new maplibregl.AttributionControl({{ compact: false }}), "bottom-right");

			// Draw option markers first (lower z-index), then day markers above them.
			var ordered = markersData.slice().sort(function(a, b) {{
				if (a.kind === b.kind) return 0;
				return a.kind === "option" ? -1 : 1;
			}});

			ordered.forEach(function(m) {{
				var isOpt = m.kind === "option";
				var baseZ = isOpt ? 1 : 10;

				var wrap = document.createElement("div");
				wrap.className = "tb-pin-wrap";
				wrap.style.zIndex = String(baseZ);

				var pin = document.createElement("div");
				pin.className = isOpt ? "tb-pin tb-pin-opt" : "tb-pin";
				if (!isOpt) pin.style.background = m.color;
				pin.textContent = String(m.label || "");

				var tip = document.createElement("div");
				tip.className = "tb-tooltip";
				tip.textContent = m.name || "";
				tip.hidden = true;

				wrap.appendChild(pin);
				wrap.appendChild(tip);

				var marker = new maplibregl.Marker({{ element: wrap, anchor: "center" }})
					.setLngLat([m.lon, m.lat])
					.addTo(map);

				markerById[m.id] = marker;
				wrapById[m.id] = wrap;
				tipById[m.id] = tip;
				baseZById[m.id] = baseZ;

				wrap.addEventListener("mouseenter", function() {{
					setActive(m.id, {{ scrollCard: true }});
				}});
				wrap.addEventListener("mouseleave", function() {{
					if (activeId === m.id) setActive(null);
				}});
				wrap.addEventListener("click", function(ev) {{
					ev.stopPropagation();
					setActive(m.id, {{ scrollCard: true }});
				}});
			}});

			map.on("click", function() {{
				setActive(null);
			}});
			map.on("load", function() {{
				map.resize();
			}});
			map.once("idle", function() {{
				map.resize();
			}});
		}}

		function refreshSize() {{
			if (!mapInitialized) {{
				initMap();
				return;
			}}
			if (map) map.resize();
		}}
		window.addEventListener("resize", refreshSize);
		if (window.ResizeObserver && mapEl) {{
			new ResizeObserver(refreshSize).observe(mapEl);
		}}
		if (mapEl && mapEl.clientWidth > 0 && mapEl.clientHeight > 0) {{
			initMap();
		}} else {{
			requestAnimationFrame(initMap);
		}}
	}}
}})();
</script>
</body>
</html>"""


def render_trip_board(
	itinerary: Itinerary,
	destination: str,
	selected_day: int | str = "all",
	*,
	start_date: date | None = None,
) -> None:
	html_doc = build_trip_board_html(
		itinerary,
		destination,
		selected_day,
		start_date=start_date,
	)
	components.html(html_doc, height=BOARD_IFRAME_HEIGHT, scrolling=True)
