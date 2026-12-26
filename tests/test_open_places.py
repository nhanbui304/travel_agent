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
from travel_agent.services.open_places import famous_places, find_open_place, search_open_places, stays_near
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


_STAYS = [
	["Khách Sạn Gần", "hotel", 11.941, 108.441, "1 Yersin", "+842633822222"],
	["Khách Sạn Xa", "hotel", 11.97, 108.47, "", ""],
	["Khách Sạn Giữa", "hotel", 11.95, 108.45, "", ""],
	["Nhà Lá", "homestay", 11.99, 108.49, "", "+84912345678"],
	["Khách Sạn Gần", "hotel", 11.96, 108.46, "9 Yersin", ""],
]


def test_stays_are_the_nearest_of_each_kind(open_data):
	(open_data / "da-lat.stays.json.gz").write_bytes(gzip.compress(json.dumps(_STAYS).encode()))
	open_places._stays.cache_clear()
	found = stays_near("Đà Lạt, Lâm Đồng", [(11.94, 108.44), (11.942, 108.442)], per_kind=2)
	# A name stands for one place in the list, so of two with the same name it is the nearer one.
	assert [(stay["name"], stay["kind"]) for stay in found] == [
		("Khách Sạn Gần", "hotel"), ("Khách Sạn Giữa", "hotel"), ("Nhà Lá", "homestay"),
	]
	assert found[0] == {
		"name": "Khách Sạn Gần", "kind": "hotel", "lat": 11.941, "lon": 108.441, "address": "1 Yersin", "phone": "+842633822222",
	}
	# Without any stop yet: around the middle of the town.
	assert stays_near("Đà Lạt", [])[0]["address"] == "9 Yersin"
	assert stays_near("Tokyo", [(35.6, 139.7)]) == [] == stays_near("Huế", [])


def test_the_saved_stays_can_be_used():
	folder = Path(open_places.__file__).parents[1] / "data" / "open_places"
	files = list(folder.glob("*.stays.json.gz"))
	assert len(files) == 92
	rows = [row for path in files for row in json.loads(gzip.decompress(path.read_bytes()))]
	assert len(rows) > 10_000
	kinds = {"hotel", "homestay", "resort", "villa", "hostel", "guesthouse", "apartment", "camping"}
	assert {kind for _, kind, *_ in rows} == kinds
	assert all(name and 8 < lat < 23.5 and 102 < lon < 110 for name, _, lat, lon, *_ in rows)
	assert not [phone for *_, phone in rows if phone and not (phone.startswith("+84") and len(phone) in (12, 13))]


def test_famous_places_returns_sights_in_order_and_joins_lookup_and_search(open_data):
	rows = [
		["Quảng trường Lâm Viên", "sight", 11.9408, 108.4449, ""],
		["Đồi chè Cầu Đất", "sight", 11.838, 108.555, "Xuân Trường"],
	]
	(open_data / "da-lat.famous.json.gz").write_bytes(gzip.compress(json.dumps(rows).encode()))
	open_places._towns.cache_clear()
	open_places._load.cache_clear()
	open_places._famous.cache_clear()

	found = famous_places("Đà Lạt")
	assert [p.name for p in found] == ["Quảng trường Lâm Viên", "Đồi chè Cầu Đất"]
	assert all(p.place_id == "" and p.category == "sight" and p.city == "Đà Lạt" for p in found)
	assert famous_places("Lâm Đồng")[0].city == "Lâm Đồng"
	assert famous_places("Singapore") == []
	assert famous_places("Không Có") == []

	# find_open_place and search_open_places know famous sights too.
	tea = find_open_place("Đồi chè Cầu Đất", "Đà Lạt", "sight")
	assert tea is not None and tea.lat == 11.838
	assert [p.name for p in search_open_places("Đà Lạt", "cầu đấ")] == ["Đồi chè Cầu Đất"]


def test_new_town_aliases_resolve_and_never_collide_with_towns(open_data):
	import sys

	scripts_dir = str(Path(__file__).parents[1] / "scripts")
	if scripts_dir not in sys.path:
		sys.path.insert(0, scripts_dir)
	from open_places import TOWNS
	from travel_agent.models.place import normalize_name

	slugs = {normalize_name(town).replace(" ", "-") for town in TOWNS}
	squeezed_towns = {slug.replace("-", "") for slug in slugs}
	seen_aliases: set[str] = set()
	for slug, aliases in open_places._ALIASES.items():
		assert slug in slugs, f"alias target {slug} not in TOWNS"
		own = slug.replace("-", "")
		for alias in aliases:
			key = alias.replace(" ", "")
			assert key not in squeezed_towns - {own}, f"alias {alias!r} collides with another town"
			assert key not in seen_aliases, f"duplicate alias {alias!r}"
			seen_aliases.add(key)

	for slug in ("vinh", "ba-be", "dien-bien-phu", "quang-tri", "dong-thap", "hoi-an", "my-tho", "rach-gia", "chau-doc"):
		(open_data / f"{slug}.famous.json.gz").write_bytes(gzip.compress(b"[]"))
	open_places._towns.cache_clear()
	for city, expected in (
		("Cửa Lò", "vinh"),
		("Nghệ An", "vinh"),
		("Bắc Kạn", "ba-be"),
		("Điện Biên", "dien-bien-phu"),
		("Đồng Hà", "quang-tri"),
		("Đông Hà", "quang-tri"),
		("Sa Đéc", "dong-thap"),
		("Cao Lãnh", "dong-thap"),
		("Quảng Nam", "hoi-an"),
		("Tiền Giang", "my-tho"),
		("Kiên Giang", "rach-gia"),
		("An Giang", "chau-doc"),
	):
		assert open_places._town(city) == expected, city


def test_the_saved_famous_sights_are_whole():
	import sys

	scripts_dir = str(Path(__file__).parents[1] / "scripts")
	if scripts_dir not in sys.path:
		sys.path.insert(0, scripts_dir)
	from open_places import TOWNS
	from travel_agent.models.place import normalize_name

	folder = Path(open_places.__file__).parents[1] / "data" / "open_places"
	files = list(folder.glob("*.famous.json.gz"))
	assert len(files) == 92
	for town, (tlat, tlon, _) in TOWNS.items():
		slug = normalize_name(town).replace(" ", "-")
		path = folder / f"{slug}.famous.json.gz"
		assert path.exists(), f"missing famous file for {town}"
		rows = json.loads(gzip.decompress(path.read_bytes()))
		seen: set[str] = set()
		for row in rows:
			assert len(row) == 5, (town, row)
			name, kind, lat, lon, address = row
			assert name and kind == "sight" and isinstance(address, str), (town, row)
			assert 8.0 < lat < 23.5 and 102.0 < lon < 110.0, (town, row)
			assert haversine_km((tlat, tlon), (lat, lon)) <= 60.0, (town, row)
			norm = normalize_name(name)
			assert norm not in seen, f"duplicate sight {name!r} in {town}"
			seen.add(norm)
