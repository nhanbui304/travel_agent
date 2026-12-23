"""Places to choose from when somebody asks the assistant for some, such as "tìm quán gà nướng"."""

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.place_search import load_catalog_places, search_destination_places, trip_destination_center
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.trip_edits import core_tokens, scheduled_exclusions

MAX_FOUND = 5
_SHOWN = ("place_id", "name", "category", "lat", "lon", "address", "rating", "reviews", "thumbnail")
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
	anything: bool = False,
) -> tuple[list[Place], str]:
	"""Places near the trip that are not in it yet, and why there are none.

	Known places come first. Google Maps is only asked when there are too few of them, or for another area.
	With `anything` every place of the kind will do.
	"""
	ids, names = scheduled_exclusions(itinerary) if itinerary else (set(), set())

	def new(place: Place) -> bool:
		return place.place_id not in ids and normalize_name(place.name) not in names

	catalog = load_catalog_places(store, destination)
	# "chợ" alone is no filler.
	words = set(core_tokens(query) or normalize_name(query).split())

	def named(place: Place) -> int:
		"""How many of the words its name has."""
		return len(words & set(normalize_name(place.name).split()))

	known = [
		place
		for place in catalog
		if place.category == category and new(place) and (anything or named(place) == len(words))
	]
	known.sort(key=lambda place: (named(place), _liked(place)), reverse=True)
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
