"""Saved places: search them for free, and show what is known about one."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from travel_agent.api.auth import User
from travel_agent.api.deps import (
	get_details_store,
	get_own_keys,
	get_places_store,
	get_settings,
	live_details_allowed,
	require_user,
)
from travel_agent.config.settings import OwnKeys, Settings
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.open_places import search_open_places
from travel_agent.services.place_details import (
	PlaceDetailsError,
	details_to_dict,
	fetch_place_details,
	format_hours_summary,
	sized_photo_url,
)
from travel_agent.services.place_details_store import PlaceDetailsStore
from travel_agent.services.places_store import PlacesStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/places")

# This many names are enough to choose from without the open data, which has no ratings.
ENOUGH_FOUND = 8
UNAVAILABLE = "Chưa tải được thông tin địa điểm, thử lại sau."


def _summary(place: Place) -> dict:
	hours = [f"{day.capitalize()}: {text}" for day, text in (place.hours or {}).items() if isinstance(text, str)]
	return {
		"place_id": place.place_id,
		"name": place.name,
		"category": place.category,
		"address": place.address,
		"rating": place.rating,
		"reviews": place.reviews,
		"thumbnail": place.thumbnail,
		"hours": format_hours_summary(hours)[0],
	}


def _find(places: PlacesStore, place_id: str) -> Place:
	try:
		place = places.get_many([place_id]).get(place_id)
	except Exception as error:
		logger.warning("place load failed: %s", type(error).__name__)
		raise HTTPException(503, UNAVAILABLE) from error
	if place is None:
		raise HTTPException(404, "Chưa có thông tin về địa điểm này.")
	return place


@router.get("")
def search_places(
	places: Annotated[PlacesStore, Depends(get_places_store)],
	city: Annotated[str, Query(min_length=1, max_length=100)],
	q: Annotated[str, Query(min_length=1, max_length=100)],
) -> dict:
	"""Saved places first. The others come from open data: with a position, but without an id or a rating."""
	try:
		found = places.search(city, q)
	except Exception as error:
		logger.warning("place search failed: %s", type(error).__name__)
		raise HTTPException(503, "Chưa tìm được địa điểm, thử lại sau.") from error
	names = {normalize_name(place.name) for place in found}
	others = [place for place in search_open_places(city, q, ENOUGH_FOUND) if normalize_name(place.name) not in names]
	others = others[: max(0, ENOUGH_FOUND - len(found))]
	return {
		"places": [_summary(place) for place in found]
		+ [{**_summary(place), "lat": place.lat, "lon": place.lon} for place in others]
	}


@router.get("/{place_id}")
def read_place(
	place_id: str,
	places: Annotated[PlacesStore, Depends(get_places_store)],
	saved: Annotated[PlaceDetailsStore, Depends(get_details_store)],
	live: Annotated[bool, Depends(live_details_allowed)],
	keys: Annotated[OwnKeys, Depends(get_own_keys)],
) -> dict:
	place = _find(places, place_id)
	live = live or bool(keys.serpapi)
	try:
		details = saved.get(place_id)
	except Exception as error:
		logger.warning("place details read failed: %s", type(error).__name__)
		details, live = None, False
	return {"place": _summary(place), "details": _public(details), "can_load": live and details is None}


@router.post("/{place_id}/details")
def load_details(
	place_id: str,
	places: Annotated[PlacesStore, Depends(get_places_store)],
	saved: Annotated[PlaceDetailsStore, Depends(get_details_store)],
	live: Annotated[bool, Depends(live_details_allowed)],
	cfg: Annotated[Settings, Depends(get_settings)],
	keys: Annotated[OwnKeys, Depends(get_own_keys)],
	_user: Annotated[User, Depends(require_user)],
) -> dict:
	"""Costs 1 to 3 SerpAPI credits the first time a place is opened, nothing after that."""
	place = _find(places, place_id)
	try:
		# If the result could not be kept, every click would cost credits again.
		details = saved.get(place_id)
	except Exception as error:
		logger.warning("place details read failed: %s", type(error).__name__)
		raise HTTPException(503, UNAVAILABLE) from error
	if details is None:
		if not live and not keys.serpapi:
			raise HTTPException(403, "Chưa bật tải ảnh và đánh giá từ Google Maps.")
		# Loaded here because the AI libraries would slow down every cold start.
		from travel_agent.agents.llm import StructuredLLM

		config = cfg.with_keys(keys)
		llm = StructuredLLM(config)
		try:
			details = details_to_dict(
				fetch_place_details(
					place_id,
					name=place.name,
					category=place.category,
					destination=place.city,
					maps=MapsSearchService(config.serpapi_api_key),
					llm=llm if config.llm_api_key else None,
					llm_timeout=cfg.llm_extract_timeout,
				)
			)
		except PlaceDetailsError as error:
			raise HTTPException(503, UNAVAILABLE) from error
		# Without photos and reviews the lookup probably half failed, so it may be tried again.
		if details["photos"] or details["reviews"]:
			try:
				saved.put(place_id, details)
			except Exception as error:
				logger.warning("place details save failed: %s", type(error).__name__)
	return {"details": _public(details)}


def _public(details: dict | None) -> dict | None:
	if details is None:
		return None
	return {
		**{key: value for key, value in details.items() if key != "data_id"},
		"hours": format_hours_summary(details.get("hours") or [])[0],
		# Shown at 168x112; the originals can be over 5000 pixels tall.
		"photos": [sized_photo_url(url) for url in details.get("photos") or []],
	}
