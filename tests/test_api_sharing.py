"""Who may open, edit and share a trip, and what happens when two people save."""

from datetime import date, time
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from travel_agent.api import deps
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.places_store import InMemoryPlacesStore
from travel_agent.services.plan_edit import ensure_ids
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_store import InMemoryTripStore, SupabaseTripStore
from travel_agent.services.usage_service import DailyLimits, InMemoryUsage

OWNER, EDITOR, VIEWER, STRANGER, NOBODY = "owner@x.com", "editor@x.com", "viewer@x.com", "stranger@x.com", None


class NoRouting:
	def matrix(self, coords, transport):
		return None


class App:
	def __init__(self):
		self.store = InMemoryTripStore()
		self.http = TestClient(app)

	def call(self, who, method, path, body=None):
		app.dependency_overrides[deps.optional_user] = lambda: User("id", who) if who else None
		return self.http.request(method, f"/api/trips/{path}", json=body)

	def trip(self, owner=OWNER, link="view", members=None, source="web"):
		stops = [ItineraryActivity(day_number=1, title=t, start_time=time(8 + i, 0)) for i, t in enumerate("ABC")]
		itinerary = Itinerary(days=[ItineraryDay(day_number=1, title="", activities=stops)])
		trip_id = self.store.create(TripRequest("Vũng Tàu", 1, date(2026, 12, 25)), itinerary, source, owner)
		self.store.set_sharing(trip_id, link, members or {})
		return trip_id

	def ids(self, trip_id, who=OWNER):
		days = self.call(who, "GET", trip_id).json()["itinerary"]["days"]
		return {stop["title"]: stop["id"] for stop in days[0]["activities"]}

	def remove(self, trip_id, stop_id, version, who=OWNER, **extra):
		body = {"version": version, "op": {"type": "remove", "id": stop_id}, **extra}
		return self.call(who, "POST", f"{trip_id}/edit", body)


@pytest.fixture
def api():
	places, travel = InMemoryPlacesStore(), TravelTimes(NoRouting())
	made = App()
	app.dependency_overrides |= {
		deps.get_trip_store: lambda: made.store,
		deps.get_places_store: lambda: places,
		deps.get_travel_times: lambda: travel,
		# No test may send a mail or count one, whatever is set on this computer.
		deps.get_mailer: lambda: None,
		deps.get_limits: lambda: DailyLimits(InMemoryUsage(), {}),
	}
	yield made
	app.dependency_overrides.clear()


def titles(response):
	return [stop["title"] for stop in response.json()["itinerary"]["days"][0]["activities"]]


MEMBERS = {EDITOR: "edit", VIEWER: "view"}
# link access, person -> role, or None when the trip stays closed
ROLES = [
	("none", OWNER, "owner"), ("none", EDITOR, "edit"), ("none", VIEWER, "view"),
	("none", STRANGER, None), ("none", NOBODY, None),
	("view", OWNER, "owner"), ("view", EDITOR, "edit"), ("view", VIEWER, "view"),
	("view", STRANGER, "view"), ("view", NOBODY, "view"),
	("edit", OWNER, "owner"), ("edit", VIEWER, "edit"), ("edit", STRANGER, "edit"), ("edit", NOBODY, "view"),
]


@pytest.mark.parametrize("link,who,role", ROLES)
def test_who_may_do_what(api, link, who, role):
	trip_id = api.trip(link=link, members=MEMBERS)
	stop = api.ids(trip_id)["A"]
	opened = api.call(who, "GET", trip_id)
	assert opened.status_code == (200 if role else 403)
	if role:
		assert opened.json()["access"] == {"role": role, "sign_in_to_edit": link == "edit" and who is None}
		assert "x.com" not in opened.text
	else:
		assert "Vũng Tàu" not in opened.text

	refused = 401 if who is None else 403
	settings = {"link_access": link, "members": [{"email": e, "role": r} for e, r in MEMBERS.items()]}
	for method, body in (("GET", None), ("PUT", settings)):
		assert api.call(who, method, f"{trip_id}/sharing", body).status_code == (200 if role == "owner" else refused)
	assert api.call(who, "POST", f"{trip_id}/copy").status_code == (201 if role and who else refused)
	edited = api.remove(trip_id, stop, 1, who)
	assert edited.status_code == (200 if role in ("owner", "edit") else refused)
	undone = api.call(who, "POST", f"{trip_id}/undo", {"version": 2, "to": 1})
	assert undone.status_code == (200 if role in ("owner", "edit") else refused)


def test_old_trip_without_owner_is_view_and_copy_only(api):
	trip_id = api.trip(owner=None, link="edit", source="generated")
	assert api.call(STRANGER, "GET", trip_id).json()["access"] == {"role": "view", "sign_in_to_edit": False}
	assert api.remove(trip_id, api.ids(trip_id)["A"], 1, STRANGER).status_code == 403
	copied = api.call(STRANGER, "POST", f"{trip_id}/copy").json()["id"]
	assert copied != trip_id
	assert api.call(STRANGER, "GET", copied).json()["access"]["role"] == "owner"
	assert api.ids(copied, STRANGER) == api.ids(trip_id)
	assert api.remove(copied, api.ids(copied)["A"], 1, STRANGER).status_code == 200
	assert "A" in api.ids(trip_id)


def test_owner_email_in_other_case_is_still_the_owner(api):
	assert api.call(OWNER, "GET", api.trip(owner="Owner@X.com")).json()["access"]["role"] == "owner"


def test_an_edit_made_on_an_old_version_keeps_the_other_persons_change(api):
	trip_id = api.trip(members=MEMBERS)
	ids = api.ids(trip_id)
	assert titles(api.remove(trip_id, ids["A"], 1)) == ["B", "C"]
	second = api.remove(trip_id, ids["B"], 1, EDITOR)
	assert titles(second) == ["C"]
	assert second.json()["version"] == 3
	gone = api.remove(trip_id, ids["A"], 1, EDITOR)
	assert gone.status_code == 409
	assert "không còn trong lịch" in gone.json()["detail"]


def test_two_saves_at_the_same_moment_keep_both(api, monkeypatch):
	trip_id = api.trip()
	ids = api.ids(trip_id)
	real_save, other = api.store.save, []

	def save(trip, itinerary, version):
		if not other:
			other.append(1)
			current = ensure_ids(api.store.load(trip_id).itinerary)
			current.days[0].activities.pop(0)
			assert real_save(trip, current, version) == 2
		return real_save(trip, itinerary, version)

	monkeypatch.setattr(api.store, "save", save)
	response = api.remove(trip_id, ids["B"], 1)
	assert titles(response) == ["C"]
	assert response.json()["version"] == 3


def test_undo_step_by_step(api):
	trip_id = api.trip()
	ids = api.ids(trip_id)
	api.remove(trip_id, ids["A"], 1)
	api.remove(trip_id, ids["B"], 2)
	first = api.call(OWNER, "POST", f"{trip_id}/undo", {"version": 3, "to": 2})
	assert (titles(first), first.json()["version"]) == (["B", "C"], 4)
	second = api.call(OWNER, "POST", f"{trip_id}/undo", {"version": 4, "to": 1})
	assert titles(second) == ["A", "B", "C"]
	assert api.ids(trip_id) == ids


def test_undo_is_refused_after_someone_else_edited(api):
	trip_id = api.trip(members=MEMBERS)
	ids = api.ids(trip_id)
	api.remove(trip_id, ids["A"], 1)
	api.remove(trip_id, ids["B"], 2, EDITOR)
	assert api.call(OWNER, "POST", f"{trip_id}/undo", {"version": 2, "to": 1}).status_code == 409
	assert list(api.ids(trip_id)) == ["C"]


def test_undo_to_a_version_that_is_gone(api):
	trip_id = api.trip()
	assert api.call(OWNER, "POST", f"{trip_id}/undo", {"version": 1, "to": 9}).status_code == 409


def test_replacing_the_last_edit(api):
	trip_id = api.trip()
	ids = api.ids(trip_id)
	api.remove(trip_id, ids["A"], 1)
	assert titles(api.remove(trip_id, ids["B"], 2, base=1)) == ["A", "C"]
	assert api.remove(trip_id, ids["C"], 2, base=1).status_code == 409


def test_sharing_cleans_emails_and_never_lists_the_owner(api):
	trip_id = api.trip()
	people = [(" New@X.com ", "view"), ("new@x.com", "edit"), (OWNER, "view")]
	body = {"link_access": "none", "members": [{"email": e, "role": r} for e, r in people]}
	saved = api.call(OWNER, "PUT", f"{trip_id}/sharing", body)
	assert saved.json() == {"link_access": "none", "members": [{"email": "new@x.com", "role": "edit"}], "sends_mail": False}
	assert api.call(OWNER, "GET", f"{trip_id}/sharing").json() == saved.json()
	assert api.call("new@x.com", "GET", trip_id).json()["access"]["role"] == "edit"


@pytest.mark.parametrize("email", ["", "abc", "a@b", "a b@x.com", "a@x.com,b@x.com"])
def test_bad_email_is_refused(api, email):
	body = {"link_access": "view", "members": [{"email": email, "role": "view"}]}
	assert api.call(OWNER, "PUT", f"{api.trip()}/sharing", body).status_code == 422


def test_failed_save_says_so_without_internals(api, monkeypatch):
	trip_id = api.trip()

	def fail(*args):
		raise RuntimeError("secret-host")

	stop = api.ids(trip_id)["A"]
	monkeypatch.setattr(api.store, "save", fail)
	response = api.remove(trip_id, stop, 1)
	assert response.status_code == 503
	assert "secret-host" not in response.text


def test_saving_without_a_version_cannot_touch_restricted_or_web_trips(api):
	assert api.store.get(api.trip(link="none")) is None
	shared = api.trip()
	itinerary = api.store.get(shared)[1]
	itinerary.days[0].activities.pop()
	with pytest.raises(RuntimeError):
		api.store.update_itinerary(shared, itinerary)
	old = api.trip(source="generated")
	api.store.update_itinerary(old, itinerary)
	assert api.store.load(old).version == 2


def test_supabase_store_saves_only_over_the_version_it_read(api):
	record = api.store.load(api.trip())
	seen = []

	def handler(request):
		seen.append(request)
		return httpx.Response(200, json=[{"version": 5}] if len(seen) == 1 else [])

	store = SupabaseTripStore("https://p.supabase.co", "sb_secret_x", transport=httpx.MockTransport(handler))
	assert store.save("t", record.itinerary, 4) == 5
	assert store.save("t", record.itinerary, 4) is None
	assert seen[0].url.params["version"] == "eq.4"
	assert json.loads(seen[0].content)["version"] == 5
	store.set_sharing("t", "none", {"a@x.com": "edit"})
	assert json.loads(seen[2].content) == {"link_access": "none", "members": [{"email": "a@x.com", "role": "edit"}]}
