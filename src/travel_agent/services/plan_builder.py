from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import time
import math
import re

from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	ItineraryOption,
)
from travel_agent.models.llm_schemas import (
	PlanDraft,
	PlannedActivity,
	PlannedDay,
	ResearchFindings,
)
from travel_agent.models.place import Place, merge_meals, normalize_name
from travel_agent.models.travel_preferences import PACE_STOPS, TravelPreferences
from travel_agent.prompts.planner_prompts import (
	CANDIDATE_CATEGORIES,
	MAX_CANDIDATES_PER_CATEGORY,
)
from travel_agent.services.maps_search_service import haversine_km
from travel_agent.services.opening_hours import night_start

FAR_KM = 15
MAX_OPTION_KM = 60
# As far as a famous sight may be planned without being asked for, where there is too little near the middle.
MAX_TRIP_KM = 40
ZONE_LINK_KM = 3.0
MAX_OPTIONS = 8
# From one stop of the evening to the next, and the latest start of one.
EVENING_STEP_MINUTES = 90
LAST_EVENING_START = 22 * 60
# Nobody eats again this soon.
FOOD_GAP_MINUTES = 120
# As far as a sight may be from the stops around it, to take the place of another stop.
NEARBY_KM = 5
_ZONE_TITLE_PREFIX_RE = re.compile(r"^\s*khu\s+[a-zA-Z]\s*[-–—:]\s*", re.IGNORECASE)


def clean_day_title(title: str) -> str:
	"""Strip internal leading zone label such as 'Khu A - ' from day titles."""
	raw = (title or "").strip()
	if not raw:
		return ""
	cleaned = _ZONE_TITLE_PREFIX_RE.sub("", raw).strip()
	return cleaned or raw

_MEAL_LABELS = {
	"breakfast": "sáng",
	"lunch": "trưa",
	"dinner": "tối",
}
_MEAL_KINDS = ("breakfast", "lunch", "dinner")
_MEAL_TITLES = {
	"breakfast": "Ăn sáng",
	"lunch": "Ăn trưa",
	"dinner": "Ăn tối",
}
_TIME_RE = re.compile(r"^\s*(\d{1,2})[:hH](\d{2})(?::(\d{2}))?\s*$")


@dataclass
class Candidate:
	ref: str
	name: str
	kind: str
	place: Place | None = None
	meals: list[str] = field(default_factory=list)
	dish: str = ""
	why: str = ""
	source_url: str = ""
	mentions: int = 0
	zone: str = ""
	distance_km: float | None = None

	@property
	def rating(self) -> float | None:
		return self.place.rating if self.place is not None else None

	@property
	def reviews(self) -> int | None:
		return self.place.reviews if self.place is not None else None


def _zone_label(index: int) -> str:
	if index < 26:
		return chr(ord("A") + index)
	return f"Z{index - 25}"


def _format_km(km: float) -> str:
	return f"{km:.1f}".replace(".", ",")


def _format_approx_km(km: float) -> str:
	if km >= 1.0:
		return f"~{round(km)} km"
	return f"~{_format_km(km)} km"


def _median_center(candidates: list[Candidate]) -> tuple[float, float] | None:
	placed = [cand.place for cand in candidates if cand.place is not None]
	if not placed:
		return None
	lats = sorted(p.lat for p in placed)
	lons = sorted(p.lon for p in placed)
	return (lats[len(lats) // 2], lons[len(lons) // 2])


def _is_named_in_request(name: str, request_text: str) -> bool:
	target = normalize_name(name)
	req_norm = normalize_name(request_text)
	if not target or len(target) < 3 or not req_norm:
		return False
	return f" {target} " in f" {req_norm} "


def _ensure_distances(candidates: list[Candidate]) -> list[Candidate]:
	center = _median_center(candidates)
	if center is None:
		return list(candidates)
	result: list[Candidate] = []
	for cand in candidates:
		if cand.place is not None and cand.distance_km is None:
			dist = round(haversine_km(center, (cand.place.lat, cand.place.lon)), 1)
			result.append(replace(cand, distance_km=dist))
		else:
			result.append(cand)
	return result


def assign_zones(
	candidates: list[Candidate],
	num_days: int = 3,
	*,
	link_km: float = ZONE_LINK_KM,
	keep_distance: bool = False,
) -> list[Candidate]:
	"""Deterministically cluster placed candidates into distance-based zones."""
	if not candidates:
		return []
	center = _median_center(candidates)
	if center is None:
		return [replace(cand, zone="") for cand in candidates]

	updated = [
		replace(
			cand,
			zone="",
			distance_km=(
				cand.distance_km
				if keep_distance and cand.distance_km is not None
				else (
					round(haversine_km(center, (cand.place.lat, cand.place.lon)), 1)
					if cand.place is not None
					else None
				)
			),
		)
		for cand in candidates
	]

	placed_indices = [i for i, cand in enumerate(updated) if cand.place is not None]
	if not placed_indices:
		return updated

	dist_cache: dict[tuple[int, int], float] = {}
	for pos_a, idx_a in enumerate(placed_indices):
		pa = updated[idx_a].place
		for idx_b in placed_indices[pos_a + 1 :]:
			pb = updated[idx_b].place
			d = haversine_km((pa.lat, pa.lon), (pb.lat, pb.lon))
			dist_cache[(idx_a, idx_b)] = d
			dist_cache[(idx_b, idx_a)] = d

	max_zones = max(1, num_days + 2)
	clusters: list[list[int]] = [[idx] for idx in placed_indices]

	def _cluster_key(cluster: list[int]) -> tuple[tuple[str, str], ...]:
		return tuple(sorted((updated[i].ref, updated[i].name) for i in cluster))

	while len(clusters) > 1:
		best_pair: tuple[int, int] | None = None
		best_dist = float("inf")
		best_tie: tuple = ()
		for a in range(len(clusters)):
			for b in range(a + 1, len(clusters)):
				pair_dist = min(dist_cache[(i, j)] for i in clusters[a] for j in clusters[b])
				tie = (_cluster_key(clusters[a]), _cluster_key(clusters[b]))
				if pair_dist < best_dist or (pair_dist == best_dist and tie < best_tie):
					best_dist = pair_dist
					best_pair = (a, b)
					best_tie = tie
		if best_pair is None:
			break
		if best_dist > link_km and len(clusters) <= max_zones:
			break
		a, b = best_pair
		clusters[a] = clusters[a] + clusters[b]
		del clusters[b]

	def _zone_sort_key(cluster: list[int]) -> tuple[float, float, float, str]:
		dists = [updated[i].distance_km or 0.0 for i in cluster]
		lats = [updated[i].place.lat for i in cluster]
		lons = [updated[i].place.lon for i in cluster]
		first_ref = min(updated[i].ref for i in cluster)
		return (
			sum(dists) / len(dists),
			sum(lats) / len(lats),
			sum(lons) / len(lons),
			first_ref,
		)

	clusters.sort(key=_zone_sort_key)
	for zone_idx, cluster in enumerate(clusters):
		label = _zone_label(zone_idx)
		for idx in cluster:
			updated[idx] = replace(updated[idx], zone=label)
	return updated


def split_candidates_by_distance(
	candidates: list[Candidate],
	request_text: str = "",
	far_km: float = FAR_KM,
	max_option_km: float = MAX_OPTION_KM,
) -> tuple[list[Candidate], list[Candidate]]:
	"""Separate far candidates (> far_km) unless named in request_text; drop > max_option_km."""
	with_dist = _ensure_distances(candidates)
	schedulable: list[Candidate] = []
	far: list[Candidate] = []
	for cand in with_dist:
		if cand.distance_km is not None and cand.distance_km > max_option_km:
			continue
		is_far = cand.distance_km is not None and cand.distance_km > far_km
		if is_far and not _is_named_in_request(cand.name, request_text):
			far.append(cand)
		else:
			schedulable.append(cand)
	return schedulable, far


def famous_far_sights(schedulable: list[Candidate], far: list[Candidate], famous: Collection[str], enough: int) -> list[Candidate]:
	"""The famous sights out of town that a trip needs, as in Quảng Trị. None where there are enough good ones near.

	famous has the names as normalize_name gives them.
	"""

	def is_famous(cand: Candidate) -> bool:
		return cand.place is not None and bool({normalize_name(cand.name), normalize_name(cand.place.name)} & set(famous))

	near = [cand for cand in schedulable if cand.kind == "sight" and (is_famous(cand) or cand.rating is not None)]
	if len(near) >= enough:
		return []
	return [cand for cand in far if cand.kind == "sight" and cand.distance_km <= MAX_TRIP_KM and is_famous(cand)]


def format_zones(candidates: list[Candidate], max_names: int = 4) -> str:
	grouped: dict[str, list[Candidate]] = {}
	for cand in candidates:
		if not cand.zone:
			continue
		grouped.setdefault(cand.zone, []).append(cand)
	if not grouped:
		return ""
	lines: list[str] = []
	for zone in sorted(grouped.keys(), key=lambda z: (len(z), z)):
		members = sorted(grouped[zone], key=_cand_rank)
		names = [m.name for m in members[:max_names]]
		dists = [m.distance_km for m in members if m.distance_km is not None]
		if dists:
			avg_km = sum(dists) / len(dists)
			lines.append(f"khu {zone}: {', '.join(names)} — cách trung tâm {_format_approx_km(avg_km)}")
		else:
			lines.append(f"khu {zone}: {', '.join(names)}")
	return "\n".join(lines)


def _option_sort_key(cand: Candidate) -> tuple[float, int, str]:
	return (
		-(cand.rating if cand.rating is not None else -1.0),
		-(cand.reviews or 0),
		cand.name,
	)


def build_options(
	itinerary: Itinerary,
	candidates: list[Candidate],
	max_options: int = MAX_OPTIONS,
) -> list[ItineraryOption]:
	"""Pick up to max_options unscheduled far places plus top unused sights/cafés."""
	with_dist = _ensure_distances(candidates)
	used_ids: set[str] = set()
	used_names: set[str] = set()
	for day in itinerary.days:
		for act in day.activities:
			if act.place_id:
				used_ids.add(act.place_id)
			if act.location:
				norm_loc = normalize_name(act.location)
				if norm_loc:
					used_names.add(norm_loc)
			elif act.title:
				norm_title = normalize_name(act.title)
				if norm_title:
					used_names.add(norm_title)

	def _is_duplicate(cand: Candidate) -> bool:
		if cand.place is not None and cand.place.key in used_ids:
			return True
		norm = normalize_name(cand.name)
		return bool(norm and norm in used_names)

	def _mark_used(cand: Candidate) -> None:
		if cand.place is not None:
			used_ids.add(cand.place.key)
		norm = normalize_name(cand.name)
		if norm:
			used_names.add(norm)

	far_pool = [
		cand
		for cand in with_dist
		if cand.distance_km is not None and FAR_KM < cand.distance_km <= MAX_OPTION_KM
	]
	far_pool.sort(key=_option_sort_key)

	nearby_pool = [
		cand
		for cand in with_dist
		if (cand.distance_km is None or cand.distance_km <= FAR_KM)
		and (
			cand.kind in ("sight", "cafe")
			or (cand.place is not None and cand.place.category in ("sight", "cafe"))
		)
	]
	nearby_pool.sort(key=_option_sort_key)

	options: list[ItineraryOption] = []
	for cand in (*far_pool, *nearby_pool):
		if len(options) >= max_options:
			break
		if _is_duplicate(cand):
			continue
		_mark_used(cand)
		place = cand.place
		options.append(
			ItineraryOption(
				name=cand.name,
				place_id=place.place_id or None if place is not None else None,
				lat=place.lat if place is not None else None,
				lon=place.lon if place is not None else None,
				rating=place.rating if place is not None else None,
				reviews=place.reviews if place is not None else None,
				thumbnail=place.thumbnail if place is not None else None,
				category=place.category if place is not None else cand.kind,
				distance_km=cand.distance_km,
			)
		)
	return options


def _place_sort_key(place: Place) -> tuple[int, float, int]:
	return (
		-place.mentions,
		-(place.rating if place.rating is not None else -1.0),
		-(place.reviews or 0),
	)


def _cand_rank(cand: Candidate) -> tuple[int, float, int]:
	return (
		-cand.mentions,
		-(cand.rating if cand.rating is not None else -1.0),
		-(cand.reviews or 0),
	)


def build_candidates(
	catalog: list[Place],
	findings: ResearchFindings,
	resolved: dict[str, Place],
) -> list[Candidate]:
	candidates: list[Candidate] = []
	used_places: set[str] = set()

	for rp in findings.places:
		name = rp.name.strip()
		if not name:
			continue
		place = resolved.get(rp.name) or resolved.get(name)
		if place is not None:
			if place.key in used_places:
				continue
			used_places.add(place.key)
		candidates.append(
			Candidate(
				ref=f"P{len(candidates) + 1}",
				name=name,
				kind=rp.kind,
				place=place,
				meals=merge_meals(rp.meals, place.meals if place is not None else ()),
				dish=rp.dish.strip(),
				why=rp.why.strip(),
				source_url=rp.source_url.strip(),
				mentions=place.mentions if place is not None else 0,
			)
		)

	categories = list(CANDIDATE_CATEGORIES)
	for place in catalog:
		if place.category not in categories:
			categories.append(place.category)

	for category in categories:
		cat_places = [
			place
			for place in catalog
			if place.category == category and place.key not in used_places
		]
		cat_places.sort(key=_place_sort_key)
		for place in cat_places[:MAX_CANDIDATES_PER_CATEGORY]:
			if place.key in used_places:
				continue
			used_places.add(place.key)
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

	return candidates


def format_candidates(candidates: list[Candidate]) -> str:
	lines: list[str] = []
	for cand in candidates:
		parts = [cand.ref, cand.name, cand.kind]
		if cand.zone:
			parts.append(f"khu {cand.zone}")
		if cand.distance_km is not None:
			parts.append(f"cách trung tâm {_format_km(cand.distance_km)} km")
		if cand.rating is not None:
			if cand.reviews is not None:
				reviews_label = (
					f"{cand.reviews / 1000:.1f}".rstrip("0").rstrip(".") + "k"
					if cand.reviews >= 1000
					else str(cand.reviews)
				)
				parts.append(f"★ {cand.rating:.1f} ({reviews_label})")
			else:
				parts.append(f"★ {cand.rating:.1f}")
		if cand.mentions > 0:
			parts.append(f"nhắc {cand.mentions}")
		if cand.meals:
			labels = [_MEAL_LABELS.get(meal, meal) for meal in cand.meals]
			parts.append(f"bữa: {', '.join(labels)}")
		if cand.dish:
			parts.append(f"món: {cand.dish}")
		if cand.why:
			parts.append(cand.why)
		lines.append(" | ".join(parts))
	return "\n".join(lines)


def _parse_draft_time(value: str | None) -> time | None:
	if not value:
		return None
	match = _TIME_RE.match(value)
	if not match:
		return None
	hour = int(match.group(1))
	minute = int(match.group(2))
	second = int(match.group(3) or 0)
	if hour > 23 or minute > 59 or second > 59:
		return None
	return time(hour=hour, minute=minute)


def draft_problems(
	draft: PlanDraft, num_days: int, preferences: TravelPreferences | None = None
) -> str | None:
	"""preferences: allows an empty day when the flights leave no time for it."""
	day_numbers = [day.day for day in draft.days]
	expected = list(range(1, num_days + 1))
	if sorted(day_numbers) != expected:
		return f"Cần đúng {num_days} ngày đánh số từ 1 đến {num_days}, nhưng nhận được {day_numbers}."
	for day in draft.days:
		if not day.activities and (preferences is None or preferences.has_time(day.day)):
			return f"Ngày {day.day} chưa có hoạt động nào."
	return None


def _collect_used_refs(days: list[PlannedDay]) -> set[str]:
	return {
		act.place_ref
		for day in days
		for act in day.activities
		if act.place_ref is not None
	}


def _too_early(meal: str, name: str | None) -> bool:
	return meal in ("breakfast", "lunch") and night_start(name) is not None


def _tagged(candidates: list[Candidate], meal: str, used_refs: set[str]) -> list[Candidate]:
	return [
		cand
		for cand in candidates
		if cand.ref not in used_refs and meal in cand.meals and not _too_early(meal, cand.name)
	]


def meal_candidates(candidates: list[Candidate], meal: str, used_refs: set[str]) -> list[Candidate]:
	"""The restaurants known for this meal, or those that nothing is known about when there are none."""
	return _tagged(candidates, meal, used_refs) or [
		cand
		for cand in candidates
		if cand.ref not in used_refs and cand.kind == "food" and not cand.meals and not _too_early(meal, cand.name)
	]


def _best_tagged(candidates: list[Candidate], meal: str, used_refs: set[str]) -> Candidate | None:
	return min(_tagged(candidates, meal, used_refs), key=_cand_rank, default=None)


def _best_meal_candidate(
	candidates: list[Candidate], meal: str, used_refs: set[str]
) -> Candidate | None:
	return min(meal_candidates(candidates, meal, used_refs), key=_cand_rank, default=None)


def meal_title(meal: str, cand: Candidate) -> str:
	prefix = _MEAL_TITLES[meal]
	if cand.dish:
		return f"{prefix} {cand.dish}"
	return f"{prefix} tại {cand.name}"


def _nearby_sight(candidates: list[Candidate], used_refs: set[str], around: list[Place]) -> Candidate | None:
	"""The nearest sight that is still free. None when all are too far from these places."""
	def far(cand: Candidate) -> float:
		return min(
			(haversine_km((cand.place.lat, cand.place.lon), (place.lat, place.lon)) for place in around), default=math.inf
		)

	free = [
		cand
		for cand in candidates
		if cand.kind == "sight" and cand.place and cand.ref not in used_refs and night_start(cand.name) is None
	]
	best = min(free, key=far, default=None)
	return best if best is not None and far(best) <= NEARBY_KM else None


def _space_out_food(day: PlannedDay, candidates: list[Candidate], by_ref: dict[str, Candidate], used_refs: set[str]) -> None:
	"""A restaurant right before or after a meal gives way to a sight nearby, or is left out."""
	def minute(act: PlannedActivity) -> int | None:
		parsed = _parse_draft_time(act.time)
		return parsed.hour * 60 + parsed.minute if parsed else None

	eaten = [minute(act) for act in day.activities if act.kind in _MEAL_KINDS and minute(act) is not None]
	kept: list[PlannedActivity] = []
	for index, act in enumerate(day.activities):
		cand = by_ref.get(act.place_ref) if act.place_ref else None
		at = minute(act)
		if act.kind != "visit" or cand is None or cand.kind != "food" or at is None or night_start(cand.name) is not None:
			kept.append(act)
			continue
		if all(abs(at - other) >= FOOD_GAP_MINUTES for other in eaten):
			eaten.append(at)
			kept.append(act)
			continue
		beside = [*kept[-1:], *day.activities[index + 1 : index + 2]]
		around = [by_ref[other.place_ref].place for other in beside if other.place_ref]
		sight = _nearby_sight(candidates, used_refs, [place for place in around if place])
		if sight is None:
			continue
		used_refs.add(sight.ref)
		act.place_ref, act.place_name, act.title = sight.ref, None, f"Tham quan {sight.name}"
		act.dish = act.price_min = act.price_max = None
		kept.append(act)
	day.activities = kept


def _wait_for_evening(day: PlannedDay, by_ref: dict[str, Candidate], day_end: int) -> None:
	def start(act: PlannedActivity) -> int:
		parsed = _parse_draft_time(act.time)
		return parsed.hour * 60 + parsed.minute if parsed else -1

	early: dict[int, int] = {}
	for act in day.activities:
		name = by_ref[act.place_ref].name if act.place_ref else act.place_name
		opens = night_start(name) if act.kind == "visit" else None
		if opens is not None and start(act) < opens:
			early[id(act)] = opens
	free = max((start(act) + EVENING_STEP_MINUTES for act in day.activities if id(act) not in early), default=0)
	kept = []
	for act in day.activities:
		if id(act) in early:
			begins = max(free, early[id(act)])
			if begins > min(LAST_EVENING_START, day_end - 1):
				continue
			act.time = f"{begins // 60:02d}:{begins % 60:02d}"
			free = begins + EVENING_STEP_MINUTES
		kept.append(act)
	day.activities = kept


def fix_draft(
	draft: PlanDraft,
	candidates: list[Candidate],
	preferences: TravelPreferences,
) -> PlanDraft:
	by_ref = {cand.ref: cand for cand in candidates}
	meal_time_map = {
		"breakfast": preferences.breakfast_time.strftime("%H:%M"),
		"lunch": preferences.lunch_time.strftime("%H:%M"),
		"dinner": preferences.dinner_time.strftime("%H:%M"),
	}
	max_visits = PACE_STOPS[preferences.pace][1]

	# Deep copy and sort by day number so input draft is never mutated and dedupe respects day order.
	days = [
		PlannedDay(
			day=day.day,
			title=day.title,
			activities=[act.model_copy() for act in day.activities],
		)
		for day in sorted(draft.days, key=lambda d: d.day)
	]

	# 1. Clear unknown refs while keeping place_name (or None) and title.
	for day in days:
		for act in day.activities:
			if act.place_ref is not None and act.place_ref not in by_ref:
				act.place_ref = None
				act.place_name = act.place_name or None

	def in_time(day: PlannedDay, clock: str) -> bool:
		if not preferences.has_time(day.day):
			return False
		start, end = preferences.day_window(day.day)
		parsed = _parse_draft_time(clock)
		return parsed is None or start <= parsed.hour * 60 + parsed.minute < end

	# 2. Exactly one breakfast, lunch, dinner per day at user meal times, where the flights leave time for it.
	for day in days:
		day.activities = [
			act for act in day.activities if in_time(day, meal_time_map.get(act.kind, act.time))
		]
	used_refs = _collect_used_refs(days)
	for day in days:
		seen_meals: set[str] = set()
		kept: list[PlannedActivity] = []
		for act in day.activities:
			if act.kind in _MEAL_KINDS:
				if act.kind in seen_meals:
					continue
				seen_meals.add(act.kind)
				act.time = meal_time_map[act.kind]
			kept.append(act)
		for meal in _MEAL_KINDS:
			if meal in seen_meals or not in_time(day, meal_time_map[meal]):
				continue
			cand = _best_meal_candidate(candidates, meal, used_refs)
			if cand is not None:
				used_refs.add(cand.ref)
				kept.append(
					PlannedActivity(
						time=meal_time_map[meal],
						kind=meal,
						title=meal_title(meal, cand),
						place_ref=cand.ref,
						dish=cand.dish or None,
					)
				)
			else:
				kept.append(
					PlannedActivity(
						time=meal_time_map[meal],
						kind=meal,
						title=_MEAL_TITLES[meal],
					)
				)
		day.activities = kept

	# 3. Breakfast must use a candidate tagged breakfast whenever an unused one exists.
	used_refs = _collect_used_refs(days)
	for day in days:
		for act in day.activities:
			if act.kind != "breakfast":
				continue
			current = by_ref.get(act.place_ref) if act.place_ref else None
			if current is not None and "breakfast" in current.meals:
				continue
			best = _best_tagged(candidates, "breakfast", used_refs)
			if best is not None:
				act.place_ref = best.ref
				act.place_name = None
				act.title = meal_title("breakfast", best)
				act.dish = best.dish or None
				act.price_min = None
				act.price_max = None
				used_refs = _collect_used_refs(days)

	# 4. Dedupe place_ref across the trip (keep first; drop later visits; swap later meals).
	seen_refs: set[str] = set()
	all_used_refs = _collect_used_refs(days)
	for day in days:
		kept = []
		for act in day.activities:
			ref = act.place_ref
			if ref is None:
				kept.append(act)
				continue
			if ref not in seen_refs and not _too_early(act.kind, by_ref[ref].name):
				seen_refs.add(ref)
				kept.append(act)
				continue
			if act.kind == "visit":
				continue
			replacement = _best_meal_candidate(candidates, act.kind, all_used_refs | seen_refs)
			if replacement is not None:
				act.place_ref = replacement.ref
				act.place_name = None
				act.title = meal_title(act.kind, replacement)
				act.dish = replacement.dish or None
				act.price_min = None
				act.price_max = None
				seen_refs.add(replacement.ref)
				all_used_refs.add(replacement.ref)
			else:
				act.place_ref = None
				act.place_name = None
				act.dish = None
				act.price_min = None
				act.price_max = None
				act.title = _MEAL_TITLES[act.kind]
			kept.append(act)
		day.activities = kept

	# 5. Cap visits per day at PACE_STOPS[pace][1], dropping from the end.
	for day in days:
		visit_count = 0
		kept = []
		for act in day.activities:
			if act.kind == "visit":
				if visit_count >= max_visits:
					continue
				visit_count += 1
			kept.append(act)
		day.activities = kept

	# 6. A night market waits for the evening, after dinner. Without an evening there is none.
	for day in days:
		_wait_for_evening(day, by_ref, preferences.day_window(day.day)[1])

	# 7. Normalize times and sort, keeping untimed activities after their predecessor.
	for day in days:
		keyed: list[tuple[int, int, PlannedActivity]] = []
		last_minutes = -1
		for idx, act in enumerate(day.activities):
			parsed = _parse_draft_time(act.time)
			if parsed is not None:
				act.time = parsed.strftime("%H:%M")
				last_minutes = parsed.hour * 60 + parsed.minute
			else:
				act.time = ""
			keyed.append((last_minutes, idx, act))
		keyed.sort(key=lambda item: (item[0], item[1]))
		day.activities = [item[2] for item in keyed]

	# 8. Not two restaurants in a row.
	used_refs = _collect_used_refs(days)
	for day in days:
		_space_out_food(day, candidates, by_ref, used_refs)

	return PlanDraft(days=days)


def render_raw_text(itinerary: Itinerary) -> str:
	blocks: list[str] = []
	for day in itinerary.days:
		lines = [f"### Ngày {day.day_number}: {day.title}".rstrip()]
		for act in day.activities:
			prefix = act.start_time.strftime("%H:%M") if act.start_time else "-"
			line = f"{prefix} {act.title}"
			if act.location:
				line = f"{line} | {act.location}"
			lines.append(line)
		blocks.append("\n".join(lines))
	return "\n\n".join(blocks)


def _describe(start: time | None, title: str, location: str | None) -> str:
	line = f"{start.strftime('%H:%M')} {title}" if start else title
	return f"{line.strip()} | {location}" if location else line.strip()


def refresh_texts(itinerary: Itinerary) -> None:
	"""Write the lines about each stop again, after stops got other hours or places."""
	for day in itinerary.days:
		for act in day.activities:
			act.description = _describe(act.start_time, act.title, act.location)
	itinerary.raw_text = render_raw_text(itinerary)


def draft_to_itinerary(draft: PlanDraft, candidates: list[Candidate]) -> Itinerary:
	by_ref = {cand.ref: cand for cand in candidates}
	days: list[ItineraryDay] = []
	for day in draft.days:
		activities: list[ItineraryActivity] = []
		for act in day.activities:
			cand = by_ref.get(act.place_ref) if act.place_ref else None
			start_time = _parse_draft_time(act.time)
			location = cand.name if cand is not None else (act.place_name or None)
			place = cand.place if cand is not None else None
			activities.append(
				ItineraryActivity(
					day_number=day.day,
					title=act.title,
					description=_describe(start_time, act.title, location),
					start_time=start_time,
					location=location,
					is_meal=act.kind != "visit",
					lat=place.lat if place is not None else None,
					lon=place.lon if place is not None else None,
					place_id=place.place_id or None if place is not None else None,
					rating=place.rating if place is not None else None,
					reviews=place.reviews if place is not None else None,
					thumbnail=place.thumbnail if place is not None else None,
					category=place.category if place is not None else None,
					price_min=act.price_min,
					price_max=act.price_max,
				)
			)
		days.append(
			ItineraryDay(
				day_number=day.day,
				title=clean_day_title(day.title),
				activities=activities,
			)
		)

	itinerary = Itinerary(days=days)
	itinerary.raw_text = render_raw_text(itinerary)
	return itinerary
