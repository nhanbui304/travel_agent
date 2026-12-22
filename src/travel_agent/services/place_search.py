"""Destination-scoped Google Maps place search with catalog upsert and session caching."""

from collections.abc import Sequence
from dataclasses import dataclass
import logging
from statistics import median

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_search_service import MapsSearchService, haversine_km
from travel_agent.services.plan_builder import MAX_OPTION_KM
from travel_agent.services.places_store import PlacesStore

logger = logging.getLogger(__name__)

CATALOG_CATEGORIES: tuple[str, ...] = ("food", "cafe", "sight")

_CAFE_KEYWORDS = (
	"ca phe",
	"cafe",
	"coffee",
	"tra sua",
	"tiem tra",
	"bakery",
	"tiem banh",
)
_FOOD_KEYWORDS = (
	"an ",
	"quan ",
	"nha hang",
	"hai san",
	"banh ",
	"pho",
	"bun ",
	"com ",
	"lau",
	"nuong",
	"oc ",
	"chao",
	"mi ",
	"hu tieu",
	"buffet",
	"bbq",
	"pizza",
	"sushi",
	"nem ",
	"goi ",
	"bo ",
	"ga ",
	"vit ",
	"ca ",
	"che ",
	"kem ",
)


@dataclass
class PlaceSearchResult:
	query: str
	places: list[Place]
	message: str = ""
	is_error: bool = False


def infer_search_category(query: str) -> str:
	norm = f" {normalize_name(query)} "
	if any(kw in norm for kw in _CAFE_KEYWORDS):
		return "cafe"
	if any(kw in norm for kw in _FOOD_KEYWORDS):
		return "food"
	return "sight"


def trip_destination_center(
	itinerary: Itinerary | None,
	catalog: Sequence[Place] = (),
) -> tuple[float, float] | None:
	coords: list[tuple[float, float]] = []
	if itinerary is not None:
		for day in itinerary.days:
			for act in day.activities:
				if act.lat is not None and act.lon is not None:
					coords.append((float(act.lat), float(act.lon)))
		if not coords:
			for opt in itinerary.options:
				if opt.lat is not None and opt.lon is not None:
					coords.append((float(opt.lat), float(opt.lon)))
	if not coords:
		for place in catalog:
			if place.lat is not None and place.lon is not None:
				coords.append((float(place.lat), float(place.lon)))
	if not coords:
		return None
	return (median(c[0] for c in coords), median(c[1] for c in coords))


def load_catalog_places(
	places_store: PlacesStore | None,
	destination: str,
	*,
	max_age_days: int = 30,
) -> list[Place]:
	if places_store is None or not (destination or "").strip():
		return []
	seen: set[str] = set()
	result: list[Place] = []
	for category in CATALOG_CATEGORIES:
		try:
			batch = places_store.fresh_places(destination, category, max_age_days=max_age_days)
		except Exception as exc:
			logger.warning("load_catalog_places(%s) failed: %s", category, type(exc).__name__)
			continue
		for place in batch:
			if place.place_id in seen:
				continue
			seen.add(place.place_id)
			result.append(place)
	return result


def search_destination_places(
	query: str,
	destination: str,
	maps: MapsSearchService | None,
	places_store: PlacesStore | None = None,
	*,
	center: tuple[float, float] | None = None,
	cache: dict[tuple[str, str], PlaceSearchResult] | None = None,
	max_km: float = MAX_OPTION_KM,
	category: str = "",
	area: str = "",
) -> PlaceSearchResult:
	"""Search in the area, or in the whole destination without one."""
	q = (query or "").strip()
	dest = (destination or "").strip()
	if not q:
		return PlaceSearchResult(
			query="",
			places=[],
			message="Nhập tên quán hoặc điểm tham quan để tìm.",
		)

	cache_key = (normalize_name(dest), normalize_name(q))
	if cache is not None and cache_key in cache:
		return cache[cache_key]

	if maps is None or not getattr(maps, "api_key", ""):
		return PlaceSearchResult(
			query=q,
			places=[],
			message="Chưa cấu hình tìm kiếm Google Maps lúc này.",
			is_error=True,
		)

	category = category or infer_search_category(q)
	scope = area or dest
	scoped_query = f"{q}, {scope}" if scope else q
	try:
		if isinstance(maps, MapsSearchService):
			raw_places = maps.search_places(scoped_query, dest, category, raise_on_error=True)
		else:
			raw_places = maps.search_places(scoped_query, dest, category)
	except Exception as exc:
		logger.warning("search_destination_places failed: %s", type(exc).__name__)
		return PlaceSearchResult(
			query=q,
			places=[],
			message="Không tìm được trên Google Maps lúc này, thử lại sau nhé.",
			is_error=True,
		)

	filtered: list[Place] = []
	seen: set[str] = set()
	for place in raw_places or []:
		if place.place_id in seen:
			continue
		if center is not None:
			dist = haversine_km(center, (place.lat, place.lon))
			if dist > max_km:
				continue
		seen.add(place.place_id)
		filtered.append(place)

	if filtered and places_store is not None:
		try:
			places_store.upsert(filtered)
		except Exception as exc:
			logger.warning("search_destination_places upsert failed: %s", type(exc).__name__)

	if not filtered:
		return PlaceSearchResult(
			query=q,
			places=[],
			message=f"Không tìm thấy kết quả phù hợp cho “{q}” gần {dest}." if dest else f"Không tìm thấy kết quả phù hợp cho “{q}”.",
		)

	result = PlaceSearchResult(query=q, places=filtered)
	if cache is not None:
		cache[cache_key] = result
	return result
