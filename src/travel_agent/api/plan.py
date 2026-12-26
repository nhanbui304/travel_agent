"""Edit a trip without saving it: the browser sends the trip and gets the changed one back."""

from datetime import time
import json
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from travel_agent.api.deps import get_places_store, get_travel_times
from travel_agent.models.itinerary import Itinerary
from travel_agent.models.place import Place
from travel_agent.models.travel_preferences import BEFORE_TAKEOFF_MINUTES
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.plan_edit import (
	MAX_STOPS_PER_DAY,
	Advice,
	EditContext,
	EditError,
	EditResult,
	apply_edit,
	arrange_day,
	ensure_ids,
)
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_codec import itinerary_from_dict, itinerary_to_dict, request_from_dict
from travel_agent.services.trip_late import catch_up
from travel_agent.services.trip_order import arrange_trip

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/plan")

BAD_TRIP = "Dữ liệu lịch trình không đúng."
TOO_LONG = "Lịch này quá dài: tối đa 30 ngày, mỗi ngày 25 điểm."
MAX_TRIP_BYTES = 500_000
MAX_DAYS = 30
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
	must: bool | None = None
	start_time: Clock | None = None
	stay_minutes: Annotated[int, Field(ge=5, le=720)] | None = None
	price_min: Price | None = None
	price_max: Price | None = None


class AddOp(_Op):
	type: Literal["add"]
	day: int
	# Without one, it goes where it fits best.
	index: Index | None = None
	place_id: Name | None = None
	title: Name | None = None
	# Of a place that was found on the web.
	category: Literal["food", "cafe", "sight"] | None = None
	address: Annotated[str, Field(max_length=300)] | None = None
	start_time: Clock | None = None
	lat: Annotated[float, Field(ge=-90, le=90)] | None = None
	lon: Annotated[float, Field(ge=-180, le=180)] | None = None


class ReplaceOp(_Op):
	type: Literal["replace"]
	id: StopId
	place_id: Name | None = None
	# Of a place without an id.
	title: Name | None = None
	category: Literal["food", "cafe", "sight"] = "sight"
	lat: Annotated[float, Field(ge=-90, le=90)] | None = None
	lon: Annotated[float, Field(ge=-180, le=180)] | None = None

	@model_validator(mode="after")
	def _names_a_place(self):
		if not self.place_id and (self.title is None or self.lat is None or self.lon is None):
			raise ValueError("place_id, or title with lat and lon, is required")
		return self


class ArrangeOp(_Op):
	type: Literal["arrange"]
	day: int
	order: Annotated[list[StopId], Field(max_length=MAX_STOPS_PER_DAY)]


class ArrangeTripOp(_Op):
	type: Literal["arrange_trip"]
	days: Annotated[list[Annotated[list[StopId], Field(max_length=MAX_STOPS_PER_DAY)]], Field(max_length=MAX_DAYS)]


class LateStop(_Op):
	id: StopId
	start_time: Clock | None = None
	stay_minutes: Annotated[int, Field(ge=1, le=1440)]


class LateDropped(_Op):
	id: StopId
	# Without a day, it goes to the other places.
	day: int | None = None
	index: Index | None = None


class LateOp(_Op):
	type: Literal["late"]
	day: int
	stops: Annotated[list[LateStop], Field(max_length=MAX_STOPS_PER_DAY)]
	dropped: Annotated[list[LateDropped], Field(max_length=MAX_STOPS_PER_DAY)] = []


Op = Annotated[
	MoveOp | RemoveOp | UpdateOp | AddOp | ReplaceOp | ArrangeOp | ArrangeTripOp | LateOp,
	Field(discriminator="type"),
]
Places = Annotated[PlacesStore, Depends(get_places_store)]
Travel = Annotated[TravelTimes, Depends(get_travel_times)]


class TripBody(BaseModel):
	request: dict
	itinerary: dict


class EditBody(TripBody):
	op: Op


class ArrangeBody(TripBody):
	day: int


class ArrangeTripBody(TripBody):
	# Stops that are booked, so they stay where they are.
	keep: Annotated[list[StopId], Field(max_length=MAX_DAYS * MAX_STOPS_PER_DAY)] = []


class LateBody(TripBody):
	day: int
	# The stop they are on the way to, and when they get there.
	next: StopId
	start: Clock
	# Booked, so as fixed as a locked stop.
	keep: Annotated[list[StopId], Field(max_length=MAX_DAYS * MAX_STOPS_PER_DAY)] = []
	# Not to be given up this time.
	must: Annotated[list[StopId], Field(max_length=MAX_STOPS_PER_DAY)] = []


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


def _hhmm(value: time | None) -> str | None:
	return value.strftime("%H:%M") if value else None


def _brief(stop) -> dict:
	return {"id": stop.id, "title": stop.title, "start_time": _hhmm(stop.start_time)}


@router.post("/arrange")
def arrange_plan(body: ArrangeBody, places: Places, travel: Travel) -> dict:
	"""A better order for one day, to look at first. Applying it is an "arrange" edit."""
	request, itinerary = parse_trip(body.request, body.itinerary)
	context = edit_context(request, known_places(places, itinerary), travel)
	try:
		found = arrange_day(itinerary, body.day, context)
	except EditError as error:
		raise HTTPException(422, str(error)) from error
	except (ValueError, TypeError, AttributeError, OverflowError) as error:
		logger.warning("arrange failed on trip data: %s", type(error).__name__)
		raise HTTPException(422, BAD_TRIP) from error
	return {
		"arrangement": found
		and {
			"order": found.order,
			"saved_minutes": found.saved_minutes,
			"total_minutes": found.total_minutes,
			"estimated": found.estimated,
			"stops": [_brief(stop) for stop in found.stops],
		}
	}


@router.post("/arrange-trip")
def arrange_whole_trip(body: ArrangeTripBody, places: Places, travel: Travel) -> dict:
	"""A better order for the whole trip, to look at first. Applying it is an "arrange_trip" edit."""
	request, itinerary = parse_trip(body.request, body.itinerary)
	context = edit_context(request, known_places(places, itinerary), travel)
	try:
		found = arrange_trip(itinerary, context, frozenset(body.keep))
	except EditError as error:
		raise HTTPException(422, str(error)) from error
	except (ValueError, TypeError, AttributeError, OverflowError) as error:
		logger.warning("arrange trip failed on trip data: %s", type(error).__name__)
		raise HTTPException(422, BAD_TRIP) from error
	return {
		"arrangement": found
		and {
			"order": found.order,
			"saved_minutes": found.saved_minutes,
			"saved_km": found.saved_km,
			"total_minutes": found.total_minutes,
			"estimated": found.estimated,
			"days": [
				{"day": day.day_number, "title": day.title, "stops": [_brief(stop) for stop in day.activities]}
				for day in found.itinerary.days
			],
		}
	}


@router.post("/late")
def catch_up_day(body: LateBody, places: Places, travel: Travel) -> dict:
	"""The rest of a day that runs late, to look at first. Applying it is a "late" edit."""
	request, itinerary = parse_trip(body.request, body.itinerary)
	leaves = request.leave_time
	context = edit_context(request, known_places(places, itinerary), travel)
	try:
		found = catch_up(
			itinerary,
			body.day,
			body.next,
			time.fromisoformat(body.start),
			context,
			keep=frozenset(body.keep),
			must=frozenset(body.must),
			last_minute=leaves and leaves.hour * 60 + leaves.minute - BEFORE_TAKEOFF_MINUTES,
		)
	except EditError as error:
		raise HTTPException(422, str(error)) from error
	except (ValueError, TypeError, AttributeError, OverflowError) as error:
		logger.warning("running late failed on trip data: %s", type(error).__name__)
		raise HTTPException(422, BAD_TRIP) from error
	return {
		"stops": [
			{**_brief(stop), "stay_minutes": stop.stay_minutes, "old_start": _hhmm(stop.old_start), "old_stay": stop.old_stay}
			for stop in found.stops
		],
		"dropped": [{**_brief(stop), "day": stop.day, "index": stop.index} for stop in found.dropped],
		"problems": found.problems,
		"estimated": found.estimated,
	}


@router.post("/ics")
def download_calendar(body: TripBody) -> Response:
	from travel_agent.services.calendar_service import generate_ics_content

	request, itinerary = parse_trip(body.request, body.itinerary)
	try:
		content = generate_ics_content(
			ensure_ids(itinerary), itinerary.start_date or request.start_date, request.destination, request.currency
		)
	except (ValueError, TypeError, AttributeError, OverflowError) as error:
		logger.warning("calendar failed on trip data: %s", type(error).__name__)
		raise HTTPException(422, BAD_TRIP) from error
	return Response(content, media_type="text/calendar; charset=utf-8")


@router.post("/calendar")
def calendar_events(body: TripBody) -> dict:
	"""For Google Calendar. The browser adds them itself, so the person's Google token never comes here."""
	from travel_agent.services.calendar_service import google_calendar

	request, itinerary = parse_trip(body.request, body.itinerary)
	try:
		return google_calendar(
			ensure_ids(itinerary),
			itinerary.start_date or request.start_date,
			request.destination,
			request.currency,
			request.country,
		)
	except (ValueError, TypeError, AttributeError, OverflowError) as error:
		logger.warning("calendar failed on trip data: %s", type(error).__name__)
		raise HTTPException(422, BAD_TRIP) from error


def known_places(places: PlacesStore, itinerary: Itinerary, *more: str) -> dict[str, Place]:
	stop_places = {a.place_id for day in itinerary.days for a in day.activities if a.place_id}
	try:
		return places.get_many([*stop_places, *more])
	except Exception as error:
		# Opening hours are a bonus; the edit itself still works.
		logger.warning("places lookup failed: %s", type(error).__name__)
		return {}


def edit_context(request: TripRequest, known: dict[str, Place], travel: TravelTimes) -> EditContext:
	return EditContext(
		travel=travel,
		transport=request.transport,
		meal_times=request.meal_times,
		hours={place_id: place.hours for place_id, place in known.items() if place.hours},
	)


def run_edit(
	request: TripRequest, itinerary: Itinerary, change: _Op, places: PlacesStore, travel: TravelTimes
) -> EditResult:
	"""Apply one edit. Raises EditError when it does not fit the trip."""
	if too_long(itinerary):
		raise HTTPException(422, TOO_LONG)

	# Only the fields that were sent: a missing price means "leave it", null means "clear it".
	op = change.model_dump(exclude_unset=True)
	wanted = op.pop("place_id", None)
	known = known_places(places, itinerary, *([wanted] if wanted else []))
	if wanted:
		if wanted not in known:
			raise HTTPException(404, "Chưa lấy được địa điểm này, thử lại sau.")
		op["place"] = known[wanted]
	elif op["type"] == "replace":
		op["place"] = Place("", change.title, change.category, request.destination, change.lat, change.lon)
	if op["type"] == "add":
		day = next((d for d in itinerary.days if d.day_number == op["day"]), None)
		if day and len(day.activities) >= MAX_STOPS_PER_DAY:
			raise HTTPException(422, "Ngày này đã đủ điểm, không thêm được nữa.")

	try:
		return apply_edit(itinerary, op, edit_context(request, known, travel))
	except EditError:
		raise
	except (ValueError, TypeError, AttributeError, OverflowError) as error:
		# The trip comes from the browser, so a value in it can have the wrong type.
		logger.warning("edit failed on trip data: %s", type(error).__name__)
		raise HTTPException(422, BAD_TRIP) from error
