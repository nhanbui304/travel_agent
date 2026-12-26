"""Destination-scoped Google Maps place search with catalog upsert and session caching."""

from collections.abc import Sequence
from dataclasses import dataclass
import logging
from statistics import median

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_search_service import MapsSearchService, SearchesUsedUp, haversine_km
from travel_agent.services.open_places import famous_places
from travel_agent.services.plan_builder import MAX_OPTION_KM
from travel_agent.services.places_store import MAX_AGE_DAYS, PlacesStore

logger = logging.getLogger(__name__)

_CATEGORY_QUERIES: tuple[tuple[str, str], ...] = (
	("sight", "điểm tham quan nổi tiếng {city}"),
	("food", "quán ăn ngon nổi tiếng {city}"),
	("cafe", "quán cà phê đẹp {city}"),
)
# One search gives up to 20, some of them of another kind. Asking again brings the same ones.
_MIN_FRESH_PLACES = 10
# Farther than this is another place with the city in its name, like "Cơm gà Singapore" in TP HCM.
_MAX_SAVE_KM = 200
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


def median_coords(places: Sequence[Place]) -> tuple[float, float] | None:
	if not places:
		return None
	lats = sorted(place.lat for place in places)
	lons = sorted(place.lon for place in places)
	return (lats[len(lats) // 2], lons[len(lons) // 2])


def _in_the_area(fetched: list[Place], known: Sequence[Place] = ()) -> list[Place]:
	"""Without the places far from those already known, or from most of the others when none are."""
	center = median_coords(known or fetched)
	return [place for place in fetched if haversine_km(center, (place.lat, place.lon)) <= _MAX_SAVE_KM]


def _merge_famous(saved: Sequence[Place], famous: Sequence[Place]) -> list[Place]:
	"""Join saved places with famous ones; the saved version wins when names match."""
	seen = {normalize_name(place.name) for place in saved}
	merged = list(saved)
	for place in famous:
		name = normalize_name(place.name)
		if name and name not in seen:
			seen.add(name)
			merged.append(place)
	return merged


def fetch_category(
	store: PlacesStore | None,
	maps: MapsSearchService | None,
	city: str,
	category: str,
	known: Sequence[Place] = (),
) -> list[Place]:
	"""Search Google Maps once for a category, save what is in the area, and return the fresh batch."""
	template = dict(_CATEGORY_QUERIES).get(category)
	if not template or maps is None:
		return []

	def tried(step: str, call):
		# The catalog is a cache: if Supabase fails, still use what SerpAPI returned.
		try:
			return call()
		except Exception as exc:
			logger.warning("stock_catalog %s %s failed: %s", step, category, type(exc).__name__)
			return None

	def save(fetched: list[Place], query: str) -> list[Place]:
		store.upsert(fetched)
		store.add_mentions([place.place_id for place in fetched], "google_maps", source_url=query)
		return store.fresh_places(city, category)

	query = template.format(city=city)
	fetched = tried("search", lambda: _in_the_area(maps.search_places(query, city, category), known))
	if not fetched:
		return []
	return store and tried("save", lambda: save(fetched, query)) or fetched


def stock_catalog(
	store: PlacesStore | None,
	maps: MapsSearchService | None,
	city: str,
	enough: int = _MIN_FRESH_PLACES,
	*,
	country: str | None = None,
) -> list[Place]:
	"""The saved places of a city. Kinds with fewer than enough of them are searched on Google Maps first, and kept."""
	in_vietnam = (country or getattr(maps, "country", None) or "VN").upper() == "VN"

	def fresh(category: str) -> list[Place]:
		if store is None:
			return []
		try:
			return store.fresh_places(city, category)
		except Exception as exc:
			logger.warning("stock_catalog fresh %s failed: %s", category, type(exc).__name__)
			return []

	found: dict[str, Place] = {}
	for category, _ in _CATEGORY_QUERIES:
		places = fresh(category)
		famous = famous_places(city) if in_vietnam and category == "sight" else []
		if famous:
			places = _merge_famous(places, famous)
		if len(places) < enough and maps is not None:
			fetched = fetch_category(store, maps, city, category, list(found.values()))
			if fetched:
				places = _merge_famous(fetched, famous) if famous else fetched
		for place in places:
			found.setdefault(place.key, place)
	return list(found.values())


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
	max_age_days: int = MAX_AGE_DAYS,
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


def _saved_places(store, city: str, query: str) -> list[Place]:
	try:
		return store.search(city, query) if store is not None else []
	except Exception as exc:
		logger.warning("saved places failed: %s", type(exc).__name__)
		return []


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

	category = category or infer_search_category(q)
	scope = area or dest
	scoped_query = f"{q}, {scope}" if scope else q
	raw_places, problem = None, ""
	if maps is None or not getattr(maps, "api_key", ""):
		problem = "Chưa cấu hình tìm kiếm Google Maps lúc này."
	else:
		try:
			if isinstance(maps, MapsSearchService):
				raw_places = maps.search_places(scoped_query, dest, category, raise_on_error=True)
			else:
				raw_places = maps.search_places(scoped_query, dest, category)
		except SearchesUsedUp:
			problem = f"Tháng này đã hết lượt tìm trên Google Maps, còn trong các chỗ lưu sẵn thì chưa có “{q}”."
		except Exception as exc:
			logger.warning("search_destination_places failed: %s", type(exc).__name__)
			problem = "Không tìm được trên Google Maps lúc này, thử lại sau nhé."
	if problem:
		# Also when the searches of this month are used up: what is saved already may do.
		raw_places = _saved_places(places_store, dest, q)
		if not raw_places:
			return PlaceSearchResult(
				query=q,
				places=[],
				message=problem,
				is_error=True,
			)
		places_store = cache = None

	if center is None:
		# Nothing in the trip says where the city is, so most of the results have to.
		raw_places = _in_the_area(raw_places or [])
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
