"""Save a place with the heart, and see which places of a city are loved."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from travel_agent.api.auth import User
from travel_agent.api.deps import get_favourites_store, get_places_store, require_user
from travel_agent.api.places import UNAVAILABLE, _find, _summary
from travel_agent.models.place import Place
from travel_agent.services.favourites_store import FavouritesStore
from travel_agent.services.places_store import PlacesStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

# With fewer people than this a number would say too much about each of them.
MIN_PEOPLE = 3
LOVED_PER_KIND = 5
# shortcut: only the most reviewed places of a city are ranked; enough until one has more than this.
CITY_PLACES = 300

Places = Annotated[PlacesStore, Depends(get_places_store)]
Favourites = Annotated[FavouritesStore, Depends(get_favourites_store)]
SignedIn = Annotated[User, Depends(require_user)]


def _try(action, *args):
	try:
		return action(*args)
	except Exception as error:
		logger.warning("favourites failed: %s", type(error).__name__)
		raise HTTPException(503, UNAVAILABLE) from error


def _with_position(place: Place) -> dict:
	return {**_summary(place), "city": place.city, "lat": place.lat, "lon": place.lon}


def _trust(place: Place) -> float:
	"""Five people saying 5,0 is less sure than a thousand saying 4,7."""
	reviews = place.reviews or 0
	return ((place.rating or 0) * reviews + 4.0 * 200) / (reviews + 200)


@router.get("/favourites")
def my_favourites(places: Places, favourites: Favourites, user: SignedIn) -> dict:
	ids = _try(favourites.mine, user.email)
	known = _try(places.get_many, ids)
	return {"places": [_with_position(known[place_id]) for place_id in ids if place_id in known]}


@router.put("/favourites/{place_id}")
def add_favourite(place_id: str, places: Places, favourites: Favourites, user: SignedIn) -> dict:
	place = _find(places, place_id)
	_try(favourites.add, user.email, place_id)
	return _with_position(place)


@router.delete("/favourites/{place_id}")
def remove_favourite(place_id: str, favourites: Favourites, user: SignedIn) -> dict:
	_try(favourites.remove, user.email, place_id)
	return {}


@router.get("/loved")
def loved_places(
	places: Places,
	favourites: Favourites,
	city: Annotated[str, Query(min_length=1, max_length=100)],
) -> dict:
	"""For everybody, signed in or not: the most loved places first, then the best rated ones."""
	known = _try(places.popular, city, CITY_PLACES)
	try:
		people = favourites.counts([place.place_id for place in known])
	except Exception as error:
		# The ratings alone are still useful.
		logger.warning("favourite counts failed: %s", type(error).__name__)
		people = {}
	loved = {place_id: count for place_id, count in people.items() if count >= MIN_PEOPLE}
	known.sort(key=lambda place: (loved.get(place.place_id, 0), _trust(place)), reverse=True)
	taken: dict[str, int] = {}
	chosen = []
	for place in known:
		taken[place.category] = taken.get(place.category, 0) + 1
		if taken[place.category] <= LOVED_PER_KIND:
			count = loved.get(place.place_id)
			chosen.append({**_with_position(place), **({"loved": count} if count else {})})
	return {"places": chosen}
