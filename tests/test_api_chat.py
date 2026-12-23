"""The chat assistant on the web: who may use it, and what applying a proposal does to the trip."""

from datetime import date, time

from fastapi.testclient import TestClient
import pytest

from travel_agent.api import chat as chat_api, deps, keys as keys_api
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.config.settings import GEMINI_OPENAI_BASE_URL, OwnKeys, Settings
from travel_agent.models.chat_schemas import ChatIntent, PlaceAdvice, PlaceAsk, PlaceFind, PlanFill, TripEditOp
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.llm_schemas import PlanDraft, PlannedActivity, PlannedDay
from travel_agent.models.place import Place
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.chat_service import OFF_TOPIC
from travel_agent.services.maps_search_service import SearchesUsedUp
from travel_agent.services.places_store import InMemoryPlacesStore
from travel_agent.services.plan_edit import ensure_ids
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_codec import itinerary_to_dict
from travel_agent.services.trip_store import InMemoryTripStore
from travel_agent.services.web_chat import NEW_TRIP, TOUR, WebChatService

OWNER, FRIEND, VIEWER = "owner@x.com", "friend@x.com", "viewer@x.com"
CAFE = Place(
	place_id="cafe", name="Cà phê Biển Xanh", category="cafe", city="Vũng Tàu", lat=10.34, lon=107.08, rating=4.4
)


class NoRouting:
	def matrix(self, coords, transport):
		return None


class ScriptedLLM:
	used_fallback = False

	def __init__(self):
		self.answers, self.prompts = [], []

	def run(self, prompt, schema, **_):
		self.prompts.append(prompt)
		answer = self.answers.pop(0)
		if isinstance(answer, Exception):
			raise answer
		return answer


class Api:
	def __init__(self):
		self.store, self.places, self.llm = InMemoryTripStore(), InMemoryPlacesStore(), ScriptedLLM()
		self.places.upsert([CAFE])
		self.http = TestClient(app)
		stops = [
			ItineraryActivity(1, title, start_time=time(8 + 2 * i), lat=10.34, lon=107.08 + i / 100)
			for i, title in enumerate(("Hải đăng", "Bãi Sau", "Tượng Chúa"))
		]
		days = [ItineraryDay(1, "", stops), ItineraryDay(2, "", [ItineraryActivity(2, "Chợ", start_time=time(9))])]
		request = TripRequest("Vũng Tàu", 2, date(2026, 12, 25))
		self.trip = self.store.create(request, ensure_ids(Itinerary(days=days)), "web", OWNER)
		self.store.set_sharing(self.trip, "view", {FRIEND: "edit"})

	def service(self):
		return WebChatService(self.llm, None, self.places, lambda: None, Settings())

	def call(self, method, path="", body=None, who=OWNER, **kwargs):
		app.dependency_overrides[deps.optional_user] = lambda: User("id", who) if who else None
		return self.http.request(method, f"/api/trips/{self.trip}/messages{path}", json=body, **kwargs)

	def ask(self, *answers, text="sửa giúp mình", who=OWNER):
		self.llm.answers = list(answers)
		return self.call("POST", "", {"text": text}, who)

	def propose(self, *ops):
		return self.ask(ChatIntent(kind="edit_trip", ops=[TripEditOp(**op) for op in ops])).json()["messages"][-1]

	def day(self, number=1):
		return self.store.load(self.trip).itinerary.days[number - 1].activities

	def plan(self, number=1):
		return [(stop.title, stop.start_time.strftime("%H:%M")) for stop in self.day(number)]


@pytest.fixture
def api():
	made, travel = Api(), TravelTimes(NoRouting())
	app.dependency_overrides |= {
		deps.get_trip_store: lambda: made.store,
		deps.get_places_store: lambda: made.places,
		deps.get_travel_times: lambda: travel,
		chat_api.get_chat: lambda: made.service,
	}
	yield made
	app.dependency_overrides.clear()


def test_editors_share_one_conversation_and_others_stay_out(api):
	answer = api.ask(ChatIntent(kind="other", reply="Chào bạn"), text=" chào ")
	assert [(m["role"], m["content"], m["mine"]) for m in answer.json()["messages"]] == [
		("user", "chào", True), ("assistant", "Chào bạn", False),
	]
	seen = api.call("GET", who=FRIEND)
	assert [m["mine"] for m in seen.json()["messages"]] == [False, False]
	assert OWNER not in seen.text
	for who, status in ((VIEWER, 403), (None, 401)):
		assert api.call("GET", who=who).status_code == status
		assert api.ask(who=who).status_code == status


@pytest.mark.parametrize("text", ["", "   ", "x" * 2001])
def test_wrong_question_never_reaches_the_ai(api, text):
	assert api.ask(text=text).status_code == 422
	assert api.llm.prompts == []


def test_a_failed_answer_keeps_nothing_and_hides_the_cause(api):
	answer = api.ask(RuntimeError("429 quota secret-key"))
	assert answer.status_code == 503 and "hết lượt" in answer.json()["detail"] and "secret" not in answer.text
	assert api.call("GET").json() == {"messages": [], "left": 10}


def test_new_trips_and_tours_are_sent_to_the_home_page(api):
	assert api.ask(ChatIntent(kind="plan_request", plan=PlanFill(destination="Huế"))).json()["messages"][-1]["content"] == NEW_TRIP
	assert api.ask(ChatIntent(kind="tour_schedule")).json()["messages"][-1]["content"] == TOUR


def test_the_last_day_of_a_long_trip_is_in_the_question(api):
	days = [
		ItineraryDay(d, "", [ItineraryActivity(d, f"Điểm tham quan số {d}-{i} rất dài") for i in range(8)]) for d in range(1, 8)
	]
	api.store.save(api.trip, Itinerary(days=days), 1)
	api.ask(ChatIntent(kind="other", reply="ok"))
	assert "7-7" in api.llm.prompts[0]


def test_a_proposal_changes_nothing_until_it_is_applied_once(api):
	message = api.propose({"op": "remove", "day": 1, "index": 1, "place_name": "Bãi Sau"})
	assert message["change"] == {"status": "pending", "items": [{"label": "Bỏ Bãi Sau (ngày 1)", "stops": []}]}
	assert len(api.day()) == 3
	done = api.call("POST", f"/{message['id']}/apply")
	assert done.json()["version"] == 2 and done.json()["message"]["change"]["status"] == "applied"
	assert [title for title, _ in api.plan()] == ["Hải đăng", "Tượng Chúa"]
	assert api.call("POST", f"/{message['id']}/apply").status_code == 409
	assert api.call("POST", f"/{message['id']}/dismiss").status_code == 409


def test_a_dismissed_proposal_cannot_be_applied(api):
	message = api.propose({"op": "remove", "day": 1, "index": 1})
	assert api.call("POST", f"/{message['id']}/apply", who=VIEWER).status_code == 403
	assert api.call("POST", f"/{message['id']}/dismiss").json()["message"]["change"]["status"] == "dismissed"
	assert api.call("POST", f"/{message['id']}/apply").status_code == 409
	assert api.call("POST", "/nope/apply").status_code == 404
	assert len(api.day()) == 3


def test_a_proposal_follows_its_stop_when_someone_else_edits_meanwhile(api):
	message = api.propose({"op": "remove", "day": 1, "index": 1})
	trip = api.store.load(api.trip)
	first, second, third = trip.itinerary.days[0].activities
	trip.itinerary.days[0].activities = [second, first, third]
	second.title = "Bãi Sau buổi sáng"
	api.store.save(api.trip, trip.itinerary, trip.version)
	assert api.call("POST", f"/{message['id']}/apply").status_code == 200
	assert [title for title, _ in api.plan()] == ["Hải đăng", "Tượng Chúa"]

	gone = api.propose({"op": "remove", "day": 1, "index": 0})
	trip = api.store.load(api.trip)
	trip.itinerary.days[0].activities.pop(0)
	api.store.save(api.trip, trip.itinerary, trip.version)
	refused = api.call("POST", f"/{gone['id']}/apply")
	assert refused.status_code == 409 and "Hải đăng" in refused.json()["detail"]


def test_move_and_retime_put_the_stop_where_its_time_belongs(api):
	message = api.propose(
		{"op": "move", "day": 1, "index": 0, "to_day": 2, "time": "15:00"},
		{"op": "retime", "day": 1, "index": 2, "time": "07:00"},
	)
	assert api.call("POST", f"/{message['id']}/apply").status_code == 200
	assert api.plan(1) == [("Tượng Chúa", "07:00"), ("Bãi Sau", "10:00")]
	assert api.plan(2) == [("Chợ", "09:00"), ("Hải đăng", "15:00")]


def test_locked_stops_keep_their_time_when_a_proposal_is_applied(api):
	trip = api.store.load(api.trip)
	trip.itinerary.days[0].activities[1].locked = True
	api.store.save(api.trip, trip.itinerary, trip.version)
	message = api.propose({"op": "retime", "day": 1, "index": 0, "time": "09:50"})
	api.call("POST", f"/{message['id']}/apply")
	assert ("Bãi Sau", "10:00") in api.plan()


def test_an_added_place_comes_from_saved_places_and_is_added_only_once(api, monkeypatch):
	advice = PlaceAdvice(fit="good", reason="Gần", day=1, action="insert", time="11:00", price_min=30000, price_max=60000)
	question = ChatIntent(kind="place_question", place=PlaceAsk(name="Cà phê Biển Xanh", category="cafe"))
	message = api.ask(question, advice).json()["messages"][-1]
	assert "Hợp: Gần" in message["content"]
	assert message["change"]["items"][0]["label"] == "Thêm Cà phê Biển Xanh (ngày 1, 11:00)"
	# The trip was saved but the message could not be marked, and the button is clicked again.
	monkeypatch.setattr(api.store, "update_message_payload", lambda *_: 1 / 0)
	assert api.call("POST", f"/{message['id']}/apply").status_code == 200
	again = api.call("POST", f"/{message['id']}/apply")
	assert again.status_code == 409 and "rồi" in again.json()["detail"]
	added = [stop for stop in api.day() if stop.place_id == "cafe"]
	assert [(s.start_time, s.price_min, s.price_max) for s in added] == [(time(11), 30000, 60000)]


def test_replacing_keeps_the_time_of_the_old_stop(api):
	advice = PlaceAdvice(fit="ok", reason="Được", day=1, action="replace", time="20:00", replace_index=1)
	question = ChatIntent(kind="place_question", place=PlaceAsk(name="Cà phê Biển Xanh", category="cafe"))
	message = api.ask(question, advice).json()["messages"][-1]
	assert api.call("POST", f"/{message['id']}/apply").status_code == 200
	assert api.plan()[1] == ("Cà phê Biển Xanh", "10:00")


def test_a_replanned_day_replaces_only_that_day(api):
	planned = itinerary_to_dict(Itinerary(days=[ItineraryDay(1, "Thong thả", [
		ItineraryActivity(1, "Cà phê", start_time=time(9)), ItineraryActivity(1, "Tắm biển", start_time=time(9, 10)),
	])]))["days"][0]
	payload = {"type": "edit_trip", "status": "pending", "labels": ["Làm lại ngày 1"],
		"ops": [{"op": "replan_day", "day": 1, "planned_day": planned, "preview_stops": ["09:00 Cà phê"]}]}
	message_id = api.store.add_message(api.trip, "assistant", "", payload)
	assert api.call("GET").json()["messages"][0]["change"]["items"][0]["stops"] == ["09:00 Cà phê"]
	assert api.call("POST", f"/{message_id}/apply").status_code == 200
	assert api.plan(1) == [("Cà phê", "09:00"), ("Tắm biển", "09:45")]
	assert api.plan(2) == [("Chợ", "09:00")]


def test_two_people_saving_at_once_both_count(api, monkeypatch):
	message = api.propose({"op": "remove", "day": 1, "index": 1})
	save, calls = api.store.save, []

	def busy(trip_id, itinerary, version):
		if not calls:
			calls.append(1)
			other = api.store.load(trip_id)
			other.itinerary.days[1].title = "Của bạn"
			save(trip_id, other.itinerary, other.version)
		return save(trip_id, itinerary, version)

	monkeypatch.setattr(api.store, "save", busy)
	assert api.call("POST", f"/{message['id']}/apply").json()["version"] == 3
	assert api.store.load(api.trip).itinerary.days[1].title == "Của bạn" and len(api.day()) == 2


# --- own keys

SHARED = Settings(
	trial_llm_api_key="shared-llm", trial_tavily_api_key="shared-tavily", trial_serpapi_api_key="shared-serp",
	trial_llm_base_url="https://elsewhere.example", trial_llm_model="other",
)


def test_own_keys_replace_the_shared_ones():
	plain = SHARED.with_keys(OwnKeys())
	assert (plain.llm_api_key, plain.tavily_api_key, plain.serpapi_api_key) == ("shared-llm", "shared-tavily", "shared-serp")
	own = SHARED.with_keys(OwnKeys("g", "t"))
	assert (own.llm_api_key, own.tavily_api_key, own.serpapi_api_key) == ("g", "t", "")
	assert own.llm_base_url == GEMINI_OPENAI_BASE_URL
	assert SHARED.with_keys(OwnKeys(serpapi="s")).llm_api_key == "shared-llm"
	assert SHARED.with_keys(OwnKeys(serpapi="s")).serpapi_api_key == "s"
	assert "secret" not in repr(OwnKeys("secret", "secret", "secret"))


def test_keys_are_checked_without_being_repeated(api):
	tried = []
	app.dependency_overrides[keys_api.get_key_checker] = lambda: lambda name, key: tried.append(key) or f"{name}-ok"
	app.dependency_overrides[deps.optional_user] = lambda: User("id", OWNER)
	headers = {"X-Gemini-Key": "AIza-secret_1", "X-SerpApi-Key": "serp-secret-2"}
	answer = api.http.post("/api/keys/check", headers=headers)
	assert answer.json() == {"gemini": "gemini-ok", "serpapi": "serpapi-ok"}
	assert sorted(tried) == ["AIza-secret_1", "serp-secret-2"]
	wrong = api.http.post("/api/keys/check", headers={"X-Gemini-Key": "has a space secret"})
	assert wrong.status_code == 422 and "secret" not in wrong.text
	app.dependency_overrides[deps.optional_user] = lambda: None
	assert api.http.post("/api/keys/check", headers=headers).status_code == 401


def test_the_assistant_searches_maps_in_the_country_of_the_trip():
	from datetime import date

	from travel_agent.models.chat_schemas import ChatIntent
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.chat_service import ChatContext
	from travel_agent.services.maps_search_service import MapsSearchService
	from travel_agent.services.places_store import InMemoryPlacesStore

	class Llm:
		def run(self, *_, **__):
			return ChatIntent(kind="other", reply="ok")

	maps = MapsSearchService("k")
	chat = WebChatService(Llm(), maps, InMemoryPlacesStore(), lambda: None, Settings())
	chat.answer("chào", ChatContext(TripRequest("Singapore", 2, date(2027, 1, 1), country="SG"), None, []))
	assert maps.country == "SG"


def _grill(n, name=None, **more):
	fields = {"category": "food", "city": "Vũng Tàu", "lat": 10.34, "lon": 107.09, "rating": 4.0, "reviews": 100 + n}
	return Place(place_id=f"g{n}", name=name or f"Gà nướng số {n}", **(fields | more))


class FakeMaps:
	api_key, country = "k", "VN"

	def __init__(self, *found, fails=False):
		self.found, self.fails, self.asked = list(found), fails, []

	def search_places(self, query, city, category, **_):
		self.asked.append((query, city, category))
		if self.fails:
			raise RuntimeError("secret-key")
		return self.found


def _find(api, maps, **find):
	wanted = {"query": "quán gà nướng", "category": "food"} | find
	api.service = lambda: WebChatService(api.llm, maps, api.places, lambda: None, Settings(serpapi_api_key="k"))
	return api.ask(ChatIntent(kind="find_places", find=PlaceFind(**wanted))).json()["messages"][-1]


def test_places_to_choose_from_come_from_google_maps_and_are_kept(api):
	far = _grill(9, "Gà nướng Đà Lạt", lat=11.94, lon=108.45)
	maps = FakeMaps(_grill(1, address="1 Trần Phú"), far, _grill(2), _grill(3, "Bãi Sau"))
	message = _find(api, maps)
	assert maps.asked == [("quán gà nướng, Vũng Tàu", "Vũng Tàu", "food")]
	# Without the one far away and the one that is in the trip already.
	assert [place["name"] for place in message["places"]] == ["Gà nướng số 1", "Gà nướng số 2"]
	assert message["places"][0] == {
		"place_id": "g1", "name": "Gà nướng số 1", "category": "food", "lat": 10.34, "lon": 107.09,
		"address": "1 Trần Phú", "rating": 4.0, "reviews": 101,
	}
	assert "2" in message["content"] and message["change"] is None
	assert set(api.places.get_many(["g1", "g2", "g9"])) == {"g1", "g2"}
	assert len(api.day()) == 3
	# The names are not in the reply, but "add the second one" has to work.
	api.ask(ChatIntent(kind="other", reply="ok"))
	assert "Gà nướng số 2" in api.llm.prompts[-1]


class FakeWeb:
	def __init__(self, *found):
		self.found, self.asked = list(found), []

	def search(self, query, city, category, **more):
		self.asked.append((query, city, category, more["near"]))
		return self.found


def _on_the_web(name, lat=10.35, lon=107.09):
	return Place(
		"", name, "food", "Vũng Tàu", lat, lon if lat else None, address="1 Lê Lợi, Vũng Tàu", source_url="https://bao.vn/a"
	)


def _with_web(api, web, maps=None):
	def service():
		made = WebChatService(api.llm, maps, api.places, lambda: None, Settings(serpapi_api_key="k"))
		made.web = web
		return made

	return service


def _find_on_web(api, web, maps, **find):
	api.service = _with_web(api, web, maps)
	return api.ask(ChatIntent(kind="find_places", find=PlaceFind(query="quán gà nướng", category="food", **find))).json()["messages"][-1]


def test_the_web_is_searched_before_google_maps(api):
	api.places.upsert([_grill(1)])
	maps, web = FakeMaps(_grill(2)), FakeWeb(_on_the_web("Gà Ven Sông"), _on_the_web("gà nướng số 1"), _on_the_web("Gà Nẫu", None))
	message = _find_on_web(api, web, maps)
	assert maps.asked == [] and web.asked == [("quán gà nướng", "Vũng Tàu", "food", (10.34, 107.09))]
	# The saved one knows more than the article about the same place.
	assert [(place["name"], place.get("place_id"), "lat" in place) for place in message["places"]] == [
		("Gà nướng số 1", "g1", True), ("Gà Ven Sông", None, True), ("Gà Nẫu", None, False),
	]
	assert message["places"][1]["source_url"] == "https://bao.vn/a" and "gần đúng" in message["content"]


def test_google_maps_helps_when_the_web_finds_nothing(api):
	nothing = _find_on_web(api, FakeWeb(), FakeMaps(fails=True))
	assert nothing["places"] == [] and "gà nướng" in nothing["content"]
	assert [place["place_id"] for place in _find_on_web(api, FakeWeb(), FakeMaps(_grill(2)))["places"]] == ["g2"]


def test_a_place_in_another_city_needs_a_position_to_be_offered(api):
	web = FakeWeb(_on_the_web("Gà Đà Lạt", None))
	assert _find_on_web(api, web, FakeMaps(), city="Đà Lạt")["places"] == []
	assert web.asked[0][1] == "Đà Lạt"


def test_a_place_of_the_web_is_added_with_its_address(api):
	maps, web = FakeMaps(_grill(2)), FakeWeb(_on_the_web("Gà Nẫu", None), _on_the_web("Gà Xa", 10.4), _on_the_web("Quán Ven Sông"))
	api.service = _with_web(api, web, maps)
	op = TripEditOp(op="add", day=1, query="quán Ven Sông", category="food", time="19:00")
	message = api.ask(ChatIntent(kind="edit_trip", ops=[op])).json()["messages"][-1]
	assert "Quán Ven Sông" in message["change"]["items"][0]["label"] and maps.asked == []
	assert api.call("POST", f"/{message['id']}/apply").status_code == 200
	stop = api.store.load(api.trip).itinerary.days[0].activities[-1]
	assert (stop.location, stop.place_id, stop.lat, stop.category) == ("Quán Ven Sông", None, 10.35, "food")
	assert stop.note == "1 Lê Lợi, Vũng Tàu. Vị trí trên bản đồ là gần đúng."
	assert api.places.get_many([""]) == {}


@pytest.mark.parametrize("clock", ["19:00", ""])
def test_a_place_that_is_not_on_the_map_can_be_added_by_name(api, clock):
	api.service = _with_web(api, FakeWeb(_on_the_web("Quán khác"), _on_the_web("Thanh Tâm", None)))
	op = TripEditOp(op="add", day=1, query="bánh canh hẹ Thanh Tâm", category="food", time=clock)
	message = api.ask(ChatIntent(kind="edit_trip", ops=[op])).json()["messages"][-1]
	assert message["change"], message["content"]
	assert api.call("POST", f"/{message['id']}/apply").status_code == 200
	[stop] = [stop for stop in api.store.load(api.trip).itinerary.days[0].activities if stop.location == "Thanh Tâm"]
	assert (stop.lat, stop.note) == (None, "1 Lê Lợi, Vũng Tàu.")


def test_a_question_about_a_place_is_answered_from_the_web(api):
	web = FakeWeb(_on_the_web("Quán khác"), _on_the_web("Ven Sông"))
	maps = FakeMaps()
	api.service = _with_web(api, web, maps)
	asked = ChatIntent(kind="place_question", place=PlaceAsk(name="Gà nướng Ven Sông", category="food"))
	advice = PlaceAdvice(fit="good", reason="Gần Bãi Sau", day=1, action="insert", time="18:00")
	message = api.ask(asked, advice).json()["messages"][-1]
	assert message["content"].startswith("Ven Sông") and maps.asked == [] and message["change"]
	assert api.places.get_many([""]) == {}


def test_enough_known_places_need_no_search(api):
	api.places.upsert([_grill(n) for n in range(6)] + [_grill(7, "Phở gà"), _grill(8, "Gà nướng tiệm", category="cafe")])
	maps = FakeMaps()
	names = [place["name"] for place in _find(api, maps)["places"]]
	assert maps.asked == [] and names == [f"Gà nướng số {n}" for n in (5, 4, 3, 2, 1)]


def test_a_word_is_not_found_inside_another_word(api):
	api.places.upsert([_grill(n, f"Phúc Lộc {n}") for n in range(6)])
	assert _find(api, FakeMaps(_grill(7, "Ốc Tự Nhiên")), query="quán ốc")["places"][0]["name"] == "Ốc Tự Nhiên"


def test_known_places_help_when_google_maps_does_not_answer(api):
	assert _find(api, FakeMaps(fails=True))["places"] == []
	api.places.upsert([_grill(1)])
	message = _find(api, FakeMaps(fails=True))
	assert [place["place_id"] for place in message["places"]] == ["g1"] and "secret" not in message["content"]


def test_a_wish_without_anything_special_is_met_from_known_places(api):
	api.places.upsert([_grill(n, f"Hòn {n}", rating=4.0 + n / 10) for n in range(1, 7)] + [_grill(9, "Quán bình dân", rating=3.0)])
	maps = FakeMaps(fails=True)
	message = _find(api, maps, query="quán ăn bình dân", anything=True)
	# One with those words in its name comes first.
	assert maps.asked == [] and [place["place_id"] for place in message["places"]] == ["g9", "g6", "g5", "g4", "g3"]


@pytest.mark.parametrize("query, category", [("quán cá", "food"), ("chợ", "sight")])
def test_something_special_is_not_met_with_just_anything(api, query, category):
	api.places.upsert([_grill(n, f"Hòn {n}", category=category) for n in range(6)])
	assert _find(api, FakeMaps(fails=True), query=query, category=category)["places"] == []


def test_says_so_when_the_searches_of_the_month_are_used_up(api):
	class Empty(FakeMaps):
		def search_places(self, *_, **__):
			raise SearchesUsedUp

	content = _find(api, Empty())["content"]
	assert "Tháng này" in content and "gà nướng" in content


def test_what_has_nothing_to_do_with_the_trip_is_not_answered(api):
	content = api.ask(ChatIntent(kind="off_topic", reply="OOP có 4 tính chất"), text="OOP có mấy tính chất").json()["messages"][-1]["content"]
	assert content == OFF_TOPIC and "OOP" not in content


def test_places_in_another_city_are_not_offered_for_this_trip(api):
	api.places.upsert([_grill(n) for n in range(6)])
	maps = FakeMaps(_grill(9, "Gà nướng Đà Lạt", lat=11.94, lon=108.45))
	message = _find(api, maps, city="Đà Lạt")
	assert maps.asked == [("quán gà nướng, Đà Lạt", "Vũng Tàu", "food")]
	assert message["places"] == [] and "Vũng Tàu" in message["content"]
	assert api.places.get_many(["g9"]) == {}


def test_found_places_are_not_a_change_to_apply(api):
	message = _find(api, FakeMaps(_grill(1)))
	assert api.call("POST", f"/{message['id']}/apply").status_code == 404
	assert api.call("POST", f"/{message['id']}/dismiss").status_code == 404


def _suggest(api, *stops, day=2, maps=None, title="Dạo biển"):
	"""Ask for a suggestion for one day. The stops are what the planner answers."""
	api.service = lambda: WebChatService(api.llm, maps, api.places, lambda: None, Settings(serpapi_api_key="k"))
	api.llm.answers = [PlanDraft(days=[PlannedDay(day=1, title=title, activities=[PlannedActivity(**stop) for stop in stops])])]
	return api.call("POST", "", {"text": f"Gợi ý cho ngày {day}", "day": day})


def _visit(clock, name, kind="visit"):
	return {"time": clock, "kind": kind, "title": name, "place_name": name}


def test_a_suggestion_fills_the_day_and_keeps_what_is_there(api):
	message = _suggest(
		api,
		{**_visit("07:30", "Bánh khọt Gốc Vú Sữa", "breakfast"), "title": "Ăn sáng món địa phương"},
		_visit("09:15", "Bạch Dinh"),
		_visit("10:30", "Chợ"),
		_visit("15:00", "Đồi Con Heo"),
	).json()["messages"][-1]
	(change,) = message["change"]["items"]
	# Not Bạch Dinh, which is at the time of the market, nor the market again, nor meals without a place.
	assert change["stops"] == ["07:30 Bánh khọt Gốc Vú Sữa", "15:00 Đồi Con Heo"]
	assert "09:00 Chợ" in api.llm.prompts[-1] and len(api.plan(2)) == 1
	market = api.day(2)[0].id
	applied = api.call("POST", f"/{message['id']}/apply")
	assert applied.status_code == 200 and applied.json()["itinerary"]["days"][1]["title"] == "Dạo biển"
	assert api.plan(2) == [("Ăn sáng món địa phương", "07:30"), ("Chợ", "09:00"), ("Đồi Con Heo", "15:00")]
	assert api.day(2)[1].id == market and len(api.plan(1)) == 3
	assert api.call("POST", f"/{message['id']}/apply").status_code == 409


def test_a_suggestion_still_fits_after_someone_added_a_stop(api):
	message = _suggest(api, _visit("13:00", "Bạch Dinh"), _visit("15:00", "Đồi Con Heo")).json()["messages"][-1]
	trip = api.store.load(api.trip)
	trip.itinerary.days[1].activities.append(ItineraryActivity(2, "Tắm biển", start_time=time(15), id="swim", locked=True))
	api.store.save(api.trip, trip.itinerary, trip.version)
	assert api.call("POST", f"/{message['id']}/apply").status_code == 200
	assert api.plan(2) == [("Chợ", "09:00"), ("Bạch Dinh", "13:00"), ("Tắm biển", "15:00")]


def test_a_city_without_known_places_is_searched_once(api):
	class Maps(FakeMaps):
		def search_places(self, query, city, category, **_):
			self.asked.append(category)
			first = 10 * len(self.asked)
			far = _grill(first + 9, "Ở Đà Lạt", category=category, lat=11.94, lon=108.45)
			return [_grill(first + n, category=category) for n in range(6)] + [far]

		def lookup_place(self, *_, **__):
			return None

	maps = Maps()
	_suggest(api, _visit("15:00", "Đồi Con Heo"), maps=maps)
	assert maps.asked == ["sight", "food", "cafe"]
	assert "Gà nướng số 11" in api.llm.prompts[-1] and "Ở Đà Lạt" not in api.llm.prompts[-1]
	assert set(api.places.get_many(["g11", "g19", "g29"])) == {"g11"}
	_suggest(api, _visit("16:00", "Đồi Con Heo"), day=1, maps=maps)
	assert len(maps.asked) == 3


def test_a_full_day_or_a_day_that_is_gone_gets_no_suggestion(api):
	message = _suggest(api, _visit("09:15", "Bạch Dinh")).json()["messages"][-1]
	assert message["change"] is None and "ngày 2" in message["content"]
	assert _suggest(api, day=5).status_code == 422
	assert len(api.call("GET").json()["messages"]) == 2


def test_the_first_search_of_an_empty_trip_keeps_no_places_far_from_the_others(api):
	trip = api.store.load(api.trip)
	for day in trip.itinerary.days:
		day.activities = []
	api.store.save(api.trip, trip.itinerary, trip.version)
	api.places = InMemoryPlacesStore()
	_find(api, FakeMaps(_grill(1), _grill(2), _grill(9, "Gà nướng Đà Lạt", lat=21.0, lon=105.8)))
	assert set(api.places.get_many(["g1", "g2", "g9"])) == {"g1", "g2"}
