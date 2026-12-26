"""Open, edit, copy and share saved trips."""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from travel_agent.api.auth import User
from travel_agent.api.deps import TRIP_UNAVAILABLE, get_limits, get_mailer, get_settings, get_trip_store, optional_user, require_user
from travel_agent.api.plan import Op, Places, Travel, parse_trip, public_advice, public_itinerary, run_edit
from travel_agent.services.invite_mail import Mailer, send_invites
from travel_agent.services.plan_edit import EditError, ensure_ids
from travel_agent.services.trip_access import role_of, sign_in_to_edit
from travel_agent.services.trip_codec import request_to_dict
from travel_agent.services.trip_store import TripRecord, TripStore, is_valid_trip_id
from travel_agent.services.usage_service import DailyLimits

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/trips")

NOT_FOUND = "Không tìm thấy chuyến đi này."
RESTRICTED = "Chuyến này chỉ dành cho người được mời."
VIEW_ONLY = "Bạn chỉ có quyền xem chuyến này."
OWNER_ONLY = "Chỉ chủ chuyến mới làm được việc này."
SAVE_FAILED = "Chưa lưu được, thử lại nhé."
CHANGED_SINCE = "Có người vừa sửa chuyến này."
SAVE_ATTEMPTS = 4

Store = Annotated[TripStore, Depends(get_trip_store)]
SignedIn = Annotated[User, Depends(require_user)]
Mail = Annotated[Mailer | None, Depends(get_mailer)]
Version = Annotated[int, Field(ge=1, le=2_000_000_000)]
Email = Annotated[str, Field(max_length=254, pattern=r"^\s*[^\s@,;<>\"]+@[^\s@,;<>\"]+\.[^\s@,;<>\"]+\s*$")]


class _Body(BaseModel):
	model_config = ConfigDict(extra="forbid")


class SavedEdit(_Body):
	version: Version
	op: Op
	# Replace the last change: apply the edit to this earlier version instead.
	base: Version | None = None


class Undo(_Body):
	version: Version
	to: Version


class NewTrip(_Body):
	request: dict
	itinerary: dict


class Member(_Body):
	email: Email
	role: Literal["view", "edit"]


class Sharing(_Body):
	# The page sends back what it got, which also says whether mails are sent.
	model_config = ConfigDict(extra="ignore")

	link_access: Literal["none", "view", "edit"]
	members: Annotated[list[Member], Field(max_length=50)]


def _load(store: TripStore, trip_id: str, user: User | None) -> tuple[TripRecord, str]:
	"""The trip and what this person may do with it."""
	try:
		trip = store.load(trip_id.lower()) if is_valid_trip_id(trip_id) else None
	except Exception as error:
		logger.warning("trip load failed: %s", type(error).__name__)
		raise HTTPException(503, TRIP_UNAVAILABLE) from error
	if trip is None:
		raise HTTPException(404, NOT_FOUND)
	role = role_of(trip, user and user.email)
	if role is None:
		raise HTTPException(403, RESTRICTED)
	return trip, role


def _editable(store: TripStore, trip_id: str, user: User) -> TripRecord:
	trip, role = _load(store, trip_id, user)
	if role not in ("owner", "edit"):
		raise HTTPException(403, VIEW_ONLY)
	return trip


def _owned(store: TripStore, trip_id: str, user: User) -> TripRecord:
	trip, role = _load(store, trip_id, user)
	if role != "owner":
		raise HTTPException(403, OWNER_ONLY)
	return trip


def _write(action, *args):
	try:
		return action(*args)
	except Exception as error:
		logger.warning("trip write failed: %s", type(error).__name__)
		raise HTTPException(503, SAVE_FAILED) from error


def _earlier(store: TripStore, trip_id: str, version: int):
	itinerary = _write(store.load_version, trip_id, version)
	if itinerary is None:
		raise HTTPException(409, "Không còn bản cũ này để quay lại.")
	return itinerary


# Plain def: the store uses a synchronous HTTP client, so FastAPI runs these in a thread.
@router.get("")
def list_trips(store: Store, user: SignedIn) -> dict:
	try:
		trips = store.list_for(user.email)
	except Exception as error:
		logger.warning("trip list failed: %s", type(error).__name__)
		raise HTTPException(503, "Chưa tải được danh sách chuyến đi, thử lại sau.") from error
	return {
		"trips": [
			{
				"id": trip.id,
				"destination": trip.destination,
				"num_days": trip.num_days,
				"start_date": trip.start_date,
				"created_at": trip.created_at,
				"updated_at": trip.updated_at,
				**(
					{"role": "owner"}
					if trip.owner_email == user.email
					else {"role": trip.members[user.email], "owner": trip.owner_email}
				),
			}
			for trip in trips
		]
	}


@router.post("", status_code=201)
def create_trip(body: NewTrip, store: Store, user: SignedIn) -> dict:
	"""Keep a trip that so far lived only in the browser."""
	request, itinerary = parse_trip(body.request, body.itinerary)
	return {"id": _write(store.create, request, ensure_ids(itinerary), "web", user.email)}


@router.get("/{trip_id}")
def read_trip(trip_id: str, store: Store, user: Annotated[User | None, Depends(optional_user)]) -> dict:
	trip, role = _load(store, trip_id, user)
	return {
		"id": trip_id.lower(),
		"request": request_to_dict(trip.request),
		"itinerary": public_itinerary(trip.itinerary),
		"version": trip.version,
		"access": {"role": role, "sign_in_to_edit": sign_in_to_edit(trip, user and user.email)},
	}


@router.delete("/{trip_id}")
def delete_trip(trip_id: str, store: Store, user: SignedIn) -> dict:
	_owned(store, trip_id, user)
	_write(store.delete, trip_id.lower())
	return {}


@router.post("/{trip_id}/edit")
def edit_trip(
	trip_id: str, body: SavedEdit, store: Store, user: SignedIn, places: Places, travel: Travel
) -> dict:
	for _ in range(SAVE_ATTEMPTS):
		# Always applied to the newest version, so nobody's change is overwritten.
		trip = _editable(store, trip_id, user)
		itinerary = trip.itinerary
		if body.base is not None:
			if trip.version != body.version:
				raise HTTPException(409, f"{CHANGED_SINCE} Hãy xem lại rồi sửa tiếp.")
			itinerary = _earlier(store, trip_id, body.base)
		try:
			result = run_edit(trip.request, itinerary, body.op, places, travel)
		except EditError as error:
			if trip.version != body.version:
				raise HTTPException(409, f"{CHANGED_SINCE} {error}") from error
			raise HTTPException(422, str(error)) from error
		version = _write(store.save, trip_id, result.itinerary, trip.version)
		if version is not None:
			return {
				"itinerary": public_itinerary(result.itinerary),
				"advice": public_advice(result.advice),
				"version": version,
			}
	raise HTTPException(409, f"{CHANGED_SINCE} Thử lại nhé.")


@router.post("/{trip_id}/undo")
def undo_edit(trip_id: str, body: Undo, store: Store, user: SignedIn) -> dict:
	trip = _editable(store, trip_id, user)
	version = None
	if trip.version == body.version:
		itinerary = _earlier(store, trip_id, body.to)
		version = _write(store.save, trip_id, itinerary, trip.version)
	if version is None:
		raise HTTPException(409, f"{CHANGED_SINCE} Không hoàn tác được nữa.")
	return {"itinerary": public_itinerary(itinerary), "version": version}


@router.post("/{trip_id}/copy", status_code=201)
def copy_trip(trip_id: str, store: Store, user: SignedIn) -> dict:
	trip, _ = _load(store, trip_id, user)
	return {"id": _write(store.create, trip.request, ensure_ids(trip.itinerary), "web", user.email)}


@router.get("/{trip_id}/sharing")
def read_sharing(trip_id: str, store: Store, user: SignedIn, mailer: Mail) -> dict:
	trip = _owned(store, trip_id, user)
	return _public_sharing(trip.link_access, trip.members, mailer)


@router.put("/{trip_id}/sharing")
def change_sharing(
	trip_id: str, body: Sharing, store: Store, user: SignedIn, mailer: Mail,
	limits: Annotated[DailyLimits, Depends(get_limits)],
) -> dict:
	trip = _owned(store, trip_id, user)
	members = {member.email.strip().lower(): member.role for member in body.members}
	members.pop(user.email, None)
	_write(store.set_sharing, trip_id, body.link_access, members)
	saved = _public_sharing(body.link_access, members, mailer)
	new = {email: role for email, role in members.items() if email not in trip.members}
	if mailer is not None and new:
		link = f"{get_settings().site_url}/trip/{trip_id.lower()}"
		saved["mailed"] = send_invites(mailer, limits, user.email, trip.request, link, new)
	return saved


def _public_sharing(link_access: str, members: dict[str, str], mailer: Mailer | None) -> dict:
	return {
		"link_access": link_access,
		"members": [{"email": email, "role": role} for email, role in members.items()],
		"sends_mail": mailer is not None,
	}
