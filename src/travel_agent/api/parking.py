"""Where to leave a car near a place: a saved one by its id, any other by its name and position."""

from datetime import datetime, timedelta, timezone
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
from travel_agent.api.places import _find
from travel_agent.config.settings import OwnKeys, Settings
from travel_agent.models.place import Place, normalize_name
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.parking import MAX_QUOTES, ParkingFinder, car_parks_near, hard_to_park, in_vietnam, judge
from travel_agent.services.place_details_store import PlaceDetailsStore
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.usage_service import may_ask_google

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

UNAVAILABLE = "Chưa tìm được chỗ đậu xe, thử lại sau."
MAX_AGE = timedelta(days=180)


def _key(place: Place) -> str:
	# Kept beside the photos and reviews, under a name that no Google place has.
	return f"parking:{place.place_id or f'{normalize_name(place.name)}:{place.lat:.3f},{place.lon:.3f}'}"


def _saved(store: PlaceDetailsStore, place: Place) -> list[dict] | None:
	data = store.get(_key(place))
	if not data or datetime.fromisoformat(data["asked_at"]) < datetime.now(timezone.utc) - MAX_AGE:
		return None
	return data["remarks"]


def saved_place(place_id: str, places: Annotated[PlacesStore, Depends(get_places_store)]) -> Place:
	return _find(places, place_id)


def spot(
	name: Annotated[str, Query(min_length=1, max_length=200, pattern=r"\w")],
	city: Annotated[str, Query(min_length=1, max_length=100)],
	lat: Annotated[float, Query(ge=-90, le=90)],
	lon: Annotated[float, Query(ge=-180, le=180)],
) -> Place:
	"""A place without an id, like those from open data."""
	return Place("", name.strip(), "", city.strip(), lat, lon)


def _known(place: Place, saved: PlaceDetailsStore, cfg: Settings, keys: OwnKeys) -> dict:
	"""Free: only what is already known."""
	if not in_vietnam(place.lat, place.lon):
		return {"car_parks": [], "answer": None, "can_ask": False, "at": None}
	try:
		remarks = _saved(saved, place)
	except Exception as error:
		logger.warning("parking read failed: %s", type(error).__name__)
		remarks = None
	hard = hard_to_park(place.lat, place.lon)
	google = bool(cfg.google_places_api_key and place.place_id)
	answer = None
	# Asked before without finding anything: only Google could still know more.
	if remarks or (hard and remarks is not None and not google):
		answer = {"level": judge(remarks), "google_lot": False, "google_link": "", "remarks": remarks[:MAX_QUOTES]}
	config = cfg.with_keys(keys)
	can_ask = hard and (google or (remarks is None and bool(config.tavily_api_key and config.llm_api_key)))
	return {
		"car_parks": car_parks_near(place.lat, place.lon),
		"answer": answer,
		"can_ask": can_ask and answer is None,
		# To look around there on Google Maps.
		"at": {"lat": place.lat, "lon": place.lon},
	}


def _ask(place: Place, saved: PlaceDetailsStore, cfg: Settings, keys: OwnKeys, live: bool) -> dict:
	"""Asks Google and Tavily, then SerpAPI if both know nothing. What may be kept is asked only once.

	Google and SerpAPI need the id of the place.
	"""
	if not hard_to_park(place.lat, place.lon):
		raise HTTPException(422, "App chỉ hỏi chỗ đậu xe của từng quán ở TP.HCM và Hà Nội.")
	try:
		remarks = _saved(saved, place)
		reviews = ((saved.get(place.place_id) if place.place_id else None) or {}).get("reviews") or []
	except Exception as error:
		# If the result could not be kept, every click would cost searches again.
		logger.warning("parking read failed: %s", type(error).__name__)
		raise HTTPException(503, UNAVAILABLE) from error
	# Loaded here because the AI libraries would slow down every cold start.
	from travel_agent.agents.llm import StructuredLLM

	config = cfg.with_keys(keys)
	serpapi = config.serpapi_api_key if place.place_id and (live or keys.serpapi) else ""
	finder = ParkingFinder(
		tavily_key=config.tavily_api_key,
		google_key=cfg.google_places_api_key if place.place_id else "",
		maps=MapsSearchService(serpapi) if serpapi else None,
		llm=StructuredLLM(config) if config.llm_api_key else None,
		may_ask_google=may_ask_google,
	)
	answer, keep = finder.find(place, remarks, reviews)
	if remarks is None and keep is not None:
		try:
			saved.put(_key(place), {"remarks": keep, "asked_at": datetime.now(timezone.utc).isoformat()})
		except Exception as error:
			logger.warning("parking save failed: %s", type(error).__name__)
	return {"answer": answer}


Store = Annotated[PlaceDetailsStore, Depends(get_details_store)]
Config = Annotated[Settings, Depends(get_settings)]
Keys = Annotated[OwnKeys, Depends(get_own_keys)]
Live = Annotated[bool, Depends(live_details_allowed)]
SignedIn = Annotated[User, Depends(require_user)]


@router.get("/places/{place_id}/parking")
def read_parking(place: Annotated[Place, Depends(saved_place)], saved: Store, cfg: Config, keys: Keys) -> dict:
	return _known(place, saved, cfg, keys)


@router.post("/places/{place_id}/parking")
def ask_parking(
	_user: SignedIn, place: Annotated[Place, Depends(saved_place)], saved: Store, cfg: Config, keys: Keys, live: Live
) -> dict:
	return _ask(place, saved, cfg, keys, live)


@router.get("/parking")
def read_spot(place: Annotated[Place, Depends(spot)], saved: Store, cfg: Config, keys: Keys) -> dict:
	return _known(place, saved, cfg, keys)


@router.post("/parking")
def ask_spot(
	_user: SignedIn, place: Annotated[Place, Depends(spot)], saved: Store, cfg: Config, keys: Keys, live: Live
) -> dict:
	return _ask(place, saved, cfg, keys, live)
