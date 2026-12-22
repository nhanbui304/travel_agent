import json

from fastapi.testclient import TestClient
import httpx
import pytest

from travel_agent.api import deps
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.models.place import Place
from travel_agent.services.favourites_store import InMemoryFavourites, SupabaseFavourites
from travel_agent.services.places_store import InMemoryPlacesStore, SupabasePlacesStore


def place(place_id, category="sight", city="Đà Lạt", rating=4.5, reviews=1000):
	return Place(place_id, f"Chỗ {place_id}", category, city, 11.9, 108.4, rating=rating, reviews=reviews)


@pytest.fixture
def api():
	places, favourites = InMemoryPlacesStore(), InMemoryFavourites()
	places.upsert([
		place("few", rating=5.0, reviews=5),
		place("best", rating=4.8, reviews=9000),
		place("good", rating=4.4),
		place("cafe", "cafe"),
		place("hue", city="Huế"),
	])
	who = {"email": "a@x.com"}
	app.dependency_overrides |= {
		deps.get_places_store: lambda: places,
		deps.get_favourites_store: lambda: favourites,
		deps.optional_user: lambda: User("id", who["email"]) if who["email"] else None,
	}
	http = TestClient(app)

	def call(method, path, email="a@x.com", **more):
		who["email"] = email
		return http.request(method, f"/api{path}", **more)

	call.favourites = favourites
	yield call
	app.dependency_overrides.clear()


def ids(answer):
	return [found["place_id"] for found in answer.json()["places"]]


def test_a_heart_is_kept_and_taken_back(api):
	kept = api("PUT", "/favourites/good")
	assert kept.json()["name"] == "Chỗ good" and kept.json()["city"] == "Đà Lạt"
	api("PUT", "/favourites/hue")
	api("PUT", "/favourites/good")
	assert ids(api("GET", "/favourites")) == ["hue", "good"]
	assert ids(api("GET", "/favourites", "b@x.com")) == []
	assert api("DELETE", "/favourites/good").json() == {}
	assert api("DELETE", "/favourites/good").status_code == 200
	assert ids(api("GET", "/favourites")) == ["hue"]


def test_needs_a_known_place_and_a_person(api):
	assert api("PUT", "/favourites/nowhere").status_code == 404
	for method, path in (("GET", "/favourites"), ("PUT", "/favourites/good"), ("DELETE", "/favourites/good")):
		assert api(method, path, None).status_code == 401


def test_best_rated_places_until_enough_people_love_one(api):
	assert ids(api("GET", "/loved?city=da lat", None)) == ["best", "cafe", "good", "few"]
	for person in ("a@x.com", "b@x.com"):
		api("PUT", "/favourites/good", person)
	two = api("GET", "/loved?city=Đà Lạt", None)
	assert ids(two)[0] == "best" and "loved" not in two.text
	api("PUT", "/favourites/good", "c@x.com")
	three = api("GET", "/loved?city=Đà Lạt", None)
	assert ids(three)[0] == "good" and three.json()["places"][0]["loved"] == 3
	assert "@" not in three.text


def test_a_few_of_each_kind(api):
	store = InMemoryPlacesStore()
	store.upsert([place(f"s{n}") for n in range(9)] + [place("c", "cafe", reviews=1)])
	app.dependency_overrides[deps.get_places_store] = lambda: store
	found = ids(api("GET", "/loved?city=Đà Lạt"))
	assert len(found) == 6 and "c" in found


def test_ratings_still_show_when_favourites_are_down(api, caplog):
	def broken(*_):
		raise RuntimeError("a@x.com")

	api.favourites.counts = api.favourites.mine = api.favourites.add = broken
	assert ids(api("GET", "/loved?city=Đà Lạt"))[0] == "best"
	assert api("GET", "/favourites").status_code == 503
	assert api("PUT", "/favourites/good").status_code == 503
	assert "a@x.com" not in caplog.text


def test_supabase_requests():
	asked = []

	def answer(request: httpx.Request):
		asked.append(request)
		if request.url.path.endswith("favourite_counts"):
			return httpx.Response(200, json=[{"place_id": "p", "people": 4}])
		return httpx.Response(200, json=[{"place_id": "p"}])

	store = SupabaseFavourites("https://x.supabase.co", "sb_secret_k", transport=httpx.MockTransport(answer))
	store.add("a@x.com", "p")
	store.remove("a@x.com", "p")
	assert store.mine("a@x.com") == ["p"]
	assert store.counts(["p"]) == {"p": 4}
	assert store.counts([]) == {}
	assert [request.method for request in asked] == ["POST", "DELETE", "GET", "POST"]
	assert json.loads(asked[0].content) == {"email": "a@x.com", "place_id": "p"}
	assert dict(asked[1].url.params) == {"email": "eq.a@x.com", "place_id": "eq.p"}
	assert asked[2].url.params["email"] == "eq.a@x.com"

	rows = [{"place_id": "p", "name": "P", "category": "sight", "city_norm": "da lat", "lat": 1, "lon": 2}]
	places = SupabasePlacesStore("https://x.supabase.co", "k", transport=httpx.MockTransport(lambda request: asked.append(request) or httpx.Response(200, json=rows)))
	assert places.popular("Đà Lạt", 300)[0].place_id == "p"
	assert asked[-1].url.params["city_norm"] == "eq.da lat" and asked[-1].url.params["limit"] == "300"
