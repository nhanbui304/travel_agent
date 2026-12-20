from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.place import Place
from travel_agent.services.place_search import (
	PlaceSearchResult,
	infer_search_category,
	load_catalog_places,
	search_destination_places,
	trip_destination_center,
)
from travel_agent.services.places_store import InMemoryPlacesStore


class _FakeMaps:
	def __init__(self, places=None, api_key="test-key", boom=False):
		self.api_key = api_key
		self.places = places or []
		self.boom = boom
		self.calls = []

	def search_places(self, query: str, city: str, category: str) -> list[Place]:
		self.calls.append((query, city, category))
		if self.boom:
			raise RuntimeError("SerpAPI down")
		return list(self.places)


def _p(pid: str, name: str, lat: float, lon: float, category: str = "food") -> Place:
	return Place(
		place_id=pid,
		name=name,
		category=category,
		city="Vũng Tàu",
		lat=lat,
		lon=lon,
		rating=4.5,
		reviews=320,
	)


def test_search_scopes_query_filters_far_upserts_and_caches():
	store = InMemoryPlacesStore()
	near = _p("p-near", "Hải sản Gành Hào", 10.355, 107.064)
	far = _p("p-far", "Quán quá xa", 11.500, 108.500)  # > 60 km from Vũng Tàu
	maps = _FakeMaps([near, far])
	cache: dict[tuple[str, str], PlaceSearchResult] = {}
	center = (10.345, 107.080)

	res1 = search_destination_places(
		"hải sản",
		"Vũng Tàu",
		maps,
		store,
		center=center,
		cache=cache,
	)
	assert res1.is_error is False
	assert [p.place_id for p in res1.places] == ["p-near"]
	assert maps.calls == [("hải sản, Vũng Tàu", "Vũng Tàu", "food")]
	# Upserted into catalog store
	catalog = load_catalog_places(store, "Vũng Tàu")
	assert [p.place_id for p in catalog] == ["p-near"]

	# Second call with same normalized (destination, query) hits session cache
	res2 = search_destination_places(
		"  Hải Sản ",
		"Vung Tau",
		maps,
		store,
		center=center,
		cache=cache,
	)
	assert res2 is res1
	assert len(maps.calls) == 1


def test_search_handles_empty_missing_key_and_errors():
	store = InMemoryPlacesStore()
	cache: dict[tuple[str, str], PlaceSearchResult] = {}

	no_maps = search_destination_places("bánh khọt", "Vũng Tàu", None, store, cache=cache)
	assert no_maps.is_error is True
	assert no_maps.places == []
	assert no_maps.message

	err_maps = _FakeMaps(boom=True)
	err_res = search_destination_places("bánh khọt", "Vũng Tàu", err_maps, store, cache=cache)
	assert err_res.is_error is True
	assert err_res.places == []
	assert err_res.message
	# Transient errors are not cached
	assert cache == {}

	empty_maps = _FakeMaps([])
	empty_res = search_destination_places("xyz", "Vũng Tàu", empty_maps, store, cache=cache)
	assert empty_res.is_error is False
	assert empty_res.places == []
	assert "Không tìm thấy" in empty_res.message
	# Empty results are not cached so subsequent searches can recover
	assert cache == {}


def test_real_maps_service_errors_propagate_and_are_not_cached(monkeypatch):
	from travel_agent.services import maps_search_service
	from travel_agent.services.maps_search_service import MapsSearchService

	class BoomGoogleSearch:
		def __init__(self, params):
			pass

		def get_dict(self):
			raise ConnectionError("network down")

	monkeypatch.setattr(maps_search_service, "GoogleSearch", BoomGoogleSearch)
	store = InMemoryPlacesStore()
	cache: dict[tuple[str, str], PlaceSearchResult] = {}
	maps = MapsSearchService("fake-key")

	res = search_destination_places("hải sản", "Vũng Tàu", maps, store, cache=cache)
	assert res.is_error is True
	assert res.places == []
	assert "Không tìm được" in res.message
	assert cache == {}

	# Also test SerpAPI {"error": "..."} JSON payload
	class ErrorPayloadSearch:
		def __init__(self, params):
			pass

		def get_dict(self):
			return {"error": "Invalid API key"}

	monkeypatch.setattr(maps_search_service, "GoogleSearch", ErrorPayloadSearch)
	res2 = search_destination_places("hải sản", "Vũng Tàu", maps, store, cache=cache)
	assert res2.is_error is True
	assert cache == {}


def test_infer_category_and_trip_center():
	assert infer_search_category("cà phê view biển") == "cafe"
	assert infer_search_category("bánh khọt") == "food"
	assert infer_search_category("hải sản") == "food"
	assert infer_search_category("ngọn hải đăng") == "sight"

	it = Itinerary(
		days=[
			ItineraryDay(
				1,
				activities=[
					ItineraryActivity(1, "A", lat=10.30, lon=107.06),
					ItineraryActivity(1, "B", lat=10.34, lon=107.08),
					ItineraryActivity(1, "C", lat=10.38, lon=107.10),
				],
			)
		]
	)
	assert trip_destination_center(it) == (10.34, 107.08)
