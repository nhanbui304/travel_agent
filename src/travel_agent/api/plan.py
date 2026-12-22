"""Edit a trip without saving it: the browser sends the trip and gets the changed one back."""

import json
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from travel_agent.api.deps import get_places_store, get_travel_times
from travel_agent.models.itinerary import Itinerary
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.plan_edit import Advice, EditContext, EditError, EditResult, apply_edit, ensure_ids
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_codec import itinerary_from_dict, itinerary_to_dict, request_from_dict

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/plan")

BAD_TRIP = "Dữ liệu lịch trình không đúng."
TOO_LONG = "Lịch này quá dài: tối đa 30 ngày, mỗi ngày 25 điểm."
MAX_TRIP_BYTES = 500_000
MAX_DAYS = 30
MAX_STOPS_PER_DAY = 25
# Only the server needs the route matrices; they are most of a trip's size.
_SERVER_ONLY_DAY_FIELDS = ("duration_matrix", "distance_matrix")

StopId = Annotated[str, Field(min_length=1, max_length=64)]
Index = Annotated[int, Field(ge=0, le=MAX_STOPS_PER_DAY)]
Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
Name = Annotated[str, Field(max_length=200)]
Price = Annotated[int, Field(ge=0, le=10_000_000)]


class _Op(BaseModel):
	model_config = ConfigDict(extra="forbid")


class MoveOp(_Op):
	type: Literal["move"]
	id: StopId
	day: int
	index: Index


class RemoveOp(_Op):
	type: Literal["remove"]
	id: StopId


class UpdateOp(_Op):
	type: Literal["update"]
	id: StopId
	title: Name | None = None
	note: Annotated[str, Field(max_length=1000)] | None = None
	locked: bool | None = None
	start_time: Clock | None = None
	stay_minutes: Annotated[int, Field(ge=5, le=720)] | None = None
	price_min: Price | None = None
	price_max: Price | None = None


class AddOp(_Op):
	type: Literal["add"]
	day: int
	index: Index
	place_id: Name | None = None
	title: Name | None = None
	start_time: Clock | None = None
	lat: Annotated[float, Field(ge=-90, le=90)] | None = None
	lon: Annotated[float, Field(ge=-180, le=180)] | None = None


class ReplaceOp(_Op):
	type: Literal["replace"]
	id: StopId
	place_id: Name


Op = Annotated[MoveOp | RemoveOp | UpdateOp | AddOp | ReplaceOp, Field(discriminator="type")]
Places = Annotated[PlacesStore, Depends(get_places_store)]
Travel = Annotated[TravelTimes, Depends(get_travel_times)]


class EditBody(BaseModel):
	request: dict
	itinerary: dict
	op: Op


def public_itinerary(itinerary: Itinerary) -> dict:
	data = itinerary_to_dict(ensure_ids(itinerary))
	for day in data["days"]:
		for field in _SERVER_ONLY_DAY_FIELDS:
			day.pop(field, None)
	return data


def public_advice(advice: Advice | None) -> dict | None:
	if advice is None:
		return None
	tip = advice.suggestion
	return {
		"verdict": advice.verdict,
		"reasons": advice.reasons,
		"suggestion": tip and {"day": tip.day, "index": tip.index, "text": tip.text},
	}


def too_long(itinerary: Itinerary) -> bool:
	return len(itinerary.days) > MAX_DAYS or any(len(d.activities) > MAX_STOPS_PER_DAY for d in itinerary.days)


def parse_trip(request: dict, itinerary: dict) -> tuple[TripRequest, Itinerary]:
	"""Read a trip sent by a browser."""
	if len(json.dumps([request, itinerary])) > MAX_TRIP_BYTES:
		raise HTTPException(422, TOO_LONG)
	try:
		trip = request_from_dict(request), itinerary_from_dict(itinerary)
	except (ValueError, TypeError, KeyError, AttributeError, IndexError) as error:
		raise HTTPException(422, BAD_TRIP) from error
	if too_long(trip[1]):
		raise HTTPException(422, TOO_LONG)
	return trip


@router.post("/edit")
def edit_plan(body: EditBody, places: Places, travel: Travel) -> dict:
	request, itinerary = parse_trip(body.request, body.itinerary)
	try:
		result = run_edit(request, itinerary, body.op, places, travel)
	except EditError as error:
		raise HTTPException(422, str(error)) from error
	return {"itinerary": public_itinerary(result.itinerary), "advice": public_advice(result.advice)}


def run_edit(
	request: TripRequest, itinerary: Itinerary, change: _Op, places: PlacesStore, travel: TravelTimes
) -> EditResult:
	"""Apply one edit. Raises EditError when it does not fit the trip."""
	if too_long(itinerary):
		raise HTTPException(422, TOO_LONG)

	# Only the fields that were sent: a missing price means "leave it", null means "clear it".
	op = change.model_dump(exclude_unset=True)
	stop_places = {a.place_id for day in itinerary.days for a in day.activities if a.place_id}
	wanted = op.pop("place_id", None)
	try:
		known = places.get_many([*stop_places, *([wanted] if wanted else [])])
	except Exception as error:
		# Opening hours are a bonus; the edit itself still works.
		logger.warning("places lookup failed: %s", type(error).__name__)
		known = {}
	if wanted:
		if wanted not in known:
			raise HTTPException(404, "Chưa lấy được địa điểm này, thử lại sau.")
		op["place"] = known[wanted]
	if op["type"] == "add":
		day = next((d for d in itinerary.days if d.day_number == op["day"]), None)
		if day and len(day.activities) >= MAX_STOPS_PER_DAY:
			raise HTTPException(422, "Ngày này đã đủ điểm, không thêm được nữa.")

	context = EditContext(
		travel=travel,
		transport=request.transport,
		meal_times=request.meal_times,
		hours={place_id: place.hours for place_id, place in known.items() if place.hours},
	)
	try:
		return apply_edit(itinerary, op, context)
	except EditError:
		raise
	except (ValueError, TypeError, AttributeError, OverflowError) as error:
		# The trip comes from the browser, so a value in it can have the wrong type.
		logger.warning("edit failed on trip data: %s", type(error).__name__)
		raise HTTPException(422, BAD_TRIP) from error
