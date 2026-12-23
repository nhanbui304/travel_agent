"""Places to choose from when somebody asks the assistant for some, such as "tìm quán gà nướng"."""

import re

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.place_search import load_catalog_places, search_destination_places, trip_destination_center
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.trip_edits import core_tokens, scheduled_exclusions

MAX_FOUND = 5
_SHOWN = ("place_id", "name", "category", "lat", "lon", "address", "rating", "reviews", "thumbnail")
# Words that only say "somewhere nice", so every place of the kind will do.
_ANYWHERE = (
	"dia diem|diem den|diem|danh lam thang canh|tham quan|du lich|vui choi|choi|check in|song ao|chup hinh|chup anh"
	"|canh dep|noi tieng|nhat|hap dan|thu vi|nen|dau|nao|gi|co|noi|cho|khu"
)
_ANY_OF_KIND = {"sight": _ANYWHERE, "food": f"{_ANYWHERE}|an uong|an|mon|dac san", "cafe": f"{_ANYWHERE}|ca phe|cafe|coffee|uong"}


def _wanted(query: str, category: str, destination: str) -> set[str]:
	"""The words a place has to have in its name. None when any place of this kind will do."""
	plain = re.sub(rf"\b{re.escape(normalize_name(destination))}\b", " ", normalize_name(query))
	return set(core_tokens(re.sub(rf"\b(?:{_ANY_OF_KIND.get(category, _ANYWHERE)})\b", " ", plain)))


def _liked(place: Place) -> float:
	"""The rating, trusted less when few people gave one."""
	reviews = place.reviews or 0
	return (place.rating or 0) * reviews / (reviews + 50)


def find_places(
	query: str,
	category: str,
	destination: str,
	itinerary: Itinerary | None,
	maps: MapsSearchService | None,
	store: PlacesStore | None,
	area: str = "",
) -> tuple[list[Place], str]:
	"""Places near the trip that are not in it yet, and why there are none.

	Known places come first. Google Maps is only asked when there are too few of them, or for another area.
	"""
	ids, names = scheduled_exclusions(itinerary) if itinerary else (set(), set())

	def new(place: Place) -> bool:
		return place.place_id not in ids and normalize_name(place.name) not in names

	catalog = load_catalog_places(store, destination)
	words = _wanted(query, category, destination)
	known = [
		place
		for place in catalog
		if place.category == category and new(place) and words <= set(normalize_name(place.name).split())
	]
	known.sort(key=_liked, reverse=True)
	if area:
		known = []
	if len(known) >= MAX_FOUND:
		return known[:MAX_FOUND], ""
	result = search_destination_places(
		query,
		destination,
		maps,
		store,
		center=trip_destination_center(itinerary, catalog),
		category=category,
		area=area,
	)
	found = {place.place_id: place for place in [*filter(new, result.places), *known]}
	return list(found.values())[:MAX_FOUND], result.message


def shown_place(place: Place) -> dict:
	"""What the browser needs to show a place and add it to the trip."""
	return {field: value for field in _SHOWN if (value := getattr(place, field)) not in (None, "")}
