"""Making a trip step by step, reading tour schedules, listing and deleting trips."""

from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from travel_agent.agents import llm as llm_module
from travel_agent.agents.llm import OutOfTime, StructuredLLM
from travel_agent.api import deps, jobs as jobs_api
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.config.settings import Settings
from travel_agent.models.chat_schemas import TourStop
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.llm_schemas import ResearchFindings, ResearchPlace
from travel_agent.models.place import Place
from travel_agent.services.destinations import Destination, UnknownDestination, UnsupportedCountry
from travel_agent.services.places_store import InMemoryPlacesStore
from travel_agent.services.plan_builder import Candidate
from travel_agent.services.quota_service import InMemoryQuotaStore, QuotaService
from travel_agent.services.tour_import import TourSchedule
from travel_agent.services.trip_codec import itinerary_to_dict
from travel_agent.services.trip_jobs import InMemoryJobStore, SupabaseJobStore
from travel_agent.services.trip_store import InMemoryTripStore, SupabaseTripStore
from travel_agent.workflows.trip_steps import TripSteps, UnfinishedStep

ME, OTHER = "me@x.com", "other@x.com"
FORM = {"destination": " Huế ", "num_days": 2, "start_date": "2027-01-10", "pace": "relaxed", "transport": "car"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
ITINERARY = Itinerary(days=[ItineraryDay(day_number=1, title="", activities=[ItineraryActivity(1, "Đại Nội")])])


class FakeSteps:
	"""Stands in for the AI and Google Maps. `plan` holds what each run of a step does."""

	def __init__(self):
		self.ran, self.plan, self.schedule, self.seen = [], {}, TourSchedule(), None
		self.where, self.hint = Destination("Huế", "VN"), None

	def run(self, step, state):
		self.ran.append(step)
		outcome = (self.plan.get(step) or [None]).pop(0) if self.plan.get(step) else None
		if outcome:
			raise outcome
		if step in ("plan", "stops"):
			return {**state, "itinerary": itinerary_to_dict(ITINERARY)}
		return {**state, step: "ok"}

	def resolve_destination(self, text, hint=None):
		self.hint = hint
		if isinstance(self.where, Exception):
			raise self.where
		return self.where

	def read_tour(self, text, image):
		self.seen = (text, image)
		if isinstance(self.schedule, Exception):
			raise self.schedule
		return self.schedule


class Api:
	def __init__(self):
		self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
		self.jobs = InMemoryJobStore(clock=lambda: self.now)
		self.trips, self.steps = InMemoryTripStore(), FakeSteps()
		self.quota = QuotaService(InMemoryQuotaStore(), weekly_limit=2, daily_limit=100)
		self.http = TestClient(app)

	def call(self, method, path, body=None, who=ME, **kwargs):
		app.dependency_overrides[deps.optional_user] = lambda: User("id", who) if who else None
		return self.http.request(method, f"/api{path}", json=body, **kwargs)

	def start(self, **changes):
		return self.call("POST", "/jobs", {**FORM, **changes}).json()["id"]

	def run(self, job, who=ME):
		return self.call("POST", f"/jobs/{job}/run", who=who).json()

	def left(self):
		return self.quota.remaining(ME)


@pytest.fixture
def api(monkeypatch):
	monkeypatch.setattr(jobs_api, "rate_to_vnd", lambda currency: None if currency == "VND" else (20000.0, "2027-01-01"))
	made = Api()
	app.dependency_overrides |= {
		deps.get_job_store: lambda: made.jobs,
		deps.get_trip_store: lambda: made.trips,
		deps.get_quota: lambda: made.quota,
		jobs_api.get_steps: lambda: lambda: made.steps,
	}
	yield made
	app.dependency_overrides.clear()


def test_a_trip_is_made_one_step_per_call(api):
	job = api.start()
	assert api.left() == 1
	assert [api.run(job)["step"] for _ in range(3)] == ["places", "plan", "routes"]
	assert api.call("GET", "/jobs").json()["jobs"][0]["destination"] == "Huế"
	last = api.run(job)
	assert last["step"] == "done" and api.steps.ran == ["research", "places", "plan", "routes"]
	trip = api.trips.load(last["trip_id"])
	assert (trip.owner_email, trip.request.num_days, trip.request.pace) == (ME, 2, "relaxed")
	assert trip.itinerary.days[0].activities[0].id
	assert api.call("GET", "/jobs").json()["jobs"] == []
	# Asking again does not make a second trip.
	assert api.run(job)["trip_id"] == last["trip_id"]
	assert len(api.trips.list_for(ME)) == 1


@pytest.mark.parametrize(
	"wrong",
	[{"destination": "  "}, {"destination": "x" * 101}, {"num_days": 0}, {"num_days": 15}, {"pace": "fast"}, {"start_date": ""}],
)
def test_wrong_form_costs_nothing(api, wrong):
	assert api.call("POST", "/jobs", {**FORM, **wrong}).status_code == 422
	assert api.left() == 2


def request_of(api, **changes):
	form = {key: value for key, value in {**FORM, **changes}.items() if value is not ...}
	answer = api.call("POST", "/jobs", form)
	assert answer.status_code == 201, answer.text
	return api.jobs.get(answer.json()["id"]).state["request"]


@pytest.mark.parametrize("left_out", [..., None])
def test_a_trip_abroad_gets_its_money_and_the_metro(api, left_out):
	api.steps.where = Destination("Singapore", "SG")
	made = request_of(api, destination="Singapore", transport=left_out, arrive_time="10:30", leave_time="15:00")
	assert (made["country"], made["currency"], made["rate"], made["rate_date"]) == ("SG", "SGD", 20000.0, "2027-01-01")
	assert (made["transport"], made["arrive_time"], made["leave_time"]) == ("transit", "10:30", "15:00")


def test_a_trip_at_home_stays_as_it_was(api):
	made = request_of(api, transport=..., country="VN")
	assert (made["country"], made["currency"], made["rate"], made["transport"]) == ("VN", "VND", None, "motorbike")
	assert api.steps.hint == "VN"


def test_the_chosen_way_of_travelling_wins(api):
	api.steps.where = Destination("Bali", "ID")
	assert request_of(api, destination="Bali", transport="motorbike")["transport"] == "motorbike"


def test_a_big_country_asks_for_a_city_and_costs_nothing(api):
	api.steps.where = Destination("Nhật Bản", "JP", ("Tokyo", "Osaka"))
	answer = api.call("POST", "/jobs", {**FORM, "destination": "Nhật Bản"})
	assert answer.status_code == 200 and answer.json() == {"country": "Nhật Bản", "choose": ["Tokyo", "Osaka"]}
	assert api.left() == 2 and api.call("GET", "/jobs").json()["jobs"] == []


@pytest.mark.parametrize(
	"error,status,says",
	[
		(UnsupportedCountry(), 422, "chưa hỗ trợ"),
		(UnknownDestination(), 422, "Mình chưa tìm thấy nơi nào tên “Huế”."),
		(RuntimeError("HTTP 503: secret"), 503, "Gemini"),
	],
)
def test_a_place_that_cannot_be_planned_costs_nothing(api, error, status, says):
	api.steps.where = error
	answer = api.call("POST", "/jobs", FORM)
	assert answer.status_code == status and says in answer.json()["detail"] and "secret" not in answer.text
	assert api.left() == 2


@pytest.mark.parametrize("path", ["/jobs", "/trips/empty"])
@pytest.mark.parametrize("typed", ["Nick, Nhật Bản", "{x}", "100% %s {x}"])
def test_unknown_place_message_quotes_what_was_typed(api, path, typed):
	api.steps.where = UnknownDestination(typed)
	answer = api.call("POST", path, {**FORM, "destination": f" {typed} "})
	expected = f"Mình chưa tìm thấy nơi nào tên “{typed}”. Bạn xem lại tên, hoặc ghi rõ hơn nhé, ví dụ Kyoto, Nhật Bản."
	assert answer.status_code == 422 and answer.json()["detail"] == expected
	assert api.left() == 2 and api.trips.list_for(ME) == []


def test_flights_that_leave_no_time_at_all_cost_nothing(api):
	form = {**FORM, "num_days": 1, "arrive_time": "10:30", "leave_time": "15:00"}
	answer = api.call("POST", "/jobs", form)
	assert answer.status_code == 422 and "giờ bay" in answer.json()["detail"]
	assert api.call("GET", "/quota").json()["remaining"] == 2
	assert api.call("POST", "/jobs", {**form, "leave_time": "22:00"}).status_code == 201


def test_quota_is_enforced_and_shown(api):
	api.start(), api.start()
	refused = api.call("POST", "/jobs", FORM)
	assert refused.status_code == 429 and "thứ Hai" in refused.json()["detail"]
	assert api.call("GET", "/quota").json() == {"remaining": 0, "weekly": 2}


def test_a_job_that_could_not_be_stored_is_refunded(api, monkeypatch):
	monkeypatch.setattr(api.jobs, "create", lambda *_: 1 / 0)
	assert api.call("POST", "/jobs", FORM).status_code == 503
	assert api.left() == 2


def test_a_hopeless_step_fails_once_and_is_refunded(api):
	api.steps.plan["research"] = [RuntimeError("HTTP 429: secret provider text")]
	job = api.start()
	failed = api.run(job)
	assert failed["step"] == "failed" and "hết lượt" in failed["error"] and "secret" not in failed["error"]
	assert api.left() == 2
	api.run(job)
	assert api.left() == 2 and api.steps.ran == ["research"]


def test_an_unfinished_step_runs_again_with_what_it_learned(api):
	job = api.start()
	state = api.jobs.get(job).state
	api.steps.plan["research"] = [UnfinishedStep({**state, "used_fallback": True})]
	assert api.run(job)["step"] == "research"
	assert api.jobs.get(job).state["used_fallback"] is True
	assert api.run(job)["step"] == "places"
	assert api.jobs.get(job).tries == 0


def test_an_unfinished_step_gives_up_after_three_tries(api):
	job = api.start()
	state = api.jobs.get(job).state
	api.steps.plan["research"] = [UnfinishedStep(state) for _ in range(5)]
	assert [api.run(job)["step"] for _ in range(3)] == ["research", "research", "failed"]
	assert api.left() == 2


def test_two_open_pages_do_not_work_on_the_same_step(api):
	job = api.start()
	api.jobs.claim(api.jobs.get(job))
	assert api.run(job)["busy"] is True and api.steps.ran == []
	# The first call was cut off, so its step runs again later.
	api.now += timedelta(minutes=6)
	assert api.run(job)["step"] == "places"


def test_a_step_that_keeps_getting_cut_off_ends(api):
	job = api.start()
	for _ in range(3):
		api.jobs.claim(api.jobs.get(job))
		api.now += timedelta(minutes=6)
	assert api.run(job)["step"] == "failed"
	assert api.left() == 2 and api.steps.ran == []


def test_a_late_call_cannot_save_over_a_newer_one(api):
	job = api.start()
	late = api.jobs.claim(api.jobs.get(job))
	api.now += timedelta(minutes=6)
	api.run(job)
	assert api.jobs.finish(late, "failed", {}) is False
	assert api.jobs.get(job).step == "places"


def test_a_trip_that_could_not_be_saved_is_tried_again(api, monkeypatch):
	job = api.start()
	for _ in range(3):
		api.run(job)
	with monkeypatch.context() as broken:
		broken.setattr(api.trips, "create", lambda *_: 1 / 0)
		assert api.run(job)["step"] == "routes"
	assert api.run(job)["step"] == "done"


@pytest.mark.parametrize("method,path", [("GET", ""), ("POST", "/run")])
def test_jobs_are_private(api, method, path):
	job = api.start()
	assert api.call(method, f"/jobs/{job}{path}", who=OTHER).status_code == 404
	assert api.call(method, f"/jobs/{job}{path}", who=None).status_code == 401
	assert api.call(method, f"/jobs/nonsense{path}").status_code == 404


def send_tour(api, text="", image=None, who=ME):
	app.dependency_overrides[deps.optional_user] = lambda: User("id", who) if who else None
	files = {"image": ("tour.jpg", image, "image/jpeg")} if image else None
	return api.http.post("/api/jobs/tour", data={"text": text, "start_date": "2027-02-01"}, files=files)


def test_a_tour_picture_becomes_a_trip(api):
	api.steps.schedule = TourSchedule(city="Đà Nẵng", stops=[TourStop(day=0, name="Bà Nà"), TourStop(day=2, name="Hội An")])
	started = send_tour(api, "ghi chú", PNG)
	assert started.status_code == 201 and api.steps.seen == ("ghi chú", (PNG, "png"))
	done = api.run(started.json()["id"])
	request = api.trips.load(done["trip_id"]).request
	assert (request.destination, request.num_days, request.start_date.isoformat()) == ("Đà Nẵng", 2, "2027-02-01")
	assert api.left() == 2
	assert request.transport == "car"


def test_a_tour_can_be_checked_for_another_way_of_travelling(api):
	api.steps.schedule = TourSchedule(city="Đà Lạt", stops=[TourStop(name="Hồ Xuân Hương")])
	app.dependency_overrides[deps.optional_user] = lambda: User("id", ME)
	send = lambda way: api.http.post("/api/jobs/tour", data={"text": "x", "start_date": "2027-02-01", "transport": way})
	assert send("rocket").status_code == 422
	done = api.run(send("motorbike").json()["id"])
	assert api.trips.load(done["trip_id"]).request.transport == "motorbike"


@pytest.mark.parametrize("city,code,country", [("Singapore", "", "SG"), ("Tokyo", "jp", "JP"), ("Huế", "", "VN")])
def test_a_tour_abroad_knows_its_country(api, city, code, country):
	api.steps.schedule = TourSchedule(city=city, country_code=code, stops=[TourStop(name="A")])
	made = api.jobs.get(send_tour(api, "x").json()["id"]).state["request"]
	assert made["country"] == country and (made["rate"] is None) == (country == "VN")


@pytest.mark.parametrize(
	"text,image,schedule,says",
	[
		("x", None, TourSchedule(city="Thượng Hải", country_code="CN", stops=[TourStop(name="A")]), "chưa hỗ trợ"),
		("", None, TourSchedule(), "chọn ảnh"),
		("", b"GIF89a", TourSchedule(), "4 MB"),
		("", PNG + b"0" * jobs_api.MAX_IMAGE_BYTES, TourSchedule(), "4 MB"),
		("x", None, TourSchedule(city="Huế"), "điểm dừng"),
		("x", None, TourSchedule(stops=[TourStop(name="A")]), "ở đâu"),
		("x", None, TourSchedule(city="Huế", stops=[TourStop(name="A", day=400)]), "quá dài"),
		("x", None, TourSchedule(city="Huế", stops=[TourStop(name="A")] * 26), "quá dài"),
	],
)
def test_tours_that_cannot_be_used(api, text, image, schedule, says):
	api.steps.schedule = schedule
	answer = send_tour(api, text, image)
	assert answer.status_code == 422 and says in answer.json()["detail"]


def test_tour_needs_sign_in_and_hides_provider_errors(api):
	assert send_tour(api, "x", who=None).status_code == 401
	api.steps.schedule = RuntimeError("HTTP 503: secret")
	answer = send_tour(api, "x")
	assert answer.status_code == 503 and "secret" not in answer.text


def test_my_trips_lists_mine_and_shared(api):
	from datetime import date
	from travel_agent.models.trip_request import TripRequest

	def add(name, owner, members=None):
		made = api.trips.create(TripRequest(name, 3, date(2027, 1, 1)), ITINERARY, "web", owner)
		api.trips.set_sharing(made, "none", members or {})
		return made

	mine = add("Huế", ME)
	add("Lạ", OTHER), add("Cũ", None, {ME: "edit"})
	shared = add("Đà Lạt", OTHER, {ME: "view"})
	listed = {trip["id"]: trip for trip in api.call("GET", "/trips").json()["trips"]}
	assert set(listed) == {mine, shared}
	assert listed[mine]["role"] == "owner" and "owner" not in listed[mine]
	assert (listed[shared]["role"], listed[shared]["owner"]) == ("view", OTHER)
	assert api.call("GET", "/trips", who=None).status_code == 401

	assert api.call("DELETE", f"/trips/{shared}").status_code == 403
	assert api.call("DELETE", f"/trips/{mine}", who=None).status_code in (401, 403)
	assert api.call("DELETE", f"/trips/{mine}").status_code == 200
	assert api.call("GET", f"/trips/{mine}").status_code == 404


def test_a_browser_only_trip_can_be_kept(api):
	body = {"request": {**FORM, "destination": "Vũng Tàu"}, "itinerary": itinerary_to_dict(ITINERARY)}
	made = api.call("POST", "/trips", body)
	assert made.status_code == 201
	assert api.trips.load(made.json()["id"]).owner_email == ME
	assert api.call("POST", "/trips", body, who=None).status_code == 401
	body["itinerary"] = {"days": [{"day_number": n, "activities": []} for n in range(31)]}
	assert api.call("POST", "/trips", body).status_code == 422
	body["itinerary"] = {"days": [{"day_number": 1, "title": "x" * 600_000}]}
	assert api.call("POST", "/trips", body).status_code == 422


# ---------- the real steps ----------


class FakeGraph:
	def __init__(self, config, places_store):
		self.seen = {}

	def _research(self, state):
		return {"research": ResearchFindings(places=[ResearchPlace(name="A", kind="food")]), "notices": ["n"]}

	def _collect_places(self, state):
		assert state["research"].places[0].name == "A"
		place = Place("p1", "A", "food", "Huế", 1.0, 2.0)
		return {"candidates": [Candidate("P1", "A", "food", place), Candidate("P2", "B", "sight")]}

	def _plan_itinerary(self, state):
		assert state["candidates"][0].place.lat == 1.0 and state["candidates"][1].place is None
		assert state["notices"] == ["n"] and state["preferences"].pace == "relaxed"
		self.llm.used_fallback = True
		return {"itinerary": ITINERARY}

	def _optimize_routes(self, state):
		assert state["itinerary"].days[0].activities[0].title == "Đại Nội"
		return {"itinerary": state["itinerary"]}


def make_state():
	return {"kind": "plan", "request": {**FORM, "destination": "Huế"}}


def test_steps_pass_everything_on_as_json():
	steps, state = TripSteps(Settings(), InMemoryPlacesStore(), FakeGraph), make_state()
	for step in ("research", "places", "plan", "routes"):
		state = json.loads(json.dumps(steps.run(step, state)))
	assert state["used_fallback"] is True
	assert state["itinerary"]["days"][0]["activities"][0]["title"] == "Đại Nội"


@pytest.mark.parametrize("error,fallback", [(OutOfTime("x", use_fallback=True), True), (ValueError("bad"), False)])
def test_steps_that_may_work_next_time(monkeypatch, error, fallback):
	def broken(self, state):
		raise error

	monkeypatch.setattr(FakeGraph, "_research", broken)
	with pytest.raises(UnfinishedStep) as caught:
		TripSteps(Settings(), InMemoryPlacesStore(), FakeGraph).run("research", make_state())
	assert caught.value.state["used_fallback"] is fallback


def test_tour_stops_use_saved_places_before_google(monkeypatch):
	places = InMemoryPlacesStore()
	places.upsert([Place("p1", "Chùa Thiên Mụ", "sight", "Huế", 16.4, 107.5)])
	asked = []

	def lookup(self, name, city, category, near=None):
		asked.append(name)
		if name == "Hỏng":
			raise RuntimeError
		return Place("p2", name, category, city, 16.5, 107.6)

	monkeypatch.setattr("travel_agent.workflows.trip_steps.MapsSearchService.lookup_place", lookup)
	stops = [{"name": n, "day": d, "time": "", "note": ""} for n, d in [("Chùa Thiên Mụ", 1), ("Quán Lạ", 1), ("Hỏng", 2)]]
	state = {**make_state(), "kind": "tour", "stops": stops}
	days = TripSteps(Settings(serpapi_api_key="k"), places).run("stops", state)["itinerary"]["days"]
	assert sorted(asked) == ["Hỏng", "Quán Lạ"]
	assert [a.get("place_id") for a in days[0]["activities"]] == ["p1", "p2"]
	assert "place_id" not in days[1]["activities"][0]
	assert "p2" in places.get_many(["p2"])


def test_tour_stops_are_called_by_their_place_and_checked():
	places = InMemoryPlacesStore()
	hours = {day: "08:00–17:00" for day in ("thứ hai", "thứ ba", "thứ tư", "thứ năm", "thứ sáu", "thứ bảy", "chủ nhật")}
	places.upsert([Place("p1", "Chùa Thiên Mụ", "sight", "Huế", 16.4, 107.5, address="12 Kim Long", hours=hours)])
	state = {**make_state(), "kind": "tour", "stops": [{"name": "Chùa Thiên Mụ", "day": 1, "time": "20:00", "note": ""}]}
	[day, *_] = TripSteps(Settings(), places).run("stops", state)["itinerary"]["days"]
	assert day["activities"][0]["location"] == "Chùa Thiên Mụ" and day["activities"][0]["start_time"] == "20:00"
	assert any("đóng cửa lúc 20:00" in warning for warning in day["warnings"])


class ClosedGraph(FakeGraph):
	def _optimize_routes(self, state):
		stops = [
			ItineraryActivity(1, "Chơi cả buổi sáng", location="Lăng Tự Đức", start_time=time(6, 30), place_id="p1"),
			ItineraryActivity(1, "Đại Nội", start_time=time(10, 0), place_id="p2"),
		]
		day = ItineraryDay(1, activities=stops, warnings=["Buổi sáng đi đường khoảng 2 giờ"])
		return {"itinerary": Itinerary(days=[day], start_date=state["preferences"].start_date)}


def test_a_new_plan_says_which_places_are_closed():
	places = InMemoryPlacesStore()
	hours = {day: "08:00–17:00" for day in ("thứ hai", "thứ ba", "thứ tư", "thứ năm", "thứ sáu", "thứ bảy", "chủ nhật")}
	places.upsert([Place(f"p{i}", "x", "sight", "Huế", 16.4, 107.5, hours=hours) for i in (1, 2)])
	[day] = TripSteps(Settings(), places, ClosedGraph).run("routes", make_state())["itinerary"]["days"]
	assert day["warnings"] == [
		"Buổi sáng đi đường khoảng 2 giờ",
		"Lăng Tự Đức đóng cửa lúc 06:30, tới 08:00 mới mở",
	]
	assert [stop["start_time"] for stop in day["activities"]] == ["06:30", "10:00"]


def test_a_new_plan_is_kept_when_the_opening_hours_cannot_be_read(monkeypatch):
	def broken(self, place_ids):
		raise httpx.ConnectError("x")

	monkeypatch.setattr(InMemoryPlacesStore, "get_many", broken)
	[day] = TripSteps(Settings(), InMemoryPlacesStore(), ClosedGraph).run("routes", make_state())["itinerary"]["days"]
	assert day["warnings"] == ["Buổi sáng đi đường khoảng 2 giờ"]


def test_a_tour_offers_other_known_places_of_the_city():
	places = InMemoryPlacesStore()
	places.upsert([Place(f"p{i}", name, "sight", "Huế", 16.4, 107.5, rating=4.5) for i, name in enumerate(["Đại Nội", "Lăng Tự Đức"])])
	state = {**make_state(), "kind": "tour", "stops": [{"name": "Đại Nội", "day": 1, "time": "", "note": ""}]}
	itinerary = TripSteps(Settings(), places).run("stops", state)["itinerary"]
	assert [option["name"] for option in itinerary["options"]] == ["Lăng Tự Đức"]


# ---------- time limit of the AI calls ----------


class Clock:
	def __init__(self):
		self.now = 0.0

	def __call__(self):
		return self.now


def slow_llm(monkeypatch, budget, *, error="HTTP 503: overloaded"):
	clock, calls = Clock(), []
	config = Settings(llm_api_key="k")

	def invoke(self, prompt, schema, *, model_id, read_timeout, **_):
		calls.append((model_id == config.llm_model, read_timeout))
		clock.now += read_timeout
		return None, error, None

	monkeypatch.setattr(llm_module.StructuredLLM, "_invoke_once", invoke)
	sleep = lambda seconds: setattr(clock, "now", clock.now + seconds)
	return StructuredLLM(config, sleep=sleep, budget=budget, clock=clock), clock, calls


def test_ai_calls_stay_within_the_time_limit(monkeypatch):
	llm, clock, calls = slow_llm(monkeypatch, 220)
	with pytest.raises(OutOfTime) as caught:
		llm.run("p", ResearchFindings, step="x", deadline=60)
	assert clock.now <= 220 and all(primary for primary, _ in calls)
	assert caught.value.use_fallback is True


def test_the_next_call_goes_straight_to_the_other_model(monkeypatch):
	llm, clock, calls = slow_llm(monkeypatch, 220)
	llm.used_fallback = True
	with pytest.raises(RuntimeError):
		llm.run("p", ResearchFindings, step="x", deadline=60)
	assert calls[0] == (False, 180) and clock.now <= 220


def test_without_a_limit_nothing_changes(monkeypatch):
	llm, _, calls = slow_llm(monkeypatch, None)
	with pytest.raises(RuntimeError):
		llm.run("p", ResearchFindings, step="x", deadline=60)
	# The first model, the second one, and then the slow one.
	assert calls == [(True, 60)] * 4 + [(False, 60)] * 2 + [(False, 180)]


# ---------- Supabase requests ----------


def recorder(rows):
	sent = []

	def answer(request):
		sent.append(request)
		return httpx.Response(200, json=rows(request) if callable(rows) else rows)

	return sent, httpx.MockTransport(answer)


ROW = {"id": "j1", "owner_email": ME, "step": "plan", "state": {}, "claims": 4, "tries": 1, "busy_until": None}


def test_supabase_jobs_claim_and_finish_only_their_own_turn():
	sent, transport = recorder([ROW])
	store = SupabaseJobStore("https://x.supabase.co", "k", transport=transport)
	job = store.get("j1")
	claimed = store.claim(job)
	assert sent[-1].url.params["claims"] == "eq.4" and json.loads(sent[-1].content)["claims"] == 5
	assert store.finish(claimed, "plan", {}) and json.loads(sent[-1].content)["tries"] == 1
	assert store.finish(claimed, "routes", {}) and json.loads(sent[-1].content)["tries"] == 0
	busy = replace(job, busy_until=datetime.now(timezone.utc) + timedelta(minutes=1))
	assert store.claim(busy) is None
	assert store.create(ME, "research", {}) == "j1"
	assert (sent[-1].method, sent[-1].url.params["created_at"][:3]) == ("DELETE", "lt.")


def test_supabase_lists_trips_by_owner_and_member():
	row = {"id": "t", "created_at": "2026", "updated_at": "2027", "destination": "Huế", "num_days": 2, "start_date": "2027-01-01"}

	def rows(request):
		if request.url.params.get("owner_email") == f"eq.{ME}":
			return [{**row, "owner_email": ME, "members": []}]
		return [{**row, "id": "s", "updated_at": "2028", "owner_email": OTHER, "members": [{"email": ME, "role": "edit"}]}]

	sent, transport = recorder(rows)
	store = SupabaseTripStore("https://x.supabase.co", "k", transport=transport)
	assert [(trip.id, trip.created_at) for trip in store.list_for(ME)] == [("s", "2026"), ("t", "2026")]
	assert "created_at" in sent[0].url.params["select"]
	assert sent[1].url.params["members"] == 'cs.[{"email": "me@x.com"}]'
	store.delete("t")
	assert (sent[-1].method, sent[-1].url.params["id"]) == ("DELETE", "eq.t")


# --- own keys

OWN = {"X-Gemini-Key": "gemini-key-1", "X-Tavily-Key": "tavily-key-1"}


def test_own_keys_do_not_use_a_free_run_and_must_come_with_every_step(api):
	job = api.call("POST", "/jobs", FORM, headers=OWN).json()["id"]
	assert api.left() == 2
	refused = api.call("POST", f"/jobs/{job}/run")
	assert refused.status_code == 422 and "Key riêng" in refused.json()["detail"]
	assert api.steps.ran == []
	assert api.call("POST", f"/jobs/{job}/run", headers=OWN).json()["step"] == "places"


def test_a_failed_trip_with_own_keys_gives_no_free_run_back(api):
	api.start()
	job = api.call("POST", "/jobs", FORM, headers=OWN).json()["id"]
	api.steps.plan = {"research": [RuntimeError("HTTP 400: API key not valid")]}
	failed = api.call("POST", f"/jobs/{job}/run", headers=OWN).json()
	assert failed["step"] == "failed" and "key riêng" in failed["error"]
	assert api.left() == 1


def test_a_gemini_key_alone_still_uses_a_free_run(api):
	api.call("POST", "/jobs", FORM, headers={"X-Gemini-Key": "gemini-key-1"})
	assert api.left() == 1


def empty(api, **changes):
	return api.call("POST", "/trips/empty", {**FORM, **changes})


def test_an_empty_trip_opens_at_once_and_costs_nothing(api):
	answer = empty(api, arrive_time="10:30")
	assert answer.status_code == 201, answer.text
	trip = api.trips.load(answer.json()["id"])
	assert (trip.owner_email, trip.request.destination, trip.request.arrive_time) == (ME, "Huế", time(10, 30))
	assert [(day.day_number, day.activities) for day in trip.itinerary.days] == [(1, []), (2, [])]
	assert api.left() == 2 and api.steps.ran == [] and api.call("GET", "/jobs").json()["jobs"] == []


def test_the_list_says_when_a_trip_was_made(api):
	empty(api)
	[trip] = api.call("GET", "/trips").json()["trips"]
	assert datetime.fromisoformat(trip["created_at"]) <= datetime.now(timezone.utc)


def test_an_empty_trip_abroad_knows_its_country_and_money(api):
	api.steps.where = Destination("Singapore", "SG")
	made = api.trips.load(empty(api, destination="Singapore", transport=None).json()["id"]).request
	assert (made.country, made.currency, made.rate, made.transport) == ("SG", "SGD", 20000.0, "transit")


def test_an_empty_trip_needs_a_city_a_known_place_and_an_account(api):
	api.steps.where = Destination("Nhật Bản", "JP", ("Tokyo", "Osaka"))
	answer = empty(api, destination="Nhật Bản")
	assert answer.status_code == 200 and answer.json()["choose"] == ["Tokyo", "Osaka"]
	api.steps.where = UnknownDestination()
	assert empty(api).status_code == 422
	assert api.call("POST", "/trips/empty", FORM, who=None).status_code == 401
	assert api.trips.list_for(ME) == []
