"""Bookings, other costs and the packing list of a trip, for the people who may edit it."""

from datetime import date, time
from decimal import Decimal
import logging
from typing import Annotated, Literal, Union

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from travel_agent.api.deps import get_extras_store
from travel_agent.api.trips import SignedIn, Store, _editable, _write
from travel_agent.services.trip_extras import TripExtrasStore
from travel_agent.services.trip_store import TripRecord, is_valid_trip_id

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/trips/{trip_id}")

MAX_ITEMS = 300
UNAVAILABLE = "Chưa tải được đặt chỗ của chuyến này, thử lại sau."
GONE = "Mục này vừa bị xóa."

Extras = Annotated[TripExtrasStore, Depends(get_extras_store)]
Line = Annotated[str, Field(max_length=200)]


class _Item(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	title: Annotated[str, Field(min_length=1, max_length=200)]


class _Priced(_Item):
	amount: Annotated[Decimal | None, Field(ge=0, le=1_000_000_000, decimal_places=2)] = None
	currency: Annotated[str | None, Field(pattern=r"^[A-Z]{3}$")] = None
	# Otherwise the amount is for everybody together.
	per_person: bool | None = None
	note: Annotated[str | None, Field(max_length=2000)] = None


class _Booking(_Priced):
	start_date: date | None = None
	start_time: time | None = None
	end_date: date | None = None
	end_time: time | None = None
	code: Annotated[str | None, Field(max_length=60)] = None
	link: Annotated[str | None, Field(max_length=1000, pattern=r"^https?://\S+$")] = None
	# Chosen, but not booked yet.
	pending: bool | None = None


class Journey(_Booking):
	kind: Literal["flight", "ride"]
	from_place: Line | None = None
	to_place: Line | None = None


class Stay(_Booking):
	kind: Literal["stay"]
	address: Line | None = None
	lat: Annotated[float | None, Field(ge=-90, le=90)] = None
	lon: Annotated[float | None, Field(ge=-180, le=180)] = None


class Visit(_Booking):
	kind: Literal["meal", "ticket", "other"]
	address: Line | None = None
	# The stop of the plan that this was booked for.
	stop_id: Annotated[str | None, Field(max_length=60)] = None


class Expense(_Priced):
	kind: Literal["expense"]
	# Without one it is for the whole trip.
	start_date: date | None = None
	amount: Annotated[Decimal, Field(ge=0, le=1_000_000_000, decimal_places=2)]


class Packing(_Item):
	kind: Literal["packing"]
	group: Annotated[str | None, Field(max_length=60)] = None
	done: bool = False


Item = Annotated[Union[Journey, Stay, Visit, Expense, Packing], Field(discriminator="kind")]


class NewItems(BaseModel):
	model_config = ConfigDict(extra="forbid")

	items: Annotated[list[Item], Field(min_length=1, max_length=60)]


class People(BaseModel):
	model_config = ConfigDict(extra="forbid")

	people: Annotated[int, Field(ge=1, le=50)]


def _checked(item: Item, trip: TripRecord) -> dict:
	if isinstance(item, _Priced) and item.currency not in (None, "VND", trip.request.currency):
		raise HTTPException(422, f"Chuyến này chỉ nhận giá bằng VND hoặc {trip.request.currency}.")
	if isinstance(item, _Booking):
		if item.end_date and not item.start_date:
			raise HTTPException(422, "Bạn điền ngày bắt đầu trước nhé.")
		if item.end_date and item.end_date < item.start_date:
			raise HTTPException(422, "Ngày kết thúc đang trước ngày bắt đầu.")
		same_day = item.end_date in (None, item.start_date)
		# Not for flights: over the date line they land before they took off, by the clocks on the ticket.
		if item.kind != "flight" and same_day and item.start_time and item.end_time and item.end_time < item.start_time:
			raise HTTPException(422, "Giờ kết thúc đang trước giờ bắt đầu. Qua ngày sau thì bạn điền thêm ngày kết thúc nhé.")
	data = item.model_dump(exclude_none=True)
	for name, value in data.items():
		if isinstance(value, time):
			data[name] = value.strftime("%H:%M")
		elif isinstance(value, date):
			data[name] = value.isoformat()
		elif isinstance(value, Decimal):
			data[name] = int(value) if value == value.to_integral_value() else float(value)
	return data


def _known(extras: TripExtrasStore, trip_id: str) -> list[dict]:
	try:
		return extras.read(trip_id.lower())
	except Exception as error:
		logger.warning("trip extras load failed: %s", type(error).__name__)
		raise HTTPException(503, UNAVAILABLE) from error


@router.get("/extras")
def list_extras(trip_id: str, store: Store, extras: Extras, user: SignedIn) -> dict:
	trip = _editable(store, trip_id, user)
	return {"items": _known(extras, trip_id), "people": max(1, trip.request.adults)}


@router.post("/extras", status_code=201)
def add_extras(trip_id: str, body: NewItems, store: Store, extras: Extras, user: SignedIn) -> dict:
	trip = _editable(store, trip_id, user)
	items = [_checked(item, trip) for item in body.items]
	if len(_known(extras, trip_id)) + len(items) > MAX_ITEMS:
		raise HTTPException(422, f"Mỗi chuyến giữ được tối đa {MAX_ITEMS} mục đặt chỗ, chi phí và đồ mang.")
	return {"items": _write(extras.add, trip_id.lower(), items)}


@router.put("/extras/{item_id}")
def change_extra(trip_id: str, item_id: str, body: Item, store: Store, extras: Extras, user: SignedIn) -> dict:
	item = _checked(body, _editable(store, trip_id, user))
	# The id of an item looks like that of a trip.
	if not is_valid_trip_id(item_id) or not _write(extras.replace, trip_id.lower(), item_id.lower(), item):
		raise HTTPException(404, GONE)
	return {"id": item_id.lower(), **item}


@router.delete("/extras/{item_id}")
def delete_extra(trip_id: str, item_id: str, store: Store, extras: Extras, user: SignedIn) -> dict:
	_editable(store, trip_id, user)
	if not is_valid_trip_id(item_id) or not _write(extras.delete, trip_id.lower(), item_id.lower()):
		raise HTTPException(404, GONE)
	return {}


@router.put("/people")
def change_people(trip_id: str, body: People, store: Store, user: SignedIn) -> dict:
	_editable(store, trip_id, user)
	_write(store.set_people, trip_id.lower(), body.people)
	return {"people": body.people}
