"""Make a trip from the home page form or a tour schedule, one short call at a time."""

from datetime import date, time
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from travel_agent.api.auth import User
from travel_agent.api.deps import (
	PLANNING_UNAVAILABLE,
	friendly_ai_error,
	get_job_store,
	get_limits,
	get_own_keys,
	get_places_store,
	get_quota,
	get_settings,
	get_trip_store,
	require_user,
)
from travel_agent.api.plan import MAX_DAYS, MAX_STOPS_PER_DAY, TOO_LONG
from travel_agent.config.settings import OwnKeys, Settings
from travel_agent.models.itinerary import Itinerary, ItineraryDay
from travel_agent.models.travel_preferences import Transport, TravelPreferences
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.countries import COUNTRIES, find_country, get_country
from travel_agent.services.destinations import UnknownDestination, UnsupportedCountry
from travel_agent.services.exchange_rate import rate_to_vnd
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.plan_edit import ensure_ids
from travel_agent.services.quota_service import ConsumeResult, QuotaService
from travel_agent.services.tour_import import sniff_image_format
from travel_agent.services.trip_codec import itinerary_from_dict, request_from_dict, request_to_dict
from travel_agent.services.trip_jobs import DONE, FAILED, JobStore, TripJob
from travel_agent.services.trip_store import TripStore, is_valid_trip_id
from travel_agent.services.usage_service import DailyLimits

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

NEXT_STEP = {"research": "places", "places": "plan", "plan": "routes", "routes": DONE, "stops": DONE}
MAX_TRIES = 3
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_TEXT = 20_000
UNSUPPORTED_COUNTRY = "App chưa hỗ trợ nước này."
UNKNOWN_PLACE = "Chưa rõ nơi này ở đâu. Bạn ghi thêm tên nước nhé, ví dụ Kyoto, Nhật Bản."
NO_TIME = "Với giờ bay này thì không còn lúc nào để đi chơi. Bạn xem lại giờ hạ cánh và giờ bay về nhé."
NO_TOUR_LEFT = "Hôm nay bạn đã dùng hết lượt hỏi AI miễn phí. Mai bạn gửi lại nhé, hoặc nhập key riêng để không giới hạn."
BAD_IMAGE = "Chỉ nhận ảnh png, jpg, webp tối đa 4 MB."


def get_steps(
	cfg: Annotated[Settings, Depends(get_settings)],
	places: Annotated[PlacesStore, Depends(get_places_store)],
	keys: Annotated[OwnKeys, Depends(get_own_keys)],
):
	"""Returns a function, so the AI libraries load only when a step really runs."""

	def load():
		from travel_agent.workflows.trip_steps import TripSteps

		return TripSteps(cfg.with_keys(keys), places)

	return load


Jobs = Annotated[JobStore, Depends(get_job_store)]
Quota = Annotated[QuotaService, Depends(get_quota)]
Steps = Annotated[object, Depends(get_steps)]
SignedIn = Annotated[User, Depends(require_user)]
Keys = Annotated[OwnKeys, Depends(get_own_keys)]


class PlanRequest(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	destination: Annotated[str, Field(min_length=1, max_length=100)]
	num_days: Annotated[int, Field(ge=1, le=14)]
	start_date: date
	pace: Literal["relaxed", "balanced", "packed"] = "balanced"
	# Left out: whatever is usual in that country.
	transport: Transport | None = None
	# Sent when the page already knows where the city is.
	country: Annotated[str | None, Field(max_length=2)] = None
	arrive_time: time | None = None
	leave_time: time | None = None


def _money(country_code: str) -> dict:
	currency = get_country(country_code).currency
	rate, day = rate_to_vnd(currency) or (None, "")
	return {"country": country_code, "currency": currency, "rate": rate, "rate_date": day}


def _guard(message: str, action, *args):
	try:
		return action(*args)
	except Exception as error:
		logger.warning("%s failed: %s", getattr(action, "__name__", "call"), type(error).__name__)
		raise HTTPException(503, message) from error


def _refund(quota: QuotaService, email: str) -> None:
	try:
		quota.refund(email)
	except Exception as error:
		logger.warning("refund failed: %s", type(error).__name__)


def _public(job: TripJob, busy: bool = False) -> dict:
	return {
		"id": job.id,
		"kind": job.state["kind"],
		"destination": job.state["request"]["destination"],
		"step": job.step,
		"busy": busy,
		"trip_id": job.state.get("trip_id"),
		"error": job.state.get("error"),
	}


def _mine(jobs: JobStore, job_id: str, user: User) -> TripJob:
	job = _guard(PLANNING_UNAVAILABLE, jobs.get, job_id.lower()) if is_valid_trip_id(job_id) else None
	if job is None or job.owner_email != user.email:
		raise HTTPException(404, "Không tìm thấy lịch đang lập này.")
	return job


@router.get("/quota")
def read_quota(quota: Quota, user: SignedIn) -> dict:
	left = {"remaining": _guard(PLANNING_UNAVAILABLE, quota.remaining, user.email), "weekly": quota.weekly_limit}
	if quota.days:
		today = min(left["remaining"], quota.days.left("plan", user.email))
		left |= {"today": today, "daily": quota.days.limits["plan"]}
	return left


@router.get("/jobs")
def list_jobs(jobs: Jobs, user: SignedIn) -> dict:
	return {"jobs": [_public(job) for job in _guard(PLANNING_UNAVAILABLE, jobs.unfinished, user.email)]}


def _request(body: PlanRequest, steps, keys: OwnKeys) -> TripRequest | JSONResponse:
	"""The trip that was asked for, or cities to choose from when a big country was typed."""
	stay = TravelPreferences(
		body.destination, body.num_days, body.start_date, arrive_time=body.arrive_time, leave_time=body.leave_time
	)
	if not any(stay.has_time(day) for day in range(1, body.num_days + 1)):
		raise HTTPException(422, NO_TIME)
	try:
		place = steps().resolve_destination(body.destination, body.country)
	except UnsupportedCountry as error:
		raise HTTPException(422, UNSUPPORTED_COUNTRY) from error
	except UnknownDestination as error:
		raise HTTPException(422, UNKNOWN_PLACE) from error
	except Exception as error:
		logger.warning("destination lookup failed: %s", type(error).__name__)
		raise HTTPException(503, friendly_ai_error(error, keys)) from error
	if place.choose:
		return JSONResponse({"country": get_country(place.country_code).name, "choose": list(place.choose)})
	usual = "motorbike" if place.country_code == "VN" else "transit"
	return TripRequest(**{**body.model_dump(), "transport": body.transport or usual, **_money(place.country_code)})


@router.post("/trips/empty", status_code=201)
def start_empty(
	body: PlanRequest, steps: Steps, trips: Annotated[TripStore, Depends(get_trip_store)], user: SignedIn, keys: Keys
):
	"""A trip without stops, to plan by hand. Answers 200 with cities to choose from, like start_plan."""
	request = _request(body, steps, keys)
	if isinstance(request, JSONResponse):
		return request
	days = [ItineraryDay(day_number=number, title="", activities=[]) for number in range(1, body.num_days + 1)]
	return {"id": _guard("Chưa tạo được chuyến đi, thử lại sau nhé.", trips.create, request, Itinerary(days=days), "web", user.email)}


@router.post("/jobs", status_code=201)
def start_plan(body: PlanRequest, jobs: Jobs, steps: Steps, quota: Quota, user: SignedIn, keys: Keys):
	"""Answers 200 with cities to choose from, and starts nothing, when a big country was typed."""
	request = _request(body, steps, keys)
	if isinstance(request, JSONResponse):
		return request
	own = keys.complete
	taken = None if own else _guard(PLANNING_UNAVAILABLE, quota.consume, user.email)
	if taken is ConsumeResult.DAY_LIMIT:
		raise HTTPException(
			429,
			"Hôm nay bạn đã dùng hết lượt AI lập lịch miễn phí, mai có lượt mới. Tự xếp lịch thì lúc nào cũng được.",
		)
	if taken is ConsumeResult.USER_LIMIT:
		raise HTTPException(429, "Bạn đã dùng hết lượt miễn phí tuần này. Lượt mới có vào thứ Hai.")
	if taken is ConsumeResult.GLOBAL_LIMIT:
		raise HTTPException(429, "Hôm nay app đã hết lượt miễn phí chung. Bạn quay lại vào ngày mai nhé.")
	try:
		state = {"kind": "plan", "request": request_to_dict(request), "own_keys": own}
		job_id = jobs.create(user.email, "research", state)
	except Exception as error:
		logger.warning("job create failed: %s", type(error).__name__)
		if not own:
			_refund(quota, user.email)
		raise HTTPException(503, PLANNING_UNAVAILABLE) from error
	return {"id": job_id}


@router.post("/jobs/tour", status_code=201)
def start_tour(
	jobs: Jobs,
	steps: Steps,
	user: SignedIn,
	keys: Keys,
	limits: Annotated[DailyLimits, Depends(get_limits)],
	start_date: Annotated[date, Form()],
	text: Annotated[str, Form(max_length=MAX_TEXT)] = "",
	image: Annotated[UploadFile | None, File()] = None,
	transport: Annotated[Transport, Form()] = "car",
) -> dict:
	"""Reads the schedule right away, so the picture never has to be stored."""
	picture = None
	if image is not None:
		data = image.file.read(MAX_IMAGE_BYTES + 1)
		kind = sniff_image_format(data)
		if kind is None or len(data) > MAX_IMAGE_BYTES:
			raise HTTPException(422, BAD_IMAGE)
		picture = (data, kind)
	if picture is None and not text.strip():
		raise HTTPException(422, "Hãy chọn ảnh hoặc dán chữ của lịch tour.")
	# Reading a schedule is one question to the AI, so it counts as one.
	free = not keys.gemini
	if free and not limits.take("chat", user.email):
		raise HTTPException(429, NO_TOUR_LEFT)
	try:
		schedule = steps().read_tour(text.strip(), picture)
	except Exception as error:
		if free:
			limits.give_back("chat", user.email)
		logger.warning("tour read failed: %s", type(error).__name__)
		raise HTTPException(503, friendly_ai_error(error, keys)) from error
	if not schedule.stops:
		raise HTTPException(422, "Chưa đọc được điểm dừng nào. Bạn thử ảnh rõ hơn, hoặc dán chữ của lịch tour.")
	if not schedule.city:
		raise HTTPException(422, "Chưa rõ tour này ở đâu. Bạn ghi thêm tên thành phố vào ô chữ rồi gửi lại nhé.")
	named = find_country(schedule.city)
	country_code = named.code if named else schedule.country_code.strip().upper() or "VN"
	if country_code not in COUNTRIES:
		raise HTTPException(422, UNSUPPORTED_COUNTRY)
	per_day: dict[int, int] = {}
	for stop in schedule.stops:
		stop.day = max(1, stop.day)
		per_day[stop.day] = per_day.get(stop.day, 0) + 1
	if max(per_day) > MAX_DAYS or max(per_day.values()) > MAX_STOPS_PER_DAY:
		raise HTTPException(422, TOO_LONG)
	request = TripRequest(schedule.city[:100], max(per_day), start_date, transport=transport, **_money(country_code))
	state = {
		"kind": "tour",
		"request": request_to_dict(request),
		"stops": [stop.model_dump() for stop in schedule.stops],
	}
	return {"id": _guard(PLANNING_UNAVAILABLE, jobs.create, user.email, "stops", state)}


@router.get("/jobs/{job_id}")
def read_job(job_id: str, jobs: Jobs, user: SignedIn) -> dict:
	return _public(_mine(jobs, job_id, user))


@router.post("/jobs/{job_id}/run")
def run_job(
	job_id: str,
	jobs: Jobs,
	steps: Steps,
	quota: Quota,
	trips: Annotated[TripStore, Depends(get_trip_store)],
	user: SignedIn,
	keys: Keys,
) -> dict:
	"""Do the next step. The browser calls this until the step is "done" or "failed"."""
	job = _mine(jobs, job_id, user)
	if job.step in (DONE, FAILED):
		return _public(job)
	own = job.state.get("own_keys", False)
	if own and not keys.complete:
		# This trip did not use a free run, so the shared keys may not finish it.
		raise HTTPException(422, "Lịch này đang lập bằng key riêng. Bạn nhập lại key ở trang Key riêng rồi thử lại nhé.")
	claimed = _guard(PLANNING_UNAVAILABLE, jobs.claim, job)
	if claimed is None:
		return _public(job, busy=True)
	job = claimed

	def finish(step: str, state: dict) -> dict:
		saved = _guard(PLANNING_UNAVAILABLE, jobs.finish, job, step, state)
		if saved and step == FAILED and state["kind"] == "plan" and not own:
			_refund(quota, user.email)
		# When a newer call took over, its result counts instead of this one.
		return read_job(job_id, jobs, user)

	def fail(message: str) -> dict:
		return finish(FAILED, {"kind": job.state["kind"], "request": job.state["request"], "error": message})

	if job.tries > MAX_TRIES:
		return fail("Lập lịch lâu quá nên đã dừng. Bạn thử lại nhé.")
	try:
		state = steps().run(job.step, job.state)
	except Exception as error:
		logger.warning("job step %s failed: %s", job.step, type(error).__name__)
		again = getattr(error, "state", None)
		if again is not None and job.tries < MAX_TRIES:
			return finish(job.step, again)
		return fail(friendly_ai_error(error.__cause__ or error, keys))

	step = NEXT_STEP[job.step]
	if step != DONE:
		return finish(step, state)
	request, itinerary = request_from_dict(state["request"]), itinerary_from_dict(state["itinerary"])
	try:
		trip_id = trips.create(request, ensure_ids(itinerary), "web", user.email)
	except Exception as error:
		# The last step is short, so it simply runs again.
		logger.warning("trip save failed: %s", type(error).__name__)
		if job.tries < MAX_TRIES:
			return finish(job.step, job.state)
		return fail("Chưa lưu được chuyến đi. Bạn thử lại sau nhé.")
	return finish(DONE, {"kind": state["kind"], "request": state["request"], "trip_id": trip_id})
