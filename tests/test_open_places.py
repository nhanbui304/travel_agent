"""Positions from open data: the right place, or none at all."""

import gzip
import json
from pathlib import Path

import pytest

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.llm_schemas import ResearchPlace, ResearchFindings
from travel_agent.models.place import Place, haversine_km
from travel_agent.services import open_places
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.open_places import find_open_place, search_open_places
from travel_agent.services.places_store import InMemoryPlacesStore
from travel_agent.services.plan_builder import Candidate, build_candidates, build_options

_OSM = [
	["Chùa Linh Phước", "sight", 11.9447, 108.4996, ""],
	["Hồ Xuân Hương", "sight", 11.9416, 108.4483, ""],
	["Nhà Hát Sông Cam Ly", "sight", 11.94, 108.42, ""],
	["Tả Nung", "sight", 11.9, 108.36, ""],
	["Đỉnh Núi Phan Xi Păng", "sight", 11.8, 108.4, ""],
	["Đèo Prenn", "sight", 11.88, 108.46, ""],
	["Đường Trần Quốc Toản", "sight", 11.93, 108.45, ""],
]
_OVERTURE = [
	["Đèo Prenn", "sight", 11.93, 108.44, ""],
	["Đỉnh Gió Hú", "cafe", 11.93, 108.44, ""],
	["Tiệm Cà Phê Túi Mơ To", "cafe", 11.9554, 108.4623, "31 Sào Nam"],
	["Bánh Căn Lệ", "food", 11.9478, 108.4402, "27 Yersin"],
	["Lẩu Gà Lá É Tao Ngộ", "food", 11.9333, 108.4501, "5 Ba Tháng Tư"],
	["Quán Gió", "food", 11.94, 108.44, ""],
	["Quán Gió Đà Lạt", "food", 11.99, 108.44, ""],
	["Cơm Niêu Như Ngọc", "food", 11.55, 108.0, ""],
	["Hồ Xuân Hương", "cafe", 11.95, 108.43, ""],
	["Chợ Hải Sản Du Lịch Phước Lâm", "sight", 11.7, 108.4, ""],
	["Nướng Ngói Cu Đức Nguyễn Công Trứ", "food", 11.95, 108.43, ""],
]


@pytest.fixture(autouse=True)
def _files(open_data):
	for source, rows in (("osm", _OSM), ("overture", _OVERTURE)):
		(open_data / f"da-lat.{source}.json.gz").write_bytes(gzip.compress(json.dumps(rows).encode()))


@pytest.mark.parametrize(
	"name, category, found",
	[
		("Bánh căn Lệ", "food", "Bánh Căn Lệ"),
		("banh can le", "food", "Bánh Căn Lệ"),
		("Chùa Linh Phước Đà Lạt", "sight", "Chùa Linh Phước"),
		("Túi Mơ To", "cafe", "Tiệm Cà Phê Túi Mơ To"),
		("Lẩu gà lá é", "food", "Lẩu Gà Lá É Tao Ngộ"),
		("Bản Tả Nung", "sight", "Tả Nung"),
		("Núi Fansipan", "sight", "Đỉnh Núi Phan Xi Păng"),
		# Of the two with this name, the lake.
		("Hồ Xuân Hương", "sight", "Hồ Xuân Hương"),
	],
)
def test_a_place_is_found_by_its_name(name, category, found):
	place = find_open_place(name, "Đà Lạt", category)
	assert place and place.name == found
	assert place.place_id == "" and place.rating is None and place.city == "Đà Lạt"


@pytest.mark.parametrize(
	"name, category",
	[
		("Quán Gió", "food"),  # two of them, 5 km apart
		("Cơm Niêu Như Ngọc", "food"),  # too far to drive for a meal
		("Chợ hải sản", "sight"),  # part of a much longer name
		("Trần Quốc Toản", "sight"),  # a street
		("Sông Cam Ly", "sight"),  # a theatre named after it
		("Quán ăn", "food"),
		("Đà Lạt", "sight"),
		("Bánh Căn Lệ", "sight"),
		("Không có quán này", "food"),
		("", "food"),
	],
)
def test_nothing_is_better_than_the_wrong_place(name, category):
	assert find_open_place(name, "Đà Lạt", category) is None


def test_openstreetmap_is_believed_when_the_two_do_not_agree():
	assert find_open_place("Đèo Prenn", "Đà Lạt", "sight").lat == 11.88


def test_the_town_may_be_written_in_other_ways():
	for city in ("Đà Lạt", "da lat", "Dalat", "TP Đà Lạt", "Thành phố Đà Lạt", "Đà Lạt, Lâm Đồng", "Lâm Đồng"):
		assert find_open_place("Bánh Căn Lệ", city, "food"), city
	for city in ("Singapore", "", "Hà Nội"):
		assert find_open_place("Bánh Căn Lệ", city, "food") is None, city


def test_a_place_far_from_the_trip_is_left_out():
	assert find_open_place("Chùa Linh Phước", "Đà Lạt", "sight", near=(10.0, 106.0)) is None


def test_the_search_box_finds_half_typed_names():
	assert [place.name for place in search_open_places("Đà Lạt", "bánh că")] == ["Bánh Căn Lệ"]
	assert search_open_places("Đà Lạt", "zzz") == []
	assert search_open_places("Singapore", "bánh") == []
	assert len(search_open_places("Đà Lạt", "q", limit=1)) == 1


def test_google_maps_is_only_asked_for_what_open_data_does_not_know(monkeypatch):
	asked = []

	def search(self, query, city, category, **_):
		asked.append(query)
		return [Place("g1", "Từ Google", category, city, 11.94, 108.44)]

	monkeypatch.setattr(MapsSearchService, "search_places", search)
	maps = MapsSearchService("key")
	assert maps.lookup_place("Bánh Căn Lệ", "Đà Lạt", "food").name == "Bánh Căn Lệ"
	assert asked == []
	assert maps.lookup_place("Quán Mới Mở", "Đà Lạt", "food").place_id == "g1"
	assert maps.lookup_place("Bánh Căn Lệ", "Đà Lạt", "food", google_only=True).place_id == "g1"
	assert MapsSearchService("key", "SG").lookup_place("Bánh Căn Lệ", "Đà Lạt", "food").place_id == "g1"
	assert len(asked) == 3


def test_open_places_work_without_a_key():
	assert MapsSearchService("").lookup_place("Bánh Căn Lệ", "Đà Lạt", "food").name == "Bánh Căn Lệ"
	assert MapsSearchService("").lookup_place("Quán Mới Mở", "Đà Lạt", "food") is None


def test_a_place_without_an_id_is_not_saved():
	store = InMemoryPlacesStore()
	place = find_open_place("Bánh Căn Lệ", "Đà Lạt", "food")
	store.upsert([place])
	store.add_mentions([place.place_id], "web")
	assert store.fresh_places("Đà Lạt", "food") == []


def test_places_without_an_id_are_still_different_places():
	names = ["Bánh Căn Lệ", "Lẩu gà lá é", "Chùa Linh Phước"]
	resolved = {name: find_open_place(name, "Đà Lạt") for name in names}
	findings = ResearchFindings(places=[ResearchPlace(name=name, kind="sight") for name in names])
	candidates = build_candidates([], findings, resolved)
	assert [cand.name for cand in candidates] == names

	cands = [Candidate(f"P{i}", cand.name, "sight", place=cand.place) for i, cand in enumerate(candidates, 1)]
	options = build_options(Itinerary(days=[]), cands)
	assert len(options) == 3 and all(option.place_id is None for option in options)


def test_the_files_in_the_app_are_whole(monkeypatch):
	folder = Path(open_places.__file__).parents[1] / "data" / "open_places"
	monkeypatch.setattr(open_places, "_FOLDER", folder)
	open_places._towns.cache_clear()
	open_places._load.cache_clear()
	assert len(set(open_places._towns().values())) >= 30
	for city, name, where in (
		("Sa Pa", "Núi Fansipan", (22.303, 103.775)),
		("Sa Pa", "Bản Tả Van", (22.303, 103.89)),
		("Mũi Né", "Bàu Trắng", (11.06, 108.42)),
		("Hồ Chí Minh", "Chợ Bến Thành", (10.772, 106.698)),
	):
		place = find_open_place(name, city, "sight")
		assert place is None or haversine_km((place.lat, place.lon), where) < 3, (name, place)
	assert find_open_place("Chợ Bến Thành", "Sài Gòn", "sight")
