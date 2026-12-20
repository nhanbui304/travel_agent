"""Fetch real places with coordinates from Google Maps via SerpAPI."""

import logging
import math

from serpapi import GoogleSearch

from travel_agent.models.place import Place

logger = logging.getLogger(__name__)


class MapsSearchService:
	def __init__(self, api_key: str):
		self.api_key = api_key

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
		params = {
			"engine": "google_maps",
			"type": "search",
			"q": query,
			"hl": "vi",
			"gl": "vn",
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
			logger.warning("MapsSearchService.search_places returned error response")
			if raise_on_error:
				raise RuntimeError("Google Maps search error")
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
	) -> Place | None:
		"""Find one named place in the city; reject results far from ``near``."""
		for place in self.search_places(f"{name}, {city}", city, category):
			if near is None or haversine_km(near, (place.lat, place.lon)) <= max_km:
				return place
		return None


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


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
	lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
	h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
	return 2 * 6371.0 * math.asin(math.sqrt(h))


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
