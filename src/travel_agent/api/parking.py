"""Where to leave a car near a saved place."""

from datetime import datetime, timedelta, timezone
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from travel_agent.api.auth import User
from travel_agent.api.deps import (
	get_details_store,
	get_own_keys,
	get_places_store,
	get_settings,
	live_details_allowed,
	require_user,
)
from travel_agent.api.places import _find
from travel_agent.config.settings import OwnKeys, Settings
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.parking import MAX_QUOTES, ParkingFinder, car_parks_near, in_vietnam, judge
from travel_agent.services.place_details_store import PlaceDetailsStore
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.usage_service import may_ask_google

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/places")

UNAVAILABLE = "Chưa tìm được chỗ đậu xe, thử lại sau."
MAX_AGE = timedelta(days=180)


def _key(place_id: str) -> str:
	# Kept beside the photos and reviews, under a name that no Google place has.
	return f"parking:{place_id}"


def _saved(store: PlaceDetailsStore, place_id: str) -> list[dict] | None:
	data = store.get(_key(place_id))
	if not data or datetime.fromisoformat(data["asked_at"]) < datetime.now(timezone.utc) - MAX_AGE:
		return None
	return data["remarks"]


@router.get("/{place_id}/parking")
def read_parking(
	place_id: str,
	places: Annotated[PlacesStore, Depends(get_places_store)],
	saved: Annotated[PlaceDetailsStore, Depends(get_details_store)],
	cfg: Annotated[Settings, Depends(get_settings)],
	keys: Annotated[OwnKeys, Depends(get_own_keys)],
) -> dict:
	"""Free: only what is already known."""
	place = _find(places, place_id)
	if not in_vietnam(place.lat, place.lon):
		return {"car_parks": [], "answer": None, "can_ask": False}
	try:
		remarks = _saved(saved, place_id)
	except Exception as error:
		logger.warning("parking read failed: %s", type(error).__name__)
		remarks = None
	answer = None
	# Asked before without finding anything: only Google could still know more.
	if remarks or (remarks is not None and not cfg.google_places_api_key):
		answer = {"level": judge(remarks), "google_lot": False, "google_link": "", "remarks": remarks[:MAX_QUOTES]}
	config = cfg.with_keys(keys)
	can_ask = bool(cfg.google_places_api_key) or (remarks is None and bool(config.tavily_api_key and config.llm_api_key))
	return {"car_parks": car_parks_near(place.lat, place.lon), "answer": answer, "can_ask": can_ask and answer is None}


@router.post("/{place_id}/parking")
def ask_parking(
	place_id: str,
	places: Annotated[PlacesStore, Depends(get_places_store)],
	saved: Annotated[PlaceDetailsStore, Depends(get_details_store)],
	live: Annotated[bool, Depends(live_details_allowed)],
	cfg: Annotated[Settings, Depends(get_settings)],
	keys: Annotated[OwnKeys, Depends(get_own_keys)],
	_user: Annotated[User, Depends(require_user)],
) -> dict:
	"""Asks Google and Tavily, then SerpAPI if both know nothing. What may be kept is asked only once."""
	place = _find(places, place_id)
	try:
		remarks = _saved(saved, place_id)
		reviews = (saved.get(place_id) or {}).get("reviews") or []
	except Exception as error:
		# If the result could not be kept, every click would cost searches again.
		logger.warning("parking read failed: %s", type(error).__name__)
		raise HTTPException(503, UNAVAILABLE) from error
	# Loaded here because the AI libraries would slow down every cold start.
	from travel_agent.agents.llm import StructuredLLM

	config = cfg.with_keys(keys)
	finder = ParkingFinder(
		tavily_key=config.tavily_api_key,
		google_key=cfg.google_places_api_key,
		maps=MapsSearchService(config.serpapi_api_key) if config.serpapi_api_key and (live or keys.serpapi) else None,
		llm=StructuredLLM(config) if config.llm_api_key else None,
		may_ask_google=may_ask_google,
	)
	answer, keep = finder.find(place, remarks, reviews)
	if remarks is None and keep is not None:
		try:
			saved.put(_key(place_id), {"remarks": keep, "asked_at": datetime.now(timezone.utc).isoformat()})
		except Exception as error:
			logger.warning("parking save failed: %s", type(error).__name__)
	return {"answer": answer}
