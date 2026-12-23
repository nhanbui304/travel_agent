"""Lazy-fetched Google Maps place details with parsing, caching, and sight summaries."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import logging
import re
import threading
import time as time_mod
from typing import TYPE_CHECKING
from urllib.parse import urlparse, urlunparse

from pydantic import BaseModel, Field

from travel_agent.services.maps_links import place_url
from travel_agent.services.maps_search_service import MapsSearchService

if TYPE_CHECKING:
	from travel_agent.agents.llm import StructuredLLM

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 6 * 3600
MAX_FOOD_PHOTOS = 4
MAX_SIGHT_PHOTOS = 6
MAX_FOOD_REVIEWS = 3
MAX_SIGHT_REVIEWS = 2

_WEEKDAY_LABELS = {
	"monday": "Thứ Hai",
	"tuesday": "Thứ Ba",
	"wednesday": "Thứ Tư",
	"thursday": "Thứ Năm",
	"friday": "Thứ Sáu",
	"saturday": "Thứ Bảy",
	"sunday": "Chủ Nhật",
}

_SUMMARY_INSTRUCTIONS: list[str] = [
	"Viết 2-3 câu ngắn gọn bằng tiếng Việt mô tả địa điểm tham quan dựa CHỈ trên thông tin được cung cấp.",
	"Không bịa giá vé, giờ mở cửa, món ăn, đánh giá hoặc sự kiện lịch sử không có trong dữ liệu.",
	"Giọng văn tự nhiên, trung tính, không dùng emoji.",
]

_DETAILS_CACHE: dict[str, tuple[float, "PlaceDetails"]] = {}
_CACHE_LOCK = threading.Lock()


class PlaceDetailsError(RuntimeError):
	"""Raised when place details cannot be fetched (never cached)."""


class SightSummary(BaseModel):
	description: str = Field(default="", description="2-3 sentence Vietnamese description")


@dataclass(frozen=True)
class PlaceReview:
	author_first_name: str
	rating: float | None
	text: str
	relative_date: str = ""


@dataclass(frozen=True)
class MenuHighlight:
	title: str
	price: str = ""
	thumbnail: str | None = None


@dataclass(frozen=True)
class PlaceDetails:
	place_id: str
	name: str
	category: str = ""
	address: str = ""
	rating: float | None = None
	reviews_count: int | None = None
	price_level: str = ""
	hours: list[str] = field(default_factory=list)
	description: str = ""
	description_auto: bool = False
	photos: list[str] = field(default_factory=list)
	reviews: list[PlaceReview] = field(default_factory=list)
	menu_highlights: list[MenuHighlight] = field(default_factory=list)
	menu_url: str | None = None
	maps_url: str | None = None
	data_id: str = ""


def clear_place_details_cache() -> None:
	with _CACHE_LOCK:
		_DETAILS_CACHE.clear()


def is_food_place(category: str = "", *, is_meal: bool = False) -> bool:
	return is_meal or category.strip().lower() in ("food", "cafe")


def _safe_http_url(url: object) -> str | None:
	if not isinstance(url, str):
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


_WEEKDAY_SHORT: tuple[tuple[str, str], ...] = (
	("thứ hai", "T2"),
	("thứ ba", "T3"),
	("thứ tư", "T4"),
	("thứ năm", "T5"),
	("thứ sáu", "T6"),
	("thứ bảy", "T7"),
	("chủ nhật", "CN"),
	("monday", "T2"),
	("tuesday", "T3"),
	("wednesday", "T4"),
	("thursday", "T5"),
	("friday", "T6"),
	("saturday", "T7"),
	("sunday", "CN"),
	("t2", "T2"),
	("t3", "T3"),
	("t4", "T4"),
	("t5", "T5"),
	("t6", "T6"),
	("t7", "T7"),
	("cn", "CN"),
)
_DAY_ORDER = {"T2": 0, "T3": 1, "T4": 2, "T5": 3, "T6": 4, "T7": 5, "CN": 6}
_DAY_NAMES = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
_PAREN_NOTE_RE = re.compile(r"\s*\([^)]*\)")
_TIME_RANGE_RE = re.compile(r"(\d{1,2}:\d{2})\s*[–—-]\s*(\d{1,2}:\d{2})")
_GOOGLE_IMG_SIZE_RE = re.compile(r"=[^/?#]*$")


def strip_holiday_notes(text: str) -> str:
	"""Drop parenthetical holiday/caveat notes and collapse whitespace."""
	cleaned = _PAREN_NOTE_RE.sub("", str(text or ""))
	return re.sub(r"\s+", " ", cleaned).strip(" ,;·")


def _normalize_hours_value(val: str) -> str:
	cleaned = strip_holiday_notes(val)
	if not cleaned:
		return ""
	cleaned = cleaned.replace(" - ", "–").replace("-", "–")
	m = _TIME_RANGE_RE.search(cleaned)
	if m and cleaned.strip() == m.group(0).replace(" ", ""):
		return f"{m.group(1)}–{m.group(2)}"
	return re.sub(r"\s*–\s*", "–", cleaned)


def _short_day_label(label: str) -> str | None:
	low = label.strip().lower()
	for key, short in _WEEKDAY_SHORT:
		if low == key:
			return short
	return None


def _format_day_span(indices: list[int]) -> str:
	if not indices:
		return ""
	indices = sorted(set(indices))
	spans: list[str] = []
	start = prev = indices[0]
	for idx in indices[1:]:
		if idx == prev + 1:
			prev = idx
		else:
			spans.append(_DAY_NAMES[start] if start == prev else f"{_DAY_NAMES[start]}–{_DAY_NAMES[prev]}")
			start = prev = idx
	spans.append(_DAY_NAMES[start] if start == prev else f"{_DAY_NAMES[start]}–{_DAY_NAMES[prev]}")
	return ", ".join(spans)


def format_hours_summary(hours: Sequence[str]) -> tuple[str, list[str]]:
	"""Return (single-line summary, cleaned per-day lines without holiday notes)."""
	cleaned_lines: list[str] = []
	by_day: list[tuple[int, str, str]] = []  # (day_idx, display_day, clean_val)

	for raw in hours or ():
		line = strip_holiday_notes(raw)
		if not line:
			continue
		if ":" in line:
			day_part, val_part = line.split(":", 1)
			clean_val = _normalize_hours_value(val_part)
			if not clean_val:
				continue
			cleaned_lines.append(f"{day_part.strip()}: {clean_val}")
			short = _short_day_label(day_part)
			if short is not None:
				by_day.append((_DAY_ORDER[short], short, clean_val))
		else:
			clean_val = _normalize_hours_value(line)
			if clean_val:
				cleaned_lines.append(clean_val)

	if not cleaned_lines:
		return "", []
	if not by_day:
		return cleaned_lines[0], cleaned_lines

	# Preserve day order and group days with identical hours.
	groups: dict[str, list[int]] = {}
	for idx, _short, val in by_day:
		groups.setdefault(val, []).append(idx)

	if len(groups) == 1:
		only_val = next(iter(groups))
		if only_val.lower().startswith(("mở cửa", "đóng cửa")):
			return only_val, cleaned_lines
		return f"Mở cửa {only_val}", cleaned_lines

	# Special compact pattern: majority share base hours, remaining share same open time with different close.
	ordered_groups = sorted(groups.items(), key=lambda kv: (-len(kv[1]), min(kv[1])))
	base_val, base_days = ordered_groups[0]
	if len(ordered_groups) == 2:
		other_val, other_days = ordered_groups[1]
		m_base = _TIME_RANGE_RE.fullmatch(base_val)
		m_other = _TIME_RANGE_RE.fullmatch(other_val)
		if m_base and m_other and m_base.group(1) == m_other.group(1) and len(base_days) >= len(other_days):
			span = _format_day_span(other_days)
			return f"{base_val}, {span} đến {m_other.group(2)}", cleaned_lines

	parts = [f"{_format_day_span(days)} {val}" for val, days in sorted(groups.items(), key=lambda kv: min(kv[1]))]
	return ", ".join(parts), cleaned_lines


def sized_photo_url(url: str, *, width: int = 480, height: int = 320) -> str:
	"""Request a resized thumbnail for Google-hosted photo URLs; leave other URLs unchanged."""
	safe = _safe_http_url(url)
	if not safe:
		return ""
	parsed = urlparse(safe)
	host = (parsed.hostname or "").lower()
	if not (host.endswith(".googleusercontent.com") or host.endswith(".ggpht.com")):
		return safe
	stripped_path = _GOOGLE_IMG_SIZE_RE.sub("", parsed.path)
	new_path = f"{stripped_path}=w{int(width)}-h{int(height)}-k-no"
	return urlunparse(parsed._replace(path=new_path))


def _safe_https_url(url: object) -> str | None:
	cleaned = _safe_http_url(url)
	if not cleaned:
		return None
	parsed = urlparse(cleaned)
	if parsed.scheme.lower() != "https":
		return None
	return cleaned


def _to_float(value: object) -> float | None:
	if value is None or isinstance(value, bool):
		return None
	try:
		return float(value)
	except (TypeError, ValueError):
		return None


def _to_int(value: object) -> int | None:
	if value is None or isinstance(value, bool):
		return None
	try:
		return int(value)
	except (TypeError, ValueError):
		return None


def _first_name(raw_author: object) -> str:
	if not isinstance(raw_author, str):
		return "Khách"
	parts = raw_author.strip().split()
	return parts[0] if parts else "Khách"


def _extract_description(place_data: dict) -> str:
	desc = place_data.get("description")
	if isinstance(desc, str) and desc.strip():
		return desc.strip()
	editorial = place_data.get("editorial_summary")
	if isinstance(editorial, str) and editorial.strip():
		return editorial.strip()
	if isinstance(editorial, dict):
		overview = editorial.get("overview") or editorial.get("summary")
		if isinstance(overview, str) and overview.strip():
			return overview.strip()
	return ""


def _extract_hours(place_data: dict) -> list[str]:
	lines: list[str] = []
	raw_hours = place_data.get("hours")
	if isinstance(raw_hours, list):
		for entry in raw_hours:
			if isinstance(entry, str) and entry.strip():
				lines.append(entry.strip())
			elif isinstance(entry, dict):
				for day_key, val in entry.items():
					if isinstance(val, str) and val.strip():
						label = _WEEKDAY_LABELS.get(str(day_key).strip().lower(), str(day_key).strip())
						lines.append(f"{label}: {val.strip()}")
	elif isinstance(raw_hours, str) and raw_hours.strip():
		lines.append(raw_hours.strip())
	if not lines:
		op_hours = place_data.get("operating_hours")
		if isinstance(op_hours, dict):
			for day_key, val in op_hours.items():
				if isinstance(val, str) and val.strip():
					label = _WEEKDAY_LABELS.get(str(day_key).strip().lower(), str(day_key).strip())
					lines.append(f"{label}: {val.strip()}")
	if not lines:
		open_state = place_data.get("open_state")
		if isinstance(open_state, str) and open_state.strip():
			lines.append(open_state.strip())
	return lines


def _append_photo(out: list[str], seen: set[str], candidate: object, limit: int) -> None:
	if len(out) >= limit:
		return
	safe = _safe_http_url(candidate)
	if safe and safe not in seen:
		seen.add(safe)
		out.append(safe)


def _extract_photos(
	place_data: dict,
	extra_photos_payload: dict | None = None,
	*,
	limit: int = MAX_SIGHT_PHOTOS,
) -> list[str]:
	out: list[str] = []
	seen: set[str] = set()
	for source in (place_data, extra_photos_payload or {}):
		if not isinstance(source, dict):
			continue
		for key in ("images", "photos"):
			items = source.get(key)
			if not isinstance(items, list):
				continue
			for item in items:
				if isinstance(item, str):
					_append_photo(out, seen, item, limit)
				elif isinstance(item, dict):
					url = item.get("image") or item.get("original") or item.get("thumbnail")
					_append_photo(out, seen, url, limit)
				if len(out) >= limit:
					return out
	_append_photo(out, seen, place_data.get("thumbnail"), limit)
	return out


def _parse_review_item(item: object) -> PlaceReview | None:
	if not isinstance(item, dict):
		return None
	text = ""
	extracted = item.get("extracted_snippet")
	if isinstance(extracted, dict) and isinstance(extracted.get("original"), str):
		text = extracted["original"].strip()
	if not text:
		for key in ("description", "snippet", "text"):
			val = item.get(key)
			if isinstance(val, str) and val.strip():
				text = val.strip()
				break
	if not text:
		return None
	author = ""
	user_obj = item.get("user")
	if isinstance(user_obj, dict) and isinstance(user_obj.get("name"), str):
		author = user_obj["name"]
	elif isinstance(item.get("username"), str):
		author = item["username"]
	elif isinstance(item.get("author"), str):
		author = item["author"]
	rel_date = str(item.get("date") or item.get("relative_date") or "").strip()
	return PlaceReview(
		author_first_name=_first_name(author),
		rating=_to_float(item.get("rating")),
		text=text,
		relative_date=rel_date,
	)


def _extract_reviews(
	place_data: dict,
	extra_reviews_payload: dict | None = None,
	*,
	limit: int = MAX_FOOD_REVIEWS,
) -> list[PlaceReview]:
	raw_items: list[object] = []
	user_reviews = place_data.get("user_reviews")
	if isinstance(user_reviews, dict):
		for key in ("most_relevant", "reviews"):
			val = user_reviews.get(key)
			if isinstance(val, list):
				raw_items.extend(val)
	elif isinstance(user_reviews, list):
		raw_items.extend(user_reviews)

	if isinstance(extra_reviews_payload, dict):
		extra_list = extra_reviews_payload.get("reviews")
		if isinstance(extra_list, list):
			raw_items.extend(extra_list)

	parsed: list[PlaceReview] = []
	seen_texts: set[str] = set()
	for item in raw_items:
		review = _parse_review_item(item)
		if review is None or review.text in seen_texts:
			continue
		seen_texts.add(review.text)
		parsed.append(review)
		if len(parsed) >= limit:
			break
	return parsed


def _extract_menu(place_data: dict) -> tuple[list[MenuHighlight], str | None]:
	highlights: list[MenuHighlight] = []
	menu_url: str | None = None
	raw_menu = place_data.get("menu")
	raw_items: list[object] = []

	if isinstance(raw_menu, dict):
		menu_url = _safe_https_url(raw_menu.get("link") or raw_menu.get("url"))
		for key in ("highlights", "items"):
			val = raw_menu.get(key)
			if isinstance(val, list):
				raw_items.extend(val)
	elif isinstance(raw_menu, list):
		raw_items.extend(raw_menu)

	for top_key in ("menu_highlights", "featured_menu_items"):
		val = place_data.get(top_key)
		if isinstance(val, list):
			raw_items.extend(val)

	seen_titles: set[str] = set()
	for item in raw_items:
		if not isinstance(item, dict):
			continue
		title = str(item.get("title") or item.get("name") or "").strip()
		if not title or title.lower() in seen_titles:
			continue
		seen_titles.add(title.lower())
		price = str(item.get("price") or "").strip()
		thumb = _safe_http_url(item.get("thumbnail") or item.get("image"))
		highlights.append(MenuHighlight(title=title, price=price, thumbnail=thumb))
		if len(highlights) >= 8:
			break
	return highlights, menu_url


def _resolve_maps_url(place_data: dict, name: str, destination: str) -> str | None:
	raw_link = _safe_https_url(place_data.get("link") or place_data.get("google_maps_url"))
	if raw_link:
		host = (urlparse(raw_link).hostname or "").lower()
		if (
			host == "google.com"
			or host.endswith(".google.com")
			or host.endswith(".google.com.vn")
			or host in ("goo.gl", "maps.app.goo.gl")
		):
			return raw_link
	return _safe_https_url(place_url(name, destination)) if (name or destination) else None


def parse_place_details_response(
	payload: dict,
	*,
	fallback_place_id: str = "",
	fallback_name: str = "",
	category: str = "",
	destination: str = "",
	is_meal: bool = False,
	extra_reviews_payload: dict | None = None,
	extra_photos_payload: dict | None = None,
) -> PlaceDetails:
	"""Parse SerpAPI google_maps (type=place) JSON into a typed PlaceDetails model."""
	place_data = payload.get("place_results") if isinstance(payload, dict) else None
	if not isinstance(place_data, dict):
		raise PlaceDetailsError("Place details response missing place_results")

	place_id = str(place_data.get("place_id") or fallback_place_id or "").strip()
	data_id = str(place_data.get("data_id") or "").strip()
	name = str(place_data.get("title") or fallback_name or "").strip()
	if not name:
		raise PlaceDetailsError("Place details response missing title")

	food = is_food_place(category, is_meal=is_meal)
	photos = _extract_photos(
		place_data,
		extra_photos_payload,
		limit=MAX_SIGHT_PHOTOS,
	)
	reviews = _extract_reviews(
		place_data,
		extra_reviews_payload,
		limit=MAX_FOOD_REVIEWS,
	)
	menu_highlights, menu_url = _extract_menu(place_data)
	price_raw = place_data.get("price")
	price_level = str(price_raw).strip() if price_raw is not None and str(price_raw).strip() else ""

	return PlaceDetails(
		place_id=place_id,
		name=name,
		category=category,
		address=str(place_data.get("address") or "").strip(),
		rating=_to_float(place_data.get("rating")),
		reviews_count=_to_int(place_data.get("reviews")),
		price_level=price_level,
		hours=_extract_hours(place_data),
		description=_extract_description(place_data),
		description_auto=False,
		photos=photos,
		reviews=reviews,
		menu_highlights=menu_highlights,
		menu_url=menu_url,
		maps_url=_resolve_maps_url(place_data, name, destination),
		data_id=data_id,
	)


def _generate_sight_description(
	details: PlaceDetails,
	llm: StructuredLLM | None,
	timeout: float,
) -> str:
	if llm is None:
		return ""
	lines = [f"Tên: {details.name}"]
	if details.category:
		lines.append(f"Loại: {details.category}")
	if details.address:
		lines.append(f"Địa chỉ: {details.address}")
	if details.reviews:
		snippets = [r.text[:240] for r in details.reviews[:3]]
		lines.append("Trích đoạn đánh giá:")
		lines.extend(f"- {s}" for s in snippets)
	prompt = "\n".join(lines) + "\n\nViết đoạn mô tả 2-3 câu bằng tiếng Việt."
	try:
		summary = llm.run(
			prompt,
			SightSummary,
			step="tóm tắt địa điểm",
			deadline=timeout,
			instructions=_SUMMARY_INSTRUCTIONS,
		)
	except Exception as exc:
		logger.warning("sight description generation failed: %s", type(exc).__name__)
		return ""
	return (summary.description or "").strip()


def fetch_place_details(
	place_id: str,
	*,
	name: str = "",
	category: str = "",
	destination: str = "",
	is_meal: bool = False,
	maps: MapsSearchService | None = None,
	llm: StructuredLLM | None = None,
	llm_timeout: float = 30.0,
	cache: dict[str, tuple[float, PlaceDetails]] | None = None,
	ttl_seconds: float = CACHE_TTL_SECONDS,
	now_fn=time_mod.monotonic,
) -> PlaceDetails:
	"""Fetch and cache place details lazily by place_id; never caches failures."""
	pid = (place_id or "").strip()
	food = is_food_place(category, is_meal=is_meal)
	store = _DETAILS_CACHE if cache is None else cache
	now = now_fn()

	if pid:
		with _CACHE_LOCK:
			cached = store.get(pid)
			if cached is not None:
				ts, val = cached
				if (now - ts) < ttl_seconds:
					return val
				store.pop(pid, None)

	if maps is None or not getattr(maps, "api_key", ""):
		raise PlaceDetailsError("Maps service unavailable")

	if not pid:
		if not name:
			raise PlaceDetailsError("Missing place_id and name")
		found = maps.lookup_place(name, destination, category or ("food" if food else "sight"), google_only=True)
		if found is None or not found.place_id:
			raise PlaceDetailsError("Could not resolve place_id")
		pid = found.place_id
		with _CACHE_LOCK:
			cached = store.get(pid)
			if cached is not None:
				ts, val = cached
				if (now - ts) < ttl_seconds:
					return val
				store.pop(pid, None)

	try:
		primary = maps.get_place_details(place_id=pid)
	except Exception as exc:
		logger.warning("fetch_place_details primary call failed: %s", type(exc).__name__)
		raise PlaceDetailsError("Failed to fetch place details") from exc

	details = parse_place_details_response(
		primary,
		fallback_place_id=pid,
		fallback_name=name,
		category=category,
		destination=destination,
		is_meal=is_meal,
	)

	extra_reviews_payload: dict | None = None
	extra_photos_payload: dict | None = None
	desired_reviews = MAX_FOOD_REVIEWS if food else MAX_SIGHT_REVIEWS
	desired_photos = MAX_FOOD_PHOTOS if food else MAX_SIGHT_PHOTOS
	need_reviews = len(details.reviews) < desired_reviews and hasattr(maps, "get_place_reviews")
	need_photos = len(details.photos) < desired_photos and bool(details.data_id) and hasattr(maps, "get_place_photos")

	if need_reviews or need_photos:
		def _fetch_reviews() -> dict | None:
			try:
				return maps.get_place_reviews(
					place_id=details.place_id or pid,
					data_id=details.data_id,
				)
			except Exception as exc:
				logger.warning("fetch_place_details reviews fallback failed: %s", type(exc).__name__)
				return None

		def _fetch_photos() -> dict | None:
			try:
				return maps.get_place_photos(details.data_id)
			except Exception as exc:
				logger.warning("fetch_place_details photos fallback failed: %s", type(exc).__name__)
				return None

		if need_reviews and need_photos:
			with ThreadPoolExecutor(max_workers=2) as pool:
				fut_reviews = pool.submit(_fetch_reviews)
				fut_photos = pool.submit(_fetch_photos)
				extra_reviews_payload = fut_reviews.result()
				extra_photos_payload = fut_photos.result()
		elif need_reviews:
			extra_reviews_payload = _fetch_reviews()
		else:
			extra_photos_payload = _fetch_photos()

	if extra_reviews_payload is not None or extra_photos_payload is not None:
		details = parse_place_details_response(
			primary,
			fallback_place_id=pid,
			fallback_name=name,
			category=category,
			destination=destination,
			is_meal=is_meal,
			extra_reviews_payload=extra_reviews_payload,
			extra_photos_payload=extra_photos_payload,
		)

	if not food and not details.description:
		auto_desc = _generate_sight_description(details, llm, llm_timeout)
		if auto_desc:
			details = PlaceDetails(
				place_id=details.place_id,
				name=details.name,
				category=details.category,
				address=details.address,
				rating=details.rating,
				reviews_count=details.reviews_count,
				price_level=details.price_level,
				hours=details.hours,
				description=auto_desc,
				description_auto=True,
				photos=details.photos,
				reviews=details.reviews,
				menu_highlights=details.menu_highlights,
				menu_url=details.menu_url,
				maps_url=details.maps_url,
				data_id=details.data_id,
			)

	cache_key = details.place_id or pid
	if cache_key:
		with _CACHE_LOCK:
			store[cache_key] = (now_fn(), details)
	return details


def details_to_dict(details: PlaceDetails) -> dict:
	return {
		"place_id": details.place_id,
		"name": details.name,
		"category": details.category,
		"address": details.address,
		"rating": details.rating,
		"reviews_count": details.reviews_count,
		"price_level": details.price_level,
		"hours": list(details.hours),
		"description": details.description,
		"description_auto": details.description_auto,
		"photos": list(details.photos),
		"reviews": [
			{
				"author_first_name": r.author_first_name,
				"rating": r.rating,
				"text": r.text,
				"relative_date": r.relative_date,
			}
			for r in details.reviews
		],
		"menu_highlights": [
			{
				"title": m.title,
				"price": m.price,
				"thumbnail": m.thumbnail,
			}
			for m in details.menu_highlights
		],
		"menu_url": details.menu_url,
		"maps_url": details.maps_url,
		"data_id": details.data_id,
	}
