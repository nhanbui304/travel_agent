from collections.abc import Sequence

import httpx

from travel_agent.models.travel_preferences import Transport

# api.openrouteservice.org was shut down in Nov 2026 (HTTP 410); HeiGIT moved ORS to
# api.heigit.org. Existing keys and auth work unchanged.
ORS_GEOCODE_URL = "https://api.heigit.org/pelias/v1/search"
ORS_MATRIX_URL = "https://api.heigit.org/openrouteservice/v2/matrix/{profile}"
ORS_DIRECTIONS_URL = "https://api.heigit.org/openrouteservice/v2/directions/{profile}/geojson"
# Pelias happily returns a same-named place at the other end of the country with
# confidence 1.0 (e.g. "Chùa Trấn Quốc, Hà Nội" -> a temple in Sóc Trăng), so searches
# are limited to a circle around the destination.
SEARCH_RADIUS_KM = 40
REQUEST_TIMEOUT = 10.0
MIN_GEOCODE_CONFIDENCE = 0.6

_REJECTED_LAYERS = frozenset({
	"locality",
	"localadmin",
	"county",
	"macrocounty",
	"region",
	"macroregion",
	"country",
	"borough",
})
_ABORT_STATUS_CODES = frozenset({401, 403, 429})

_PROFILES: dict[str, str] = {
	"motorbike": "driving-car",
	"car": "driving-car",
	"walk": "foot-walking",
}

_geocode_cache: dict[tuple[str, str], tuple[float, float] | None] = {}
_center_cache: dict[str, tuple[float, float] | None] = {}


def clear_geocode_cache() -> None:
	"""Clear the module-level geocode cache (useful in tests)."""
	_geocode_cache.clear()
	_center_cache.clear()


class RoutingService:
	def __init__(self, api_key: str):
		self.api_key = (api_key or "").strip()
		self._disabled = False

	def geocode(self, location: str, destination: str) -> tuple[float, float] | None:
		"""Resolve a place to (lat, lon) via OpenRouteService, cached per (location, destination)."""
		loc = location.strip()
		dest = destination.strip()
		if self._disabled or not self.api_key or not loc:
			return None

		cache_key = (loc, dest)
		if cache_key in _geocode_cache:
			return _geocode_cache[cache_key]

		text = f"{loc}, {dest}" if dest else loc
		params = {
			"api_key": self.api_key,
			"text": text,
			"boundary.country": "VN",
			"size": 1,
		}
		center = self._destination_center(dest) if dest else None
		if self._disabled:
			return None
		# Without a circle, a country-wide hit may be a same-named place far away; only
		# remember it when the destination truly has no center (not after a transient error).
		cacheable = not dest or center is not None or dest in _center_cache
		if center is not None:
			params["boundary.circle.lat"] = center[0]
			params["boundary.circle.lon"] = center[1]
			params["boundary.circle.radius"] = SEARCH_RADIUS_KM
		try:
			response = httpx.get(ORS_GEOCODE_URL, params=params, timeout=REQUEST_TIMEOUT)
			response.raise_for_status()
			data = response.json()
			features = data.get("features") if isinstance(data, dict) else None
			if not isinstance(features, list) or not features:
				if cacheable:
					_geocode_cache[cache_key] = None
				return None
			feature = features[0]
			if _is_coarse_or_low_confidence(feature):
				if cacheable:
					_geocode_cache[cache_key] = None
				return None
			coords = feature["geometry"]["coordinates"]
			if not isinstance(coords, list) or len(coords) < 2:
				return None
			result = (float(coords[1]), float(coords[0]))
			if cacheable:
				_geocode_cache[cache_key] = result
			return result
		except httpx.TimeoutException:
			self._disabled = True
			return None
		except httpx.HTTPStatusError as exc:
			if exc.response is not None and exc.response.status_code in _ABORT_STATUS_CODES:
				self._disabled = True
			return None
		except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
			return None

	def _destination_center(self, destination: str) -> tuple[float, float] | None:
		"""Rough (lat, lon) of the destination itself; city-level results are fine here."""
		if destination in _center_cache:
			return _center_cache[destination]
		try:
			response = httpx.get(
				ORS_GEOCODE_URL,
				params={
					"api_key": self.api_key,
					"text": destination,
					"boundary.country": "VN",
					"size": 1,
				},
				timeout=REQUEST_TIMEOUT,
			)
			response.raise_for_status()
			features = response.json().get("features")
		except httpx.TimeoutException:
			self._disabled = True
			return None
		except httpx.HTTPStatusError as exc:
			if exc.response is not None and exc.response.status_code in _ABORT_STATUS_CODES:
				self._disabled = True
			return None
		except (httpx.HTTPError, ValueError, AttributeError):
			# Transient or malformed: do not cache, try again on the next lookup.
			return None
		if not isinstance(features, list) or not features:
			# A real "not found" (e.g. a destination outside VN): search without a circle.
			_center_cache[destination] = None
			return None
		try:
			coords = features[0]["geometry"]["coordinates"]
			center = (float(coords[1]), float(coords[0]))
		except (KeyError, IndexError, TypeError, ValueError):
			return None
		_center_cache[destination] = center
		return center

	def directions(
		self,
		coords: Sequence[tuple[float, float]],
		transport: Transport = "motorbike",
	) -> list[list[float]] | None:
		"""Road geometry ([[lon, lat], ...]) through (lat, lon) points in order, or None."""
		if self._disabled or not self.api_key or len(coords) < 2:
			return None
		profile = _PROFILES.get(transport, "driving-car")
		try:
			response = httpx.post(
				ORS_DIRECTIONS_URL.format(profile=profile),
				headers={"Authorization": self.api_key},
				json={"coordinates": [[lon, lat] for lat, lon in coords]},
				timeout=REQUEST_TIMEOUT,
			)
			response.raise_for_status()
			data = response.json()
			line = data["features"][0]["geometry"]["coordinates"]
			if not _valid_line(line):
				return None
			return [[float(c[0]), float(c[1])] for c in line]
		except httpx.TimeoutException:
			self._disabled = True
			return None
		except httpx.HTTPStatusError as exc:
			if exc.response is not None and exc.response.status_code in _ABORT_STATUS_CODES:
				self._disabled = True
			return None
		except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
			return None

	def matrix(
		self,
		coords: Sequence[tuple[float, float]],
		transport: Transport = "motorbike",
	) -> tuple[list[list[float | None]], list[list[float | None]]] | None:
		"""Fetch (durations_seconds, distances_meters) matrices for a sequence of (lat, lon) points."""
		if self._disabled or not self.api_key or len(coords) < 2:
			return None

		profile = _PROFILES.get(transport, "driving-car")
		locations = [[lon, lat] for lat, lon in coords]
		try:
			response = httpx.post(
				ORS_MATRIX_URL.format(profile=profile),
				headers={"Authorization": self.api_key},
				json={
					"locations": locations,
					"metrics": ["duration", "distance"],
				},
				timeout=REQUEST_TIMEOUT,
			)
			response.raise_for_status()
			data = response.json()
			if not isinstance(data, dict):
				return None
			durations = data.get("durations")
			distances = data.get("distances")
			expected = len(coords)
			if not _is_square_matrix(durations, expected) or not _is_square_matrix(distances, expected):
				return None
			return durations, distances
		except httpx.TimeoutException:
			self._disabled = True
			return None
		except httpx.HTTPStatusError as exc:
			if exc.response is not None and exc.response.status_code in _ABORT_STATUS_CODES:
				self._disabled = True
			return None
		except (httpx.HTTPError, ValueError, KeyError, TypeError):
			return None


def _valid_line(coords: object) -> bool:
	return (
		isinstance(coords, list)
		and len(coords) >= 2
		and all(isinstance(c, list) and len(c) >= 2 for c in coords)
	)


def _is_coarse_or_low_confidence(feature: object) -> bool:
	props = feature.get("properties") if isinstance(feature, dict) else None
	if not isinstance(props, dict):
		return False
	layer = str(props.get("layer") or "").strip().lower()
	if layer in _REJECTED_LAYERS:
		return True
	confidence = props.get("confidence")
	if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
		return confidence < MIN_GEOCODE_CONFIDENCE
	return False


def _is_square_matrix(matrix: object, size: int) -> bool:
	if not isinstance(matrix, list) or len(matrix) != size:
		return False
	return all(isinstance(row, list) and len(row) == size for row in matrix)
