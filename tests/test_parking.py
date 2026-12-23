from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import httpx
import pytest

from travel_agent.api import deps
from travel_agent.api import parking as api_parking
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.config.settings import Settings
from travel_agent.models.place import Place
from travel_agent.services import parking, usage_service
from travel_agent.services.parking import CarRemark, CarRemarks, ParkingFinder, car_parks_near, judge
from travel_agent.services.place_details_store import InMemoryPlaceDetailsStore
from travel_agent.services.places_store import InMemoryPlacesStore

PLACE = Place("pid", "Quán Bà Tư", "food", "TP HCM", 10.80, 106.68, address="1 Phan Xích Long")
LOT = "Quán có sân rộng, đậu ô tô thoải mái"


class Llm:
	"""Answers with the given remarks and remembers what it was asked."""

	def __init__(self, *remarks, error=None):
		self.remarks, self.error, self.prompts = remarks, error, []

	def run(self, prompt, schema, **_):
		self.prompts.append(prompt)
		if self.error:
			raise self.error
		return CarRemarks(remarks=[CarRemark(text=text, quote=quote, says=says) for text, quote, says in self.remarks])


def tavily(*texts, error=None, title="Review Quán Bà Tư", url="https://blog.example/a"):
	class Client:
		def __init__(self, api_key): ...

		def search(self, query, **_):
			if error:
				raise error
			return {"results": [{"title": title, "content": text, "url": url} for text in texts]}

	return Client


def google(options=None, *reviews, status=200, seen=None):
	def answer(request):
		if seen is not None:
			seen.append(request)
		return httpx.Response(status, json={
			"parkingOptions": options or {},
			"reviews": [{"text": {"text": text}, "authorAttribution": {"displayName": "Minh"}} for text in reviews],
			"googleMapsUri": "https://maps.google.com/x",
		})

	return httpx.MockTransport(answer)


def finder(llm=None, *, web=tavily(), transport=None, **more):
	return ParkingFinder(
		tavily_key="t", google_key="g" if transport else "", llm=llm or Llm(), client_factory=web, transport=transport, **more
	)


def test_the_nearest_car_parks_come_first_and_far_ones_not_at_all():
	parks = [[10.803, 106.68, "Xa hơn", "", ""], [10.801, 106.68, "", "underground", "yes"], [10.806, 106.68, "Quá xa", "", ""]]
	near, next_one = car_parks_near(10.80, 106.68, parks)
	assert (near["metres"], near["minutes"], near["covered"], near["fee"]) == (110, 2, True, True)
	assert (next_one["name"], next_one["fee"]) == ("Xa hơn", None)
	assert car_parks_near(None, None, parks) == []


def test_the_saved_car_parks_are_around_vietnam():
	parks = parking._car_parks()
	assert len(parks) > 3000
	assert all(8 < lat < 24 and 102 < lon < 110 for lat, lon, *_ in parks)
	# Stopping there is dangerous or not for cars.
	names = " ".join(name.lower() for _, _, name, *_ in parks)
	assert not [word for word in ("khẩn cấp", "xe khách", "bến xe", "xe máy") if word in names]


@pytest.mark.parametrize(
	("says", "lot", "level"),
	[
		([], False, "unknown"),
		([], True, "maybe"),
		(["own_lot"], False, "maybe"),
		(["own_lot"], True, "yes"),
		(["nearby"], True, "maybe"),
		(["own_lot", "hard"], True, "hard"),
	],
)
def test_the_careful_answer_wins(says, lot, level):
	assert judge([{"says": item} for item in says], lot) == level


def test_google_and_a_visitor_together_are_sure_but_googles_words_are_not_kept():
	seen = []
	answer, keep = finder(Llm((1, LOT, "own_lot")), transport=google({"freeParkingLot": True}, LOT, seen=seen)).find(PLACE)
	assert answer["level"] == "yes" and answer["remarks"][0]["by"] == "Minh"
	assert keep == []
	assert seen[0].headers["X-Goog-FieldMask"] == "parkingOptions,reviews,googleMapsUri"
	assert "g" not in dict(seen[0].url.params).values()


def test_parking_at_the_kerb_never_counts():
	street = "Đậu ô tô ngoài đường được"
	answer, keep = finder(
		Llm((1, street, "street")), web=tavily(street), transport=google({"freeStreetParking": True, "valetParking": True})
	).find(PLACE)
	assert (answer["level"], answer["remarks"], keep) == ("unknown", [], [])


def test_only_real_words_about_cars_are_shown():
	text = f"{LOT}. Có chỗ để xe, bảo vệ dắt xe."
	llm = Llm((1, "Hầm ô tô 3 tầng", "own_lot"), (9, LOT, "own_lot"), (1, "Có chỗ để xe", "own_lot"), (1, LOT, "own_lot"), (1, LOT, "own_lot"))
	answer, keep = finder(llm, web=tavily(text)).find(PLACE)
	assert [remark["quote"] for remark in answer["remarks"]] == [LOT]
	assert keep == answer["remarks"]


def test_texts_without_cars_or_about_another_place_are_not_read():
	for web in (tavily("Quán Bà Tư có chỗ để xe máy"), tavily(LOT, title="Quán Ông Năm"), tavily(LOT, url="https://www.foody.vn/a")):
		llm = Llm()
		assert finder(llm, web=web).find(PLACE)[1] == []
		assert llm.prompts == []


def test_nothing_is_kept_when_a_search_or_the_reading_failed():
	assert finder(web=tavily(error=RuntimeError())).find(PLACE)[1] is None
	assert finder(Llm(error=RuntimeError()), web=tavily(LOT)).find(PLACE)[1] is None


def test_google_out_of_order_or_used_up_leaves_the_web():
	seen = []
	for more in ({"transport": google(status=500)}, {"transport": google(seen=seen), "may_ask_google": lambda: False}):
		answer, _ = finder(Llm((1, LOT, "own_lot")), web=tavily(LOT), **more).find(PLACE)
		assert answer["level"] == "maybe"
	assert seen == []


class Maps:
	def __init__(self):
		self.queries = []

	def get_place_reviews(self, place_id="", *, data_id="", query=""):
		self.queries.append(query)
		return {"reviews": [{"snippet": LOT, "user": {"name": "Lan"}, "date": "3 tháng trước", "link": "https://g.example"}]}


def test_reviews_the_app_already_has_are_read_first():
	maps, review = Maps(), {"author_first_name": "Ro-Ken", "text": LOT, "relative_date": "3 tháng trước"}
	answer, keep = finder(Llm((1, LOT, "own_lot")), maps=maps).find(PLACE, None, [review])
	assert (answer["level"], answer["remarks"][0]["by"], len(keep)) == ("maybe", "Ro-Ken", 1)
	assert maps.queries == []


def test_serpapi_is_asked_last():
	maps = Maps()
	assert finder(Llm((1, LOT, "own_lot")), web=tavily(LOT), maps=maps).find(PLACE)[0]["level"] == "maybe"
	assert maps.queries == []
	answer, keep = finder(Llm((1, LOT, "own_lot")), maps=maps).find(PLACE)
	assert maps.queries == ["ô tô"]
	assert (answer["remarks"][0]["when"], keep[0]["source"]) == ("3 tháng trước", "reviews")


def test_google_is_not_asked_past_the_cap_or_without_a_count(monkeypatch, usage):
	cfg = Settings(supabase_url="https://x", supabase_key="k", monthly_google=2)
	monkeypatch.setattr(usage_service.Settings, "load", classmethod(lambda cls: cfg))
	assert [usage_service.may_ask_google() for _ in range(3)] == [True, True, False]
	monkeypatch.setattr(usage, "consume", lambda *_: 1 / 0)
	assert usage_service.may_ask_google() is False
	cfg = Settings()
	assert usage_service.may_ask_google() is False


@pytest.fixture
def api(monkeypatch):
	places, details = InMemoryPlacesStore(), InMemoryPlaceDetailsStore()
	places.upsert([PLACE, Place("sg", "Hawker", "food", "Singapore", 1.28, 103.84)])
	asked = []

	class Fake:
		def __init__(self, **more):
			self.more = more

		def find(self, place, saved, reviews):
			asked.append((place.place_id or place.name, saved, self.more["maps"]))
			return {"level": "maybe"}, [{"quote": LOT, "says": "own_lot", "source": "web", "by": "", "when": "", "url": ""}]

	monkeypatch.setattr(api_parking, "ParkingFinder", Fake)
	settings = {"cfg": Settings(trial_tavily_api_key="t", trial_llm_api_key="l", trial_serpapi_api_key="s")}
	app.dependency_overrides |= {
		deps.get_places_store: lambda: places,
		deps.get_details_store: lambda: details,
		deps.get_settings: lambda: settings["cfg"],
		deps.live_details_allowed: lambda: False,
		deps.optional_user: lambda: User("id", "a@x.com") if settings.get("signed_in", True) else None,
	}
	http = TestClient(app)
	http.details, http.asked, http.settings = details, asked, settings
	yield http
	app.dependency_overrides.clear()


def test_an_answer_is_kept_for_the_next_person(api):
	first = api.get("/api/places/pid/parking").json()
	assert (first["answer"], first["can_ask"]) == (None, True)
	assert first["at"] == {"lat": PLACE.lat, "lon": PLACE.lon}
	assert api.post("/api/places/pid/parking").json() == {"answer": {"level": "maybe"}}
	assert api.asked == [("pid", None, None)]
	then = api.get("/api/places/pid/parking").json()
	assert (then["answer"]["level"], then["can_ask"]) == ("maybe", False)
	# The photos and reviews of the place are kept elsewhere.
	assert api.details.get("pid") is None


def test_an_old_answer_is_asked_again(api):
	old = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
	api.details.put("parking:pid", {"remarks": [], "asked_at": old})
	assert api.get("/api/places/pid/parking").json()["can_ask"] is True


def test_when_the_web_knew_nothing_only_google_may_be_asked(api):
	api.details.put("parking:pid", {"remarks": [], "asked_at": datetime.now(timezone.utc).isoformat()})
	without = api.get("/api/places/pid/parking").json()
	assert (without["answer"]["level"], without["can_ask"]) == ("unknown", False)
	api.settings["cfg"] = Settings(google_places_api_key="g")
	assert api.get("/api/places/pid/parking").json()["can_ask"] is True


def test_nothing_is_offered_abroad(api):
	assert api.get("/api/places/sg/parking").json() == {"car_parks": [], "answer": None, "can_ask": False, "at": None}


def test_places_are_asked_about_only_where_parking_is_hard(api):
	beach = {"name": "Quán Biển", "city": "Vũng Tàu", "lat": 10.3465, "lon": 107.0909}
	assert api.post("/api/parking", params=beach).status_code == 422
	key = "parking:quan bien:10.347,107.091"
	now = datetime.now(timezone.utc).isoformat()
	api.details.put(key, {"remarks": [], "asked_at": now})
	found = api.get("/api/parking", params=beach).json()
	# The car parks around it are still shown, and that nobody says anything is not worth a word.
	assert found["car_parks"] and found["at"]
	assert (found["answer"], found["can_ask"]) == (None, False)
	api.details.put(key, {"remarks": [{"quote": LOT, "says": "own_lot"}], "asked_at": now})
	assert api.get("/api/parking", params=beach).json()["answer"]["remarks"]
	hanoi = {"name": "Phở", "city": "Hà Nội", "lat": 21.03, "lon": 105.85}
	assert api.get("/api/parking", params=hanoi).json()["can_ask"] is True


def test_asking_needs_a_sign_in_and_a_known_place(api):
	assert api.get("/api/places/other/parking").status_code == 404
	api.settings["signed_in"] = False
	assert api.post("/api/places/pid/parking").status_code == 401
	assert api.asked == []


SPOT = {"name": "Quán Bà Tư", "city": "TP HCM", "lat": 10.80, "lon": 106.68}


def test_a_place_without_an_id_goes_by_its_name_and_position(api):
	api.settings["cfg"] = Settings(trial_tavily_api_key="t", trial_llm_api_key="l", google_places_api_key="g")
	first = api.get("/api/parking", params=SPOT).json()
	assert first["can_ask"] is True and first["car_parks"] == car_parks_near(10.80, 106.68)
	assert api.post("/api/parking", params=SPOT).json() == {"answer": {"level": "maybe"}}
	assert api.asked == [("Quán Bà Tư", None, None)]
	assert api.get("/api/parking", params=SPOT).json()["answer"]["level"] == "maybe"
	# Another branch with the same name has its own answer.
	assert api.get("/api/parking", params=SPOT | {"lat": 10.85}).json()["answer"] is None


def test_a_place_without_an_id_is_checked_too(api):
	assert api.get("/api/parking", params=SPOT | {"name": "--"}).status_code == 422
	assert api.get("/api/parking", params=SPOT | {"lat": 200}).status_code == 422
	assert api.post("/api/parking", params=SPOT | {"lat": 1.28, "lon": 103.84}).status_code == 422
	api.settings["signed_in"] = False
	assert api.post("/api/parking", params=SPOT).status_code == 401
	assert api.asked == []
