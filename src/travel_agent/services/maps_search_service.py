"""Fetch real places with coordinates from Google Maps via SerpAPI."""

import logging

from serpapi import GoogleSearch

from travel_agent.models.place import Place, haversine_km  # noqa: F401
from travel_agent.services.open_places import find_open_place
from travel_agent.services.usage_service import may_search

logger = logging.getLogger(__name__)


class SearchesUsedUp(RuntimeError):
	"""No SerpAPI searches are left this month."""

	def __init__(self) -> None:
		super().__init__("The SerpAPI searches of this month are used up")


class MapsSearchService:
	def __init__(self, api_key: str, country: str = "VN"):
		self.api_key = api_key
		self.country = country

	def search_places(
		self,
		query: str,
		city: str,
		category: str,
		*,
		raise_on_error: bool = False,
	) -> list[Place]:
		if not self.api_key:
			return []
		if not may_search(self.api_key):
			if raise_on_error:
				raise SearchesUsedUp
			return []
		params = {
			"engine": "google_maps",
			"type": "search",
			"q": query,
			"hl": "vi",
			"gl": self.country.lower(),
			"api_key": self.api_key,
		}
		try:
			results = GoogleSearch(params).get_dict()
		except Exception as exc:
			logger.warning("MapsSearchService.search_places failed: %s", type(exc).__name__)
			if raise_on_error:
				raise
			return []
		if isinstance(results, dict) and results.get("error"):
			reason = str(results["error"])
			if "hasn't returned any results" in reason:
				return []
			logger.warning("MapsSearchService.search_places was refused: %s", reason.replace(self.api_key, "***")[:200])
			if raise_on_error:
				raise SearchesUsedUp if "run out of searches" in reason else RuntimeError("Google Maps search error")
			return []
		items = results.get("local_results") or []
		# A query naming one specific place returns a single "place_results" object instead.
		if not items and isinstance(results.get("place_results"), dict):
			items = [results["place_results"]]
		return _parse_local_results(items, city, category)

	def lookup_place(
		self,
		name: str,
		city: str,
		category: str,
		near: tuple[float, float] | None = None,
		max_km: float = 40.0,
		*,
		google_only: bool = False,
		raise_on_error: bool = False,
	) -> Place | None:
		"""Find one named place in the city; reject results far from ``near``.

		Open data is asked first, as it is free. A place from there has no place_id and no rating.
		With google_only it is not, for when the place is to be kept.
		"""
		if not google_only and self.country == "VN" and (known := find_open_place(name, city, category, near, max_km)):
			return known
		options = {"raise_on_error": True} if raise_on_error else {}
		for place in self.search_places(f"{name}, {city}", city, category, **options):
			if near is None or haversine_km(near, (place.lat, place.lon)) <= max_km:
				return place
		return None

	def _run_serpapi(self, params: dict, *, op_name: str, raise_on_error: bool = True) -> dict:
		if not self.api_key:
			if raise_on_error:
				raise RuntimeError("Missing SerpAPI key")
			return {}
		if not may_search(self.api_key):
			if raise_on_error:
				raise SearchesUsedUp
			return {}
		full_params = {**params, "api_key": self.api_key}
		try:
			results = GoogleSearch(full_params).get_dict()
		except Exception as exc:
			logger.warning("MapsSearchService.%s failed: %s", op_name, type(exc).__name__)
			if raise_on_error:
				raise
			return {}
		if not isinstance(results, dict):
			if raise_on_error:
				raise RuntimeError(f"Invalid {op_name} response")
			return {}
		if results.get("error"):
			logger.warning("MapsSearchService.%s returned error response", op_name)
			if raise_on_error:
				raise RuntimeError(f"Google Maps {op_name} error")
			return {}
		return results

	def get_place_details(self, place_id: str = "", *, data_id: str = "") -> dict:
		"""Fetch Google Maps place details JSON via SerpAPI; raises on failure."""
		params: dict[str, str] = {
			"engine": "google_maps",
			"type": "place",
			"hl": "vi",
			"gl": self.country.lower(),
		}
		if place_id:
			params["place_id"] = place_id
		elif data_id:
			params["data_id"] = data_id
		else:
			raise ValueError("place_id or data_id is required")
		return self._run_serpapi(params, op_name="get_place_details", raise_on_error=True)

	def get_place_reviews(self, place_id: str = "", *, data_id: str = "", query: str = "") -> dict:
		"""Fetch Google Maps reviews JSON via SerpAPI, only those with the words of query; raises on failure."""
		params: dict[str, str] = {
			"engine": "google_maps_reviews",
			"hl": "vi",
		}
		if data_id:
			params["data_id"] = data_id
		elif place_id:
			params["place_id"] = place_id
		else:
			raise ValueError("place_id or data_id is required")
		if query:
			params["query"] = query
		return self._run_serpapi(params, op_name="get_place_reviews", raise_on_error=True)

	def get_place_photos(self, data_id: str) -> dict:
		"""Fetch Google Maps photos JSON via SerpAPI; raises on failure."""
		if not data_id:
			raise ValueError("data_id is required")
		params = {
			"engine": "google_maps_photos",
			"data_id": data_id,
			"hl": "vi",
		}
		return self._run_serpapi(params, op_name="get_place_photos", raise_on_error=True)


def _parse_local_results(items: list[dict], city: str, category: str) -> list[Place]:
	places: list[Place] = []
	for item in items or []:
		if not isinstance(item, dict):
			continue
		place_id = item.get("place_id")
		title = item.get("title")
		coords = item.get("gps_coordinates")
		if not place_id or not title or not isinstance(coords, dict):
			continue
		lat = coords.get("latitude")
		lon = coords.get("longitude")
		if lat is None or lon is None:
			continue
		try:
			lat_f = float(lat)
			lon_f = float(lon)
		except (TypeError, ValueError):
			continue

		rating_raw = item.get("rating")
		reviews_raw = item.get("reviews")
		rating = _to_float(rating_raw)
		reviews = _to_int(reviews_raw)
		hours = item.get("operating_hours")
		places.append(
			Place(
				place_id=str(place_id),
				name=str(title),
				category=category,
				city=city,
				lat=lat_f,
				lon=lon_f,
				address=str(item.get("address") or ""),
				rating=rating,
				reviews=reviews,
				price=str(item["price"]) if item.get("price") is not None else None,
				hours=hours if isinstance(hours, dict) else None,
				thumbnail=str(item["thumbnail"]) if item.get("thumbnail") else None,
			)
		)
	return places


def _to_float(value) -> float | None:
	if value is None:
		return None
	try:
		return float(value)
	except (TypeError, ValueError):
		return None


def _to_int(value) -> int | None:
	if value is None:
		return None
	try:
		return int(value)
	except (TypeError, ValueError):
		return None
