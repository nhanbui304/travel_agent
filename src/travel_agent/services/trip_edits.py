"""Preview preparation and atomic application of chat-requested trip edits."""

from collections.abc import Callable, Sequence
from copy import deepcopy
from dataclasses import asdict, dataclass, field, fields
from datetime import date, time
import logging
from typing import get_args
import uuid

from travel_agent.agents.llm import StructuredLLM
from travel_agent.config.settings import Settings
from travel_agent.models.chat_schemas import StopPriceEstimates, TripEditOp
from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	sanitize_price,
)
from travel_agent.models.llm_schemas import PlanDraft
from travel_agent.models.place import Place, merge_meals, normalize_name
from travel_agent.models.travel_preferences import Transport, TravelPreferences
from travel_agent.models.trip_request import TripRequest
from travel_agent.prompts.chat_prompts import (
	PRICE_ESTIMATE_INSTRUCTIONS,
	build_price_estimate_prompt,
)
from travel_agent.prompts.planner_prompts import (
	PLANNER_DESCRIPTION,
	PLANNER_INSTRUCTIONS,
	build_plan_prompt,
	schedule_rules,
)
from travel_agent.services.countries import get_country
from travel_agent.services.day_routing import refresh_day_routes
from travel_agent.services.maps_search_service import MapsSearchService, haversine_km
from travel_agent.services.place_search import (
	load_catalog_places,
	search_destination_places,
	trip_destination_center,
)
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.plan_builder import (
	Candidate,
	assign_zones,
	draft_problems,
	draft_to_itinerary,
	fix_draft,
	format_candidates,
	format_zones,
	split_candidates_by_distance,
)
from travel_agent.services.route_optimizer import retime_description, apply_timing_check
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.trip_codec import itinerary_from_dict, itinerary_to_dict
from travel_agent.services.trip_editor import (
	_sort_activities_preserving_untimed,
	is_real_meal_slot,
	parse_hhmm,
	pick_insertion_slot,
	recheck_meal_slot,
)

logger = logging.getLogger(__name__)

_PLACE_FIELDS = {f.name for f in fields(Place)}
_CATEGORY_TEXT = {
	"food": "food quan an nha hang am thuc",
	"cafe": "cafe ca phe coffee tra sua",
	"sight": "sight tham quan du lich check in",
}
_FILLER_TOKENS = frozenset({
	"quan",
	"nha",
	"hang",
	"tiem",
	"cho",
	"mot",
	"cai",
	"khac",
	"moi",
	"nua",
	"gan",
	"day",
	"ngon",
	"dep",
	"o",
	"tai",
	"bang",
	"them",
	"di",
})
_RELAXED_HINTS = (
	"nhe nhang",
	"thong tha",
	"chill",
	"it diem",
	"nghi ngoi",
	"thu gian",
	"thoai mai",
)
_PACKED_HINTS = (
	"nhieu noi",
	"nhieu diem",
	"day dac",
	"lich day",
	"di nhieu",
)
_MEAL_TITLE_PREFIXES = ("Ăn sáng", "Ăn trưa", "Ăn tối")

SearchFn = Callable[[str, str, str | None, tuple[float, float] | None], list[Place]]
ReplanFn = Callable[[int, str, TripRequest, Itinerary], ItineraryDay]
PriceFn = Callable[[str, list[tuple[int, str, str]]], dict[int, tuple[int | None, int | None]]]


class EditOpError(ValueError):
	"""Raised when a single trip edit operation cannot be resolved or applied."""


@dataclass
class EditApplyResult:
	ok: bool
	itinerary: Itinerary | None = None
	touched_days: list[int] = field(default_factory=list)
	error: str = ""
	summary: str = ""
	routing_failed: bool = False
	skipped: bool = False


def place_from_dict(data: dict) -> Place:
	filtered = {k: v for k, v in data.items() if k in _PLACE_FIELDS}
	if "meals" not in filtered or filtered["meals"] is None:
		filtered["meals"] = []
	return Place(**filtered)


def day_to_dict(day: ItineraryDay) -> dict:
	return itinerary_to_dict(Itinerary(days=[day]))["days"][0]


def _day_from_dict(data: dict) -> ItineraryDay:
	return itinerary_from_dict({"days": [data]}).days[0]


def _get_day(itinerary: Itinerary, day_number: int) -> ItineraryDay:
	day = next((d for d in itinerary.days if d.day_number == day_number), None)
	if day is None:
		raise EditOpError(f"Không tìm thấy ngày {day_number} trong lịch trình.")
	return day


def _stop_label(activity: ItineraryActivity) -> str:
	return (activity.title or "").strip() or (activity.location or "").strip() or "điểm dừng"


def _matches_place_name(activity: ItineraryActivity, query_norm: str) -> bool:
	if not query_norm:
		return False
	title_norm = normalize_name(activity.title or "")
	loc_norm = normalize_name(activity.location or "")
	return (query_norm in title_norm) or (bool(loc_norm) and query_norm in loc_norm)


def _build_orig_activity_map(itinerary: Itinerary) -> dict[tuple[int, int], ItineraryActivity]:
	mapping: dict[tuple[int, int], ItineraryActivity] = {}
	for day in itinerary.days:
		for idx, act in enumerate(day.activities):
			mapping[(day.day_number, idx)] = act
	return mapping


def _find_in_day_by_identity(day: ItineraryDay, target: ItineraryActivity) -> int | None:
	for idx, act in enumerate(day.activities):
		if act is target:
			return idx
	return None


def _orig_index_for(
	orig_map: dict[tuple[int, int], ItineraryActivity],
	day_number: int,
	target: ItineraryActivity,
) -> int | None:
	for (d_num, orig_idx), act in orig_map.items():
		if d_num == day_number and act is target:
			return orig_idx
	return None


def _resolve_target(
	day: ItineraryDay,
	orig_map: dict[tuple[int, int], ItineraryActivity],
	*,
	day_number: int,
	index: int | None,
	place_name: str,
	expected_title: str | None = None,
) -> tuple[int, ItineraryActivity]:
	name_norm = normalize_name(place_name or "")

	# When applying a prepared preview, require the referenced original stop to still match.
	if expected_title is not None:
		orig_act = orig_map.get((day_number, index)) if index is not None else None
		if orig_act is not None and orig_act.title == expected_title:
			live_idx = _find_in_day_by_identity(day, orig_act)
			if live_idx is not None:
				return live_idx, orig_act
		raise EditOpError(
			f"Điểm “{expected_title}” trong ngày {day_number} đã thay đổi so với bản xem trước."
		)

	# Prefer the original snapshot index when it still exists in the working day.
	if index is not None:
		orig_act = orig_map.get((day_number, index))
		if orig_act is not None:
			matches_name = (not name_norm) or _matches_place_name(orig_act, name_norm)
			if matches_name:
				live_idx = _find_in_day_by_identity(day, orig_act)
				if live_idx is not None:
					return live_idx, orig_act
		if not name_norm and 0 <= index < len(day.activities):
			return index, day.activities[index]

	if name_norm:
		matches = [
			(idx, act)
			for idx, act in enumerate(day.activities)
			if _matches_place_name(act, name_norm)
		]
		if len(matches) == 1:
			return matches[0]
		if len(matches) > 1:
			raise EditOpError(
				f"Có nhiều điểm trùng với “{place_name}” trong ngày {day_number}, bạn nói rõ giờ hoặc tên hơn nhé."
			)
		raise EditOpError(f"Không tìm thấy “{place_name}” trong ngày {day_number}.")

	raise EditOpError(f"Chỉ số điểm dừng [{index}] không hợp lệ trong ngày {day_number}.")


def _compute_replace_anchor(
	day: ItineraryDay,
	idx: int,
	fallback_center: tuple[float, float] | None,
) -> tuple[float, float] | None:
	prev_pt: tuple[float, float] | None = None
	for i in range(idx - 1, -1, -1):
		act = day.activities[i]
		if act.lat is not None and act.lon is not None:
			prev_pt = (float(act.lat), float(act.lon))
			break

	next_pt: tuple[float, float] | None = None
	for i in range(idx + 1, len(day.activities)):
		act = day.activities[i]
		if act.lat is not None and act.lon is not None:
			next_pt = (float(act.lat), float(act.lon))
			break

	if prev_pt is not None and next_pt is not None:
		return ((prev_pt[0] + next_pt[0]) / 2, (prev_pt[1] + next_pt[1]) / 2)
	if prev_pt is not None:
		return prev_pt
	if next_pt is not None:
		return next_pt
	old_act = day.activities[idx]
	if old_act.lat is not None and old_act.lon is not None:
		return (float(old_act.lat), float(old_act.lon))
	return fallback_center


def _compute_day_anchor(
	day: ItineraryDay,
	fallback_center: tuple[float, float] | None,
) -> tuple[float, float] | None:
	pts = [
		(float(act.lat), float(act.lon))
		for act in day.activities
		if act.lat is not None and act.lon is not None
	]
	if not pts:
		return fallback_center
	return (
		sum(p[0] for p in pts) / len(pts),
		sum(p[1] for p in pts) / len(pts),
	)


def scheduled_exclusions(
	itinerary: Itinerary,
) -> tuple[set[str], set[str]]:
	ids: set[str] = set()
	names: set[str] = set()
	for day in itinerary.days:
		for act in day.activities:
			if act.place_id:
				ids.add(act.place_id)
			if act.location:
				n = normalize_name(act.location)
				if n:
					names.add(n)
			if act.title:
				n = normalize_name(act.title)
				if n:
					names.add(n)
	return ids, names


def core_tokens(query: str) -> list[str]:
	norm = normalize_name(query or "")
	return [tok for tok in norm.split() if tok and tok not in _FILLER_TOKENS]


def _pick_best_candidate(
	candidates: Sequence[Place],
	anchor: tuple[float, float] | None,
) -> Place:
	def sort_key(place: Place) -> tuple[float, float, int]:
		if anchor is not None and place.lat is not None and place.lon is not None:
			dist = haversine_km(anchor, (float(place.lat), float(place.lon)))
		else:
			dist = 0.0
		return (
			dist,
			-(place.rating if place.rating is not None else -1.0),
			-(place.reviews or 0),
		)

	return min(candidates, key=sort_key)


def _match_catalog(
	query: str,
	category: str | None,
	catalog: Sequence[Place],
	exclude_ids: set[str],
	exclude_names: set[str],
) -> list[Place]:
	if not catalog:
		return []
	tokens = core_tokens(query)
	if not tokens and not category:
		return []

	matches: list[Place] = []
	for place in catalog:
		if place.place_id in exclude_ids:
			continue
		p_name = normalize_name(place.name)
		if p_name and p_name in exclude_names:
			continue
		if category and place.category != category and not (tokens and all(t in p_name for t in tokens)):
			continue
		if not tokens:
			matches.append(place)
			continue
		haystack = f"{p_name} {_CATEGORY_TEXT.get(place.category, place.category)}"
		if all(tok in haystack for tok in tokens):
			matches.append(place)
	return matches


def resolve_place_for_edit(
	query: str,
	destination: str,
	category: str | None,
	*,
	anchor: tuple[float, float] | None = None,
	center: tuple[float, float] | None = None,
	exclude_ids: set[str] | None = None,
	exclude_names: set[str] | None = None,
	old_place_id: str | None = None,
	old_name: str | None = None,
	catalog: Sequence[Place] = (),
	maps: MapsSearchService | None = None,
	places_store: PlacesStore | None = None,
	search_fn: SearchFn | None = None,
) -> Place | None:
	"""Resolve a replacement/new place from catalog first, then destination-scoped search."""
	q = (query or "").strip()
	if not q:
		return None
	ex_ids = set(exclude_ids or ())
	ex_names = set(exclude_names or ())
	if old_place_id:
		ex_ids.add(old_place_id)
	if old_name:
		old_norm = normalize_name(old_name)
		if old_norm:
			ex_names.add(old_norm)

	catalog_hits = _match_catalog(q, category, catalog, ex_ids, ex_names)
	if catalog_hits:
		return _pick_best_candidate(catalog_hits, anchor)

	raw_results: list[Place] = []
	if search_fn is not None:
		raw_results = list(search_fn(q, destination, category, anchor) or [])
	elif maps is not None:
		sr = search_destination_places(
			q,
			destination,
			maps,
			places_store,
			center=center,
		)
		raw_results = list(sr.places)

	if not raw_results:
		return None

	filtered = [
		p
		for p in raw_results
		if p.place_id not in ex_ids and normalize_name(p.name) not in ex_names
	]
	if not filtered:
		old_norm = normalize_name(old_name or "")
		filtered = [
			p
			for p in raw_results
			if (not old_place_id or p.place_id != old_place_id)
			and (not old_norm or normalize_name(p.name) != old_norm)
		]
	if not filtered:
		return None
	return _pick_best_candidate(filtered, anchor)


def _infer_pace_for_instruction(instruction: str, fallback: str) -> str:
	norm = normalize_name(instruction or "")
	if any(hint in norm for hint in _RELAXED_HINTS):
		return "relaxed"
	if any(hint in norm for hint in _PACKED_HINTS):
		return "packed"
	return fallback if fallback in ("relaxed", "balanced", "packed") else "balanced"


def _build_replan_candidates(
	day_number: int,
	itinerary: Itinerary,
	catalog: Sequence[Place],
) -> tuple[list[Candidate], list[str]]:
	other_ids: set[str] = set()
	other_names: set[str] = set()
	other_labels: list[str] = []
	for day in itinerary.days:
		if day.day_number == day_number:
			continue
		for act in day.activities:
			if act.place_id:
				other_ids.add(act.place_id)
			label = (act.location or "").strip() or (act.title or "").strip()
			if label:
				n = normalize_name(label)
				if n:
					other_names.add(n)
				if label not in other_labels:
					other_labels.append(label)

	pool_by_id: dict[str, Place] = {}
	for place in catalog:
		pool_by_id.setdefault(place.place_id, place)
	for opt in itinerary.options:
		if opt.place_id and opt.lat is not None and opt.lon is not None:
			pool_by_id.setdefault(
				opt.place_id,
				Place(
					place_id=opt.place_id,
					name=opt.name,
					category=opt.category or "sight",
					city="",
					lat=float(opt.lat),
					lon=float(opt.lon),
					rating=opt.rating,
					reviews=opt.reviews,
					thumbnail=opt.thumbnail,
				),
			)

	candidates: list[Candidate] = []
	for place in pool_by_id.values():
		if place.place_id in other_ids:
			continue
		if normalize_name(place.name) in other_names:
			continue
		candidates.append(
			Candidate(
				ref=f"P{len(candidates) + 1}",
				name=place.name,
				kind=place.category,
				place=place,
				meals=merge_meals(place.meals),
				mentions=place.mentions,
			)
		)
	return candidates, other_labels


def replan_single_day(
	day_number: int,
	instruction: str,
	request: TripRequest,
	itinerary: Itinerary,
	*,
	llm: StructuredLLM,
	places_store: PlacesStore | None,
	maps: MapsSearchService | None,
	config: Settings,
	catalog: Sequence[Place] = (),
	keep: Sequence[str] = (),
) -> ItineraryDay:
	"""Re-plan one day using the existing planner prompt and candidates, leaving other days intact.

	keep: stops this day has already, to plan around. They are not in the answer.
	"""
	_get_day(itinerary, day_number)
	all_catalog = list(catalog) if catalog else load_catalog_places(places_store, request.destination)
	# No day has the number 0, so then the places of this day are left out as well.
	candidates, other_labels = _build_replan_candidates(0 if keep else day_number, itinerary, all_catalog)

	pace = _infer_pace_for_instruction(instruction, request.pace)
	transport = request.transport if request.transport in get_args(Transport) else "motorbike"
	prefs = TravelPreferences(
		destination=request.destination,
		num_days=1,
		start_date=request.start_date or date.today(),
		pace=pace,  # type: ignore[arg-type]
		breakfast_time=request.meal_times[0],
		lunch_time=request.meal_times[1],
		dinner_time=request.meal_times[2],
		transport=transport,  # type: ignore[arg-type]
		country=request.country,
		arrive_time=request.arrive_time if day_number == 1 else None,
		leave_time=request.leave_time if day_number == len(itinerary.days) else None,
	)
	zoned = assign_zones(candidates, num_days=1)
	schedulable_raw, _ = split_candidates_by_distance(zoned, request_text=instruction)
	schedulable = assign_zones(schedulable_raw, num_days=1, keep_distance=True)

	prompt = build_plan_prompt(
		destination=request.destination,
		num_days=1,
		schedule_rules_text=schedule_rules(prefs),
		candidates_text=format_candidates(schedulable),
		tips=[],
		zones_text=format_zones(schedulable),
		country=get_country(request.country),
	)
	extras: list[str] = [
		f"Yêu cầu riêng cho ngày {day_number}: {(instruction or 'lên lịch hợp lý hơn').strip()}",
		"Chỉ tạo đúng 1 ngày đánh số day=1 trong days[] (hệ thống sẽ gắn vào ngày cần sửa).",
	]
	if keep:
		extras.append(
			"Ngày này đã có sẵn: " + ", ".join(keep) + ". Đừng đưa các điểm đó vào days[]. "
			"Chỉ xếp thêm vào giờ còn trống, ưu tiên chỗ gần chúng, bữa ăn nào đã có thì bỏ qua."
		)
	if other_labels:
		extras.append(
			"Không lặp lại địa điểm đã có trong lịch: " + ", ".join(other_labels[:25])
		)
	full_prompt = prompt + "\n\n" + "\n".join(extras)

	draft = llm.run(
		full_prompt,
		PlanDraft,
		step=f"làm lại ngày {day_number}",
		deadline=config.llm_plan_timeout,
		description=PLANNER_DESCRIPTION,
		instructions=PLANNER_INSTRUCTIONS,
	)
	if len(draft.days) == 1:
		draft.days[0].day = 1
	problem = draft_problems(draft, 1, prefs)
	if problem:
		retry_prompt = f"{full_prompt}\n\nLần trước bị lỗi: {problem}. Hãy sửa và trả lại đúng 1 ngày (day=1)."
		draft = llm.run(
			retry_prompt,
			PlanDraft,
			step=f"làm lại ngày {day_number}",
			deadline=config.llm_plan_timeout,
			description=PLANNER_DESCRIPTION,
			instructions=PLANNER_INSTRUCTIONS,
		)
		if len(draft.days) == 1:
			draft.days[0].day = 1
		problem = draft_problems(draft, 1, prefs)
		if problem:
			raise EditOpError(problem)

	fixed = fix_draft(draft, schedulable, prefs)
	temp_it = draft_to_itinerary(fixed, schedulable)
	new_day = temp_it.days[0]
	new_day.day_number = day_number
	for act in new_day.activities:
		act.day_number = day_number

	if maps is not None:
		center = trip_destination_center(itinerary, all_catalog)
		for act in new_day.activities:
			if act.lat is not None and act.lon is not None or not act.location:
				continue
			cat = "food" if act.is_meal else "sight"
			try:
				found = maps.lookup_place(act.location, request.destination, cat, near=center)
			except Exception as exc:
				logger.warning("replan lookup_place failed: %s", type(exc).__name__)
				found = None
			if found is not None:
				act.lat = found.lat
				act.lon = found.lon
				act.place_id = found.place_id or None
				act.rating = found.rating
				act.reviews = found.reviews
				act.thumbnail = found.thumbnail
				act.category = found.category
				if places_store is not None:
					try:
						places_store.upsert([found])
					except Exception:
						pass

	return new_day


def _estimate_prices(
	destination: str,
	items: list[tuple[int, str, str]],
	*,
	llm: StructuredLLM | None,
	config: Settings | None,
	price_fn: PriceFn | None = None,
	country: str = "VN",
) -> dict[int, tuple[int | None, int | None]]:
	if not items:
		return {}
	if price_fn is not None:
		try:
			raw = price_fn(destination, items) or {}
			return {k: sanitize_price(v[0], v[1]) for k, v in raw.items()}
		except Exception as exc:
			logger.warning("price_fn failed: %s", type(exc).__name__)
			return {}
	if llm is None or config is None:
		return {}
	try:
		res = llm.run(
			build_price_estimate_prompt(destination, items, get_country(country)),
			StopPriceEstimates,
			step="ước tính giá",
			deadline=config.llm_extract_timeout,
			instructions=PRICE_ESTIMATE_INSTRUCTIONS,
		)
	except Exception as exc:
		logger.warning("price estimate failed: %s", type(exc).__name__)
		return {}
	return {
		item.op_index: sanitize_price(item.price_min, item.price_max)
		for item in res.items
	}


def _replacement_title(old_act: ItineraryActivity, place: Place) -> str:
	if place.category == "cafe":
		return f"Cà phê {place.name}"
	if place.category != "food":
		return f"Tham quan {place.name}"
	if old_act.is_meal:
		for prefix in _MEAL_TITLE_PREFIXES:
			if old_act.title.strip().lower().startswith(prefix.lower()):
				return f"{prefix} tại {place.name}"
		return f"Ăn tại {place.name}"
	return f"Ghé {place.name}"


def _replacement_is_meal(old_act: ItineraryActivity, place: Place, kept_time: time | None) -> bool:
	if place.category != "food":
		return False
	return old_act.is_meal or is_real_meal_slot(kept_time, place.category)


def _added_title(place: Place, is_meal: bool) -> str:
	if is_meal:
		return f"Ăn tại {place.name}"
	if place.category == "cafe":
		return f"Cà phê {place.name}"
	return f"Ghé {place.name}"


def _place_activity(
	place: Place,
	day_number: int,
	start: time | None,
	title: str,
	is_meal: bool,
	price_min: int | None,
	price_max: int | None,
) -> ItineraryActivity:
	time_prefix = f"{start.strftime('%H:%M')} " if start is not None else ""
	location = place.name
	lo, hi = sanitize_price(price_min, price_max)
	return ItineraryActivity(
		day_number=day_number,
		title=title,
		description=f"{time_prefix}{title} | {location}".strip(),
		start_time=start,
		location=location,
		is_meal=is_meal,
		lat=place.lat,
		lon=place.lon,
		place_id=place.place_id or None,
		rating=place.rating,
		reviews=place.reviews,
		thumbnail=place.thumbnail,
		category=place.category,
		price_min=lo,
		price_max=hi,
	)


def format_op_label(op: dict | TripEditOp, old_act: ItineraryActivity | None = None) -> str:
	data = op.model_dump() if isinstance(op, TripEditOp) else dict(op)
	kind = str(data.get("op") or "")
	day = data.get("day")
	if kind == "remove":
		name = data.get("expected_title") or (_stop_label(old_act) if old_act else data.get("place_name") or "điểm dừng")
		return f"Bỏ {name} (ngày {day})"
	if kind == "move":
		name = data.get("expected_title") or (_stop_label(old_act) if old_act else data.get("place_name") or "điểm dừng")
		to_day = data.get("to_day")
		t_str = str(data.get("time") or "").strip()
		suffix = f", {t_str}" if t_str else ""
		return f"Dời {name} (ngày {day}) sang ngày {to_day}{suffix}"
	if kind == "retime":
		name = data.get("expected_title") or (_stop_label(old_act) if old_act else data.get("place_name") or "điểm dừng")
		old_t = data.get("old_time") or (old_act.start_time.strftime("%H:%M") if old_act and old_act.start_time else "--:--")
		new_t = str(data.get("time") or "").strip()
		return f"Đổi giờ {name} ngày {day}: {old_t} → {new_t}"
	if kind == "replace":
		old_name = data.get("expected_title") or (_stop_label(old_act) if old_act else data.get("place_name") or "điểm cũ")
		place_data = data.get("place")
		new_name = (
			place_data.get("name")
			if isinstance(place_data, dict) and place_data.get("name")
			else data.get("query") or "địa điểm mới"
		)
		t_str = str(data.get("time") or (old_act.start_time.strftime("%H:%M") if old_act and old_act.start_time else "")).strip()
		when = f"ngày {day}, {t_str}" if t_str else f"ngày {day}"
		return f"Thay {old_name} bằng {new_name} ({when})"
	if kind == "add":
		place_data = data.get("place")
		new_name = (
			place_data.get("name")
			if isinstance(place_data, dict) and place_data.get("name")
			else data.get("query") or "địa điểm mới"
		)
		t_str = str(data.get("time") or "").strip()
		when = f"ngày {day}, {t_str}" if t_str else f"ngày {day}"
		return f"Thêm {new_name} ({when})"
	if kind == "replan_day":
		instruction = str(data.get("instruction") or "").strip()
		planned = data.get("planned_day")
		title = planned.get("title", "").strip() if isinstance(planned, dict) else ""
		base = f"Làm lại ngày {day}"
		if instruction:
			base += f" ({instruction})"
		if title:
			base += f": {title}"
		return base
	return f"Thay đổi ngày {day}"


def _as_op_dict(op: dict | TripEditOp) -> dict:
	return op.model_dump() if isinstance(op, TripEditOp) else deepcopy(op)


def prepare_edit_preview(
	itinerary: Itinerary,
	request: TripRequest,
	ops: Sequence[TripEditOp | dict],
	*,
	catalog: Sequence[Place] = (),
	maps: MapsSearchService | None = None,
	places_store: PlacesStore | None = None,
	llm: StructuredLLM | None = None,
	config: Settings | None = None,
	search_fn: SearchFn | None = None,
	replan_fn: ReplanFn | None = None,
	price_fn: PriceFn | None = None,
) -> tuple[dict | None, str | None]:
	"""Validate & resolve edit ops into a preview payload without mutating itinerary."""
	if not ops:
		return None, "Bạn muốn sửa điểm nào, ngày nào nhỉ? Nói rõ hơn giúp mình nhé."

	sim = deepcopy(itinerary)
	orig_map = _build_orig_activity_map(sim)
	all_catalog = list(catalog) if catalog else load_catalog_places(places_store, request.destination)
	center = trip_destination_center(sim, all_catalog)

	resolved_ops: list[dict] = []
	price_requests: list[tuple[int, str, str]] = []
	labels: list[str] = []

	for raw_op in ops:
		op = _as_op_dict(raw_op)
		kind = str(op.get("op") or "")
		label_hint = format_op_label(op)
		try:
			day_num = int(op["day"])
			day = _get_day(sim, day_num)

			if kind == "remove":
				idx, act = _resolve_target(
					day, orig_map, day_number=day_num, index=op.get("index"), place_name=op.get("place_name") or ""
				)
				resolved_orig_idx = _orig_index_for(orig_map, day_num, act)
				if resolved_orig_idx is not None:
					op["index"] = resolved_orig_idx
				op["expected_title"] = act.title
				op["place_name"] = op.get("place_name") or act.title
				day.activities.pop(idx)

			elif kind == "move":
				idx, act = _resolve_target(
					day, orig_map, day_number=day_num, index=op.get("index"), place_name=op.get("place_name") or ""
				)
				to_day_raw = op.get("to_day")
				if to_day_raw is None:
					raise EditOpError("Thiếu ngày đích cần dời tới.")
				to_day_num = int(to_day_raw)
				to_day = _get_day(sim, to_day_num)
				raw_time = str(op.get("time") or "").strip()
				if raw_time:
					parsed = parse_hhmm(raw_time)
					if parsed is None:
						raise EditOpError(f"Giờ “{raw_time}” không hợp lệ (dùng HH:MM).")
					op["time"] = parsed.strftime("%H:%M")
					act.description = retime_description(act.description, act.start_time, parsed)
					act.start_time = parsed
				elif act.start_time is None:
					slot = pick_insertion_slot(to_day, act.lat, act.lon)
					act.start_time = slot
					op["time"] = slot.strftime("%H:%M")
				resolved_orig_idx = _orig_index_for(orig_map, day_num, act)
				if resolved_orig_idx is not None:
					op["index"] = resolved_orig_idx
				op["expected_title"] = act.title
				op["to_day"] = to_day_num
				day.activities.pop(idx)
				act.day_number = to_day_num
				to_day.activities.append(act)
				to_day.activities = _sort_activities_preserving_untimed(to_day.activities)

			elif kind == "retime":
				idx, act = _resolve_target(
					day, orig_map, day_number=day_num, index=op.get("index"), place_name=op.get("place_name") or ""
				)
				raw_time = str(op.get("time") or "").strip()
				parsed = parse_hhmm(raw_time)
				if parsed is None:
					raise EditOpError(f"Giờ “{raw_time}” không hợp lệ (dùng HH:MM).")
				resolved_orig_idx = _orig_index_for(orig_map, day_num, act)
				if resolved_orig_idx is not None:
					op["index"] = resolved_orig_idx
				op["expected_title"] = act.title
				op["old_time"] = act.start_time.strftime("%H:%M") if act.start_time else "--:--"
				op["time"] = parsed.strftime("%H:%M")
				act.description = retime_description(act.description, act.start_time, parsed)
				act.start_time = parsed
				day.activities = _sort_activities_preserving_untimed(day.activities)

			elif kind == "replace":
				idx, act = _resolve_target(
					day, orig_map, day_number=day_num, index=op.get("index"), place_name=op.get("place_name") or ""
				)
				query = str(op.get("query") or "").strip()
				if not query:
					raise EditOpError("Thiếu tên hoặc loại địa điểm mới cần thay.")
				cat = op.get("category") or (act.category if act.category in ("food", "cafe", "sight") else ("food" if act.is_meal else None))
				anchor = _compute_replace_anchor(day, idx, center)
				ex_ids, ex_names = scheduled_exclusions(sim)
				place = resolve_place_for_edit(
					query,
					request.destination,
					cat,
					anchor=anchor,
					center=center,
					exclude_ids=ex_ids,
					exclude_names=ex_names,
					old_place_id=act.place_id,
					old_name=act.location or act.title,
					catalog=all_catalog,
					maps=maps,
					places_store=places_store,
					search_fn=search_fn,
				)
				if place is None:
					if maps is None and search_fn is None:
						raise EditOpError(f"Chưa tra được Google Maps để tìm “{query}”.")
					raise EditOpError(f"Không tìm thấy “{query}” phù hợp ở {request.destination}.")
				raw_time = str(op.get("time") or "").strip()
				kept_time = parse_hhmm(raw_time) if raw_time else act.start_time
				if raw_time and kept_time is None:
					raise EditOpError(f"Giờ “{raw_time}” không hợp lệ (dùng HH:MM).")
				resolved_orig_idx = _orig_index_for(orig_map, day_num, act)
				if resolved_orig_idx is not None:
					op["index"] = resolved_orig_idx
				op["expected_title"] = act.title
				op["place"] = asdict(place)
				op["time"] = kept_time.strftime("%H:%M") if kept_time else ""
				op["category"] = place.category
				price_requests.append((len(resolved_ops), place.name, place.category))
				new_act = _place_activity(
					place,
					day_num,
					kept_time,
					_replacement_title(act, place),
					_replacement_is_meal(act, place, kept_time),
					None,
					None,
				)
				day.activities[idx] = new_act
				all_catalog.append(place)

			elif kind == "add":
				query = str(op.get("query") or "").strip()
				if not query:
					raise EditOpError("Thiếu tên địa điểm cần thêm.")
				cat = op.get("category")
				anchor = _compute_day_anchor(day, center)
				ex_ids, ex_names = scheduled_exclusions(sim)
				place = resolve_place_for_edit(
					query,
					request.destination,
					cat,
					anchor=anchor,
					center=center,
					exclude_ids=ex_ids,
					exclude_names=ex_names,
					catalog=all_catalog,
					maps=maps,
					places_store=places_store,
					search_fn=search_fn,
				)
				if place is None:
					if maps is None and search_fn is None:
						raise EditOpError(f"Chưa tra được Google Maps để tìm “{query}”.")
					raise EditOpError(f"Không tìm thấy “{query}” phù hợp ở {request.destination}.")
				raw_time = str(op.get("time") or "").strip()
				if raw_time:
					start = parse_hhmm(raw_time)
					if start is None:
						raise EditOpError(f"Giờ “{raw_time}” không hợp lệ (dùng HH:MM).")
				else:
					start = pick_insertion_slot(day, place.lat, place.lon)
				is_meal = is_real_meal_slot(start, place.category)
				op["place"] = asdict(place)
				op["time"] = start.strftime("%H:%M")
				op["category"] = place.category
				price_requests.append((len(resolved_ops), place.name, place.category))
				day.activities.append(
					_place_activity(place, day_num, start, _added_title(place, is_meal), is_meal, None, None)
				)
				day.activities = _sort_activities_preserving_untimed(day.activities)
				all_catalog.append(place)

			elif kind == "replan_day":
				instruction = str(op.get("instruction") or "").strip()
				if replan_fn is not None:
					new_day = replan_fn(day_num, instruction, request, deepcopy(sim))
				elif llm is not None and config is not None:
					new_day = replan_single_day(
						day_num,
						instruction,
						request,
						sim,
						llm=llm,
						places_store=places_store,
						maps=maps,
						config=config,
						catalog=all_catalog,
					)
				else:
					raise EditOpError("Chưa có bộ lập lịch để làm lại ngày này.")
				new_day.day_number = day_num
				for act in new_day.activities:
					act.day_number = day_num
				op["planned_day"] = day_to_dict(new_day)
				op["preview_stops"] = [
					f"{a.start_time.strftime('%H:%M') if a.start_time else '--:--'} {a.title}"
					for a in new_day.activities
				]
				day_idx = next(i for i, d in enumerate(sim.days) if d.day_number == day_num)
				sim.days[day_idx] = new_day

			else:
				raise EditOpError(f"Thao tác “{kind}” chưa được hỗ trợ.")
		except EditOpError as exc:
			return None, f"Không chuẩn bị được thay đổi “{label_hint}”: {exc}"
		except Exception as exc:
			logger.warning("prepare_edit_preview op %s failed: %s", kind, type(exc).__name__)
			return None, f"Không chuẩn bị được thay đổi “{label_hint}”: đã có lỗi nội bộ."

		resolved_ops.append(op)
		labels.append(format_op_label(op))

	if price_requests:
		estimates = _estimate_prices(
			request.destination,
			price_requests,
			llm=llm,
			config=config,
			price_fn=price_fn,
			country=request.country,
		)
		for op_idx, (lo, hi) in estimates.items():
			if 0 <= op_idx < len(resolved_ops):
				resolved_ops[op_idx]["price_min"] = lo
				resolved_ops[op_idx]["price_max"] = hi

	payload = {
		"type": "edit_trip",
		"edit_id": str(uuid.uuid4()),
		"status": "pending",
		"applied": False,
		"ops": resolved_ops,
		"labels": labels,
	}
	return payload, None


def apply_edit_ops(
	itinerary: Itinerary,
	request: TripRequest,
	ops: Sequence[TripEditOp | dict],
	*,
	catalog: Sequence[Place] = (),
	search_fn: SearchFn | None = None,
	replan_fn: ReplanFn | None = None,
	routing_factory: Callable[[], RoutingService | None] | None = None,
	handled_edit_ids: set[str] | None = None,
	edit_id: str | None = None,
	mark_handled: bool = True,
) -> EditApplyResult:
	"""Apply edit ops atomically on a copy, then refresh routes, timing, and meal slots."""
	if edit_id and handled_edit_ids is not None and edit_id in handled_edit_ids:
		return EditApplyResult(ok=False, skipped=True)

	working = deepcopy(itinerary)
	orig_map = _build_orig_activity_map(working)
	center = trip_destination_center(working, catalog)
	touched_days: set[int] = set()
	# For days that only received retime ops, remember the earliest sorted index of any
	# retimed stop so earlier stops are never pushed by the timing check.
	day_ops_kind: dict[int, set[str]] = {}
	retime_targets: dict[int, list[ItineraryActivity]] = {}
	day_order_changed: set[int] = set()
	applied_labels: list[str] = []

	for raw_op in ops:
		op = _as_op_dict(raw_op)
		kind = str(op.get("op") or "")
		label_hint = format_op_label(op)
		try:
			day_num = int(op["day"])
			day = _get_day(working, day_num)
			day_ops_kind.setdefault(day_num, set()).add(kind)

			if kind == "remove":
				idx, act = _resolve_target(
					day,
					orig_map,
					day_number=day_num,
					index=op.get("index"),
					place_name=op.get("place_name") or "",
					expected_title=op.get("expected_title"),
				)
				applied_labels.append(format_op_label(op, act))
				day.activities.pop(idx)
				touched_days.add(day_num)

			elif kind == "move":
				idx, act = _resolve_target(
					day,
					orig_map,
					day_number=day_num,
					index=op.get("index"),
					place_name=op.get("place_name") or "",
					expected_title=op.get("expected_title"),
				)
				to_day_raw = op.get("to_day")
				if to_day_raw is None:
					raise EditOpError("Thiếu ngày đích cần dời tới.")
				to_day_num = int(to_day_raw)
				to_day = _get_day(working, to_day_num)
				raw_time = str(op.get("time") or "").strip()
				if raw_time:
					parsed = parse_hhmm(raw_time)
					if parsed is None:
						raise EditOpError(f"Giờ “{raw_time}” không hợp lệ (dùng HH:MM).")
					act.description = retime_description(act.description, act.start_time, parsed)
					act.start_time = parsed
				elif act.start_time is None:
					act.start_time = pick_insertion_slot(to_day, act.lat, act.lon)
				applied_labels.append(format_op_label(op, act))
				day.activities.pop(idx)
				act.day_number = to_day_num
				to_day.activities.append(act)
				to_day.activities = _sort_activities_preserving_untimed(to_day.activities)
				touched_days.add(day_num)
				touched_days.add(to_day_num)
				day_ops_kind.setdefault(to_day_num, set()).add("move")

			elif kind == "retime":
				idx, act = _resolve_target(
					day,
					orig_map,
					day_number=day_num,
					index=op.get("index"),
					place_name=op.get("place_name") or "",
					expected_title=op.get("expected_title"),
				)
				raw_time = str(op.get("time") or "").strip()
				parsed = parse_hhmm(raw_time)
				if parsed is None:
					raise EditOpError(f"Giờ “{raw_time}” không hợp lệ (dùng HH:MM).")
				applied_labels.append(format_op_label(op, act))
				order_before = [id(a) for a in day.activities]
				act.description = retime_description(act.description, act.start_time, parsed)
				act.start_time = parsed
				day.activities = _sort_activities_preserving_untimed(day.activities)
				if [id(a) for a in day.activities] != order_before:
					day_order_changed.add(day_num)
				retime_targets.setdefault(day_num, []).append(act)
				touched_days.add(day_num)

			elif kind == "replace":
				idx, act = _resolve_target(
					day,
					orig_map,
					day_number=day_num,
					index=op.get("index"),
					place_name=op.get("place_name") or "",
					expected_title=op.get("expected_title"),
				)
				place_data = op.get("place")
				if isinstance(place_data, dict):
					place = place_from_dict(place_data)
				else:
					query = str(op.get("query") or "").strip()
					anchor = _compute_replace_anchor(day, idx, center)
					ex_ids, ex_names = scheduled_exclusions(working)
					cat = op.get("category") or (act.category if act.category in ("food", "cafe", "sight") else None)
					place = resolve_place_for_edit(
						query,
						request.destination,
						cat,
						anchor=anchor,
						center=center,
						exclude_ids=ex_ids,
						exclude_names=ex_names,
						old_place_id=act.place_id,
						old_name=act.location or act.title,
						catalog=catalog,
						search_fn=search_fn,
					)
				if place is None:
					raise EditOpError(f"Không tìm thấy “{op.get('query') or ''}” để thay thế.")
				raw_time = str(op.get("time") or "").strip()
				kept_time = parse_hhmm(raw_time) if raw_time else act.start_time
				if raw_time and kept_time is None:
					raise EditOpError(f"Giờ “{raw_time}” không hợp lệ (dùng HH:MM).")
				lo, hi = sanitize_price(op.get("price_min"), op.get("price_max"))
				new_act = _place_activity(
					place,
					day_num,
					kept_time,
					_replacement_title(act, place),
					_replacement_is_meal(act, place, kept_time),
					lo,
					hi,
				)
				applied_labels.append(format_op_label({**op, "place": asdict(place)}, act))
				day.activities[idx] = new_act
				touched_days.add(day_num)

			elif kind == "add":
				place_data = op.get("place")
				if isinstance(place_data, dict):
					place = place_from_dict(place_data)
				else:
					query = str(op.get("query") or "").strip()
					anchor = _compute_day_anchor(day, center)
					ex_ids, ex_names = scheduled_exclusions(working)
					place = resolve_place_for_edit(
						query,
						request.destination,
						op.get("category"),
						anchor=anchor,
						center=center,
						exclude_ids=ex_ids,
						exclude_names=ex_names,
						catalog=catalog,
						search_fn=search_fn,
					)
				if place is None:
					raise EditOpError(f"Không tìm thấy “{op.get('query') or ''}” để thêm.")
				raw_time = str(op.get("time") or "").strip()
				if raw_time:
					start = parse_hhmm(raw_time)
					if start is None:
						raise EditOpError(f"Giờ “{raw_time}” không hợp lệ (dùng HH:MM).")
				else:
					start = pick_insertion_slot(day, place.lat, place.lon)
				is_meal = is_real_meal_slot(start, place.category)
				lo, hi = sanitize_price(op.get("price_min"), op.get("price_max"))
				applied_labels.append(format_op_label({**op, "place": asdict(place), "time": start.strftime("%H:%M")}))
				day.activities.append(
					_place_activity(place, day_num, start, _added_title(place, is_meal), is_meal, lo, hi)
				)
				day.activities = _sort_activities_preserving_untimed(day.activities)
				touched_days.add(day_num)

			elif kind == "replan_day":
				planned_data = op.get("planned_day")
				if isinstance(planned_data, dict):
					new_day = _day_from_dict(planned_data)
				elif replan_fn is not None:
					new_day = replan_fn(day_num, str(op.get("instruction") or ""), request, deepcopy(working))
				else:
					raise EditOpError("Chưa có dữ liệu làm lại cho ngày này.")
				new_day.day_number = day_num
				for act in new_day.activities:
					act.day_number = day_num
				day_idx = next(i for i, d in enumerate(working.days) if d.day_number == day_num)
				working.days[day_idx] = new_day
				applied_labels.append(format_op_label({**op, "planned_day": {"title": new_day.title}}))
				touched_days.add(day_num)

			else:
				raise EditOpError(f"Thao tác “{kind}” chưa được hỗ trợ.")
		except EditOpError as exc:
			return EditApplyResult(
				ok=False,
				error=f"Không áp dụng được thay đổi “{label_hint}”: {exc}",
			)
		except Exception as exc:
			logger.warning("apply_edit_ops op %s failed: %s", kind, type(exc).__name__)
			return EditApplyResult(
				ok=False,
				error=f"Không áp dụng được thay đổi “{label_hint}”: đã có lỗi khi xử lý.",
			)

	routing: RoutingService | None = None
	routing_failed = False
	if routing_factory is not None:
		try:
			routing = routing_factory()
		except Exception as exc:
			logger.warning("routing_factory failed: %s", type(exc).__name__)
			routing_failed = True
			routing = None

	for day_num in sorted(touched_days):
		day = _get_day(working, day_num)
		retime_only = day_ops_kind.get(day_num) == {"retime"}
		keep_before: int | None = None
		if retime_only:
			idxs = [
				idx
				for idx, act in enumerate(day.activities)
				if any(act is target for target in retime_targets.get(day_num, ()))
			]
			if idxs:
				keep_before = min(idxs)

		can_reuse_legs = (
			retime_only
			and day_num not in day_order_changed
			and len(day.legs) == max(0, len(day.activities) - 1)
			and bool(day.legs)
		)
		if routing is not None:
			try:
				refresh_day_routes(
					day,
					request.destination,
					request.transport,
					routing,
					geocode_missing=False,
					keep_before_index=keep_before,
				)
			except Exception as exc:
				logger.warning("edit refresh_day_routes failed day %s: %s", day_num, type(exc).__name__)
				routing_failed = True
				if can_reuse_legs:
					apply_timing_check(day, start_index=keep_before or 0)
				else:
					day.legs = []
					day.suggestion = None
					day.duration_matrix = None
					day.distance_matrix = None
					day.warnings = []
		elif can_reuse_legs:
			apply_timing_check(day, start_index=keep_before or 0)
		else:
			day.legs = []
			day.suggestion = None
			day.duration_matrix = None
			day.distance_matrix = None
			day.warnings = []

		for act in day.activities:
			recheck_meal_slot(act)

	if mark_handled and edit_id and handled_edit_ids is not None:
		handled_edit_ids.add(edit_id)

	summary = (
		applied_labels[0]
		if len(applied_labels) == 1
		else f"Đã áp dụng {len(applied_labels)} thay đổi"
	)
	return EditApplyResult(
		ok=True,
		itinerary=working,
		touched_days=sorted(touched_days),
		summary=summary,
		routing_failed=routing_failed,
	)


def apply_edit_payload(
	itinerary: Itinerary,
	request: TripRequest,
	payload: dict,
	*,
	catalog: Sequence[Place] = (),
	search_fn: SearchFn | None = None,
	replan_fn: ReplanFn | None = None,
	routing_factory: Callable[[], RoutingService | None] | None = None,
	handled_edit_ids: set[str] | None = None,
	mark_applied: bool = True,
) -> EditApplyResult:
	"""Idempotent apply wrapper for an edit_trip chat payload."""
	if not isinstance(payload, dict) or payload.get("type") != "edit_trip":
		return EditApplyResult(ok=False, skipped=True)
	if payload.get("applied") or payload.get("status") not in (None, "pending"):
		return EditApplyResult(ok=False, skipped=True)
	edit_id = str(payload.get("edit_id") or "").strip() or None
	if edit_id and handled_edit_ids is not None and edit_id in handled_edit_ids:
		return EditApplyResult(ok=False, skipped=True)
	ops = payload.get("ops")
	if not isinstance(ops, list) or not ops:
		return EditApplyResult(ok=False, error="Không có thay đổi nào để áp dụng.")

	result = apply_edit_ops(
		itinerary,
		request,
		ops,
		catalog=catalog,
		search_fn=search_fn,
		replan_fn=replan_fn,
		routing_factory=routing_factory,
		handled_edit_ids=handled_edit_ids,
		edit_id=edit_id,
		mark_handled=mark_applied,
	)
	if result.ok and mark_applied:
		payload["applied"] = True
		payload["status"] = "applied"
	return result
