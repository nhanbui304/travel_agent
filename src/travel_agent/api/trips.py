"""Read saved trips."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from travel_agent.api.deps import TRIP_UNAVAILABLE, get_trip_store
from travel_agent.models.itinerary import Itinerary
from travel_agent.services.plan_edit import ensure_ids
from travel_agent.services.trip_codec import itinerary_to_dict, request_to_dict
from travel_agent.services.trip_store import TripStore, is_valid_trip_id

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/trips")

# Only the server needs the route matrices; they are most of a trip's size.
_SERVER_ONLY_DAY_FIELDS = ("duration_matrix", "distance_matrix")


def public_itinerary(itinerary: Itinerary) -> dict:
	data = itinerary_to_dict(ensure_ids(itinerary))
	for day in data["days"]:
		for field in _SERVER_ONLY_DAY_FIELDS:
			day.pop(field, None)
	return data


# Plain def: the store uses a synchronous HTTP client, so FastAPI runs this in a thread.
@router.get("/{trip_id}")
def read_trip(trip_id: str, store: Annotated[TripStore, Depends(get_trip_store)]) -> dict:
	try:
		loaded = store.get(trip_id) if is_valid_trip_id(trip_id) else None
	except Exception as error:
		logger.warning("trip load failed: %s", type(error).__name__)
		raise HTTPException(503, TRIP_UNAVAILABLE) from error
	if loaded is None:
		raise HTTPException(404, "Không tìm thấy chuyến đi này.")
	request, itinerary = loaded
	return {"id": trip_id, "request": request_to_dict(request), "itinerary": public_itinerary(itinerary)}
