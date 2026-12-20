from collections.abc import Sequence
from urllib.parse import urlencode

from travel_agent.models.travel_preferences import Transport

MAX_WAYPOINTS = 9
_SEARCH_BASE_URL = "https://www.google.com/maps/search/"
_DIRECTIONS_BASE_URL = "https://www.google.com/maps/dir/"


def _place_query(location: str, destination: str) -> str:
	loc = location.strip()
	dest = destination.strip()
	if loc and dest:
		return f"{loc}, {dest}"
	return loc or dest


def _travelmode(transport: Transport) -> str:
	return "walking" if transport == "walk" else "driving"


def place_url(location: str, destination: str) -> str:
	"""Build a Google Maps search URL for a single place."""
	params = urlencode({"api": "1", "query": _place_query(location, destination)})
	return f"{_SEARCH_BASE_URL}?{params}"


def day_directions_urls(
	locations: Sequence[str],
	destination: str,
	transport: Transport = "motorbike",
) -> list[str]:
	"""Build one or more Google Maps directions URLs for a day's stops."""
	stops = [
		_place_query(location, destination)
		for location in locations
		if location and location.strip()
	]
	if len(stops) < 2:
		return []

	mode = _travelmode(transport)
	urls: list[str] = []
	step = MAX_WAYPOINTS + 1
	index = 0
	while index < len(stops) - 1:
		chunk = stops[index : index + MAX_WAYPOINTS + 2]
		params: dict[str, str] = {
			"api": "1",
			"origin": chunk[0],
			"destination": chunk[-1],
		}
		if len(chunk) > 2:
			params["waypoints"] = "|".join(chunk[1:-1])
		params["travelmode"] = mode
		urls.append(f"{_DIRECTIONS_BASE_URL}?{urlencode(params)}")
		index += step

	return urls
