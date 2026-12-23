"""Look for a hotel or a flight for a trip."""

from dataclasses import asdict
from datetime import date, datetime, timedelta
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from travel_agent.api.deps import get_limits, get_own_keys, get_settings
from travel_agent.api.trips import SignedIn, Store, _editable
from travel_agent.config.settings import OwnKeys, Settings
from travel_agent.services.open_places import stays_near
from travel_agent.services.quota_service import VN_TZ
from travel_agent.services.travel_search_service import TravelSearchError, TravelSearchService
from travel_agent.services.usage_service import DailyLimits

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/trips/{trip_id}")

MAX_NIGHTS = 30
NOT_NOW = "Chưa tìm được lúc này. Bạn thử lại sau, hoặc mở các trang tìm phòng, tìm vé ở trên."
NONE_LEFT = "Hôm nay bạn đã xem giá trong app hết lượt miễn phí. Mai xem tiếp được, hoặc mở các trang tìm phòng, tìm vé ở trên."

Airport = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
People = Annotated[int, Field(ge=1, le=9)]


class StaySearch(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	check_in: date
	check_out: date
	people: People
	# Part of the city, or whatever else narrows it down: "gần chợ Bến Thành".
	area: Annotated[str, Field(max_length=80)] = ""


class FlightSearch(BaseModel):
	model_config = ConfigDict(extra="forbid")

	departure: Airport
	arrival: Airport
	leave: date
	back: date | None = None
	people: People
	# Of the flight there that was chosen, to look for the ways back.
	token: Annotated[str, Field(max_length=4000)] = ""


def get_travel_search(
	cfg: Annotated[Settings, Depends(get_settings)], keys: Annotated[OwnKeys, Depends(get_own_keys)]
) -> TravelSearchService | None:
	key = cfg.with_keys(keys).serpapi_api_key
	return TravelSearchService(key) if key else None


Search = Annotated[TravelSearchService | None, Depends(get_travel_search)]


class Counted:
	"""Asks Google and counts it, except with a key of one's own."""

	def __init__(
		self,
		search: Search,
		user: SignedIn,
		limits: Annotated[DailyLimits, Depends(get_limits)],
		keys: Annotated[OwnKeys, Depends(get_own_keys)],
	):
		self.search, self.user, self.limits, self.free = search, user, limits, not keys.serpapi

	def __call__(self, look) -> list[dict]:
		if self.search is None:
			raise HTTPException(503, NOT_NOW)
		if self.free and not self.limits.take("search", self.user.email):
			raise HTTPException(429, NONE_LEFT)
		try:
			found = look(self.search)
		except TravelSearchError as error:
			if self.free:
				self.limits.give_back("search", self.user.email)
			raise HTTPException(503, NOT_NOW) from error
		return [{key: value for key, value in asdict(item).items() if value is not None} for item in found]


Google = Annotated[Counted, Depends()]


def _check_future(day: date) -> None:
	if day < datetime.now(VN_TZ).date():
		raise HTTPException(422, "Ngày này đã qua, bạn chọn ngày khác nhé.")


@router.post("/stays")
def find_stays(trip_id: str, body: StaySearch, store: Store, google: Google, user: SignedIn) -> dict:
	trip = _editable(store, trip_id, user)
	_check_future(body.check_in)
	if not timedelta(0) < body.check_out - body.check_in <= timedelta(days=MAX_NIGHTS):
		raise HTTPException(422, f"Ngày trả phòng phải sau ngày nhận phòng, tối đa {MAX_NIGHTS} đêm.")
	where = f"{body.area} {trip.request.destination}".strip()
	return {"stays": google(lambda search: search.search_hotels(where, body.check_in, body.check_out, body.people))}


@router.get("/open-stays")
def open_stays(trip_id: str, store: Store, user: SignedIn) -> dict:
	"""From open data that comes with the app, so it costs nothing."""
	trip = _editable(store, trip_id, user)
	stops = [
		(stop.lat, stop.lon) for day in trip.itinerary.days for stop in day.activities if stop.lat is not None and stop.lon is not None
	]
	return {"stays": stays_near(trip.request.destination, stops)}


@router.post("/flights")
def find_flights(trip_id: str, body: FlightSearch, store: Store, google: Google, user: SignedIn) -> dict:
	_editable(store, trip_id, user)
	_check_future(body.leave)
	if body.back and body.back < body.leave:
		raise HTTPException(422, "Ngày về đang trước ngày đi.")
	if body.departure == body.arrival:
		raise HTTPException(422, "Nơi đi và nơi đến đang là một sân bay.")
	return {
		"flights": google(
			lambda search: search.search_flights(
				body.departure, body.arrival, body.leave, body.back, adults=body.people, departure_token=body.token
			),
		)
	}
