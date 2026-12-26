"""Makes src/travel_agent/data/open_places: where the places of the towns below are, from open data.

Businesses come from the places of Overture Maps, sights from its copy of OpenStreetMap. Free and without a key;
there is a new release every month. Needs pyarrow and takes a few minutes, most of it for named buildings:
	python scripts/open_places.py
	python scripts/open_places.py "Sầm Sơn" "Cô Tô"

A third of the positions in Overture are wrong: many pages are pinned to the middle of their town. So only a
place that is certain enough, and whose namesakes are not somewhere else, is kept. Measured on 445 places the
app knew from Google Maps, 93% of those kept were within 1 km and 1% more than 3 km off.
"""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import sys

import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from travel_agent.models.place import normalize_name  # noqa: E402
from travel_agent.services.maps_search_service import haversine_km  # noqa: E402

OUT = Path(__file__).parents[1] / "src/travel_agent/data/open_places"
BUCKET = "overturemaps-us-west-2/release"

# Middle, and how many degrees around it. Wide enough for the sights people drive out to.
TOWNS = {
	"Hà Nội": (21.0285, 105.8342, 0.15),
	"TP HCM": (10.7769, 106.7009, 0.13),
	"Đà Nẵng": (16.0600, 108.2200, 0.17),
	"Hội An": (15.8800, 108.3380, 0.10),
	"Huế": (16.4637, 107.5909, 0.17),
	"Đà Lạt": (11.9404, 108.4383, 0.20),
	"Vũng Tàu": (10.3700, 107.1000, 0.13),
	"Nha Trang": (12.2440, 109.1920, 0.16),
	"Phú Quốc": (10.2270, 103.9640, 0.24),
	"Sa Pa": (22.3364, 103.8438, 0.15),
	"Hạ Long": (20.9600, 107.0500, 0.20),
	"Ninh Bình": (20.2530, 105.9200, 0.20),
	"Phú Yên": (13.1500, 109.2500, 0.35),
	"Quy Nhơn": (13.7800, 109.2200, 0.22),
	"Phan Thiết": (10.9500, 108.2300, 0.25),
	"Phan Rang": (11.6200, 109.0500, 0.28),
	"Cần Thơ": (10.0340, 105.7700, 0.15),
	"Buôn Ma Thuột": (12.6800, 108.0500, 0.25),
	"Pleiku": (13.9800, 108.0000, 0.20),
	"Măng Đen": (14.6000, 108.2900, 0.15),
	"Hà Giang": (23.0500, 105.1500, 0.40),
	"Cao Bằng": (22.7500, 106.4500, 0.40),
	"Mộc Châu": (20.8500, 104.6500, 0.22),
	"Tam Đảo": (21.4600, 105.6450, 0.08),
	"Mai Châu": (20.6600, 105.0800, 0.12),
	"Cát Bà": (20.7600, 107.0200, 0.15),
	"Hải Phòng": (20.8500, 106.6900, 0.15),
	"Quảng Bình": (17.5300, 106.4500, 0.40),
	"Côn Đảo": (8.6900, 106.6100, 0.12),
	"Lý Sơn": (15.3800, 109.1200, 0.05),
	"Cà Mau": (9.1000, 105.0500, 0.50),
	"Châu Đốc": (10.6300, 105.0500, 0.22),
	"Hà Tiên": (10.3800, 104.4800, 0.15),
	"Tây Ninh": (11.3400, 106.1300, 0.17),
	"Lào Cai": (22.4500, 104.0000, 0.12),
	"Y Tý": (22.6500, 103.6200, 0.12),
	"Bắc Hà": (22.5300, 104.2900, 0.15),
	"Lai Châu": (22.3800, 103.4500, 0.25),
	"Điện Biên Phủ": (21.4000, 103.0500, 0.25),
	"Sơn La": (21.3300, 103.9000, 0.25),
	"Tà Xùa": (21.3000, 104.4500, 0.15),
	"Mù Cang Chải": (21.8000, 104.1500, 0.25),
	"Yên Bái": (21.7500, 104.7500, 0.30),
	"Tuyên Quang": (21.8000, 105.2500, 0.25),
	"Na Hang": (22.4000, 105.4000, 0.20),
	"Ba Bể": (22.4000, 105.6500, 0.25),
	"Thái Nguyên": (21.6000, 105.7800, 0.22),
	"Lạng Sơn": (21.8500, 106.8000, 0.25),
	"Bình Liêu": (21.5300, 107.4000, 0.15),
	"Móng Cái": (21.5000, 107.9500, 0.20),
	"Cô Tô": (20.9800, 107.7600, 0.10),
	"Vân Đồn": (20.9800, 107.4500, 0.20),
	"Bắc Giang": (21.3000, 106.4500, 0.35),
	"Bắc Ninh": (21.1300, 106.0500, 0.15),
	"Phú Thọ": (21.3500, 105.3000, 0.25),
	"Ba Vì": (21.0700, 105.3700, 0.15),
	"Hòa Bình": (20.8000, 105.3500, 0.25),
	"Hải Dương": (20.9800, 106.3500, 0.25),
	"Hưng Yên": (20.7500, 106.0500, 0.20),
	"Hà Nam": (20.5500, 105.8800, 0.20),
	"Nam Định": (20.3000, 106.2500, 0.25),
	"Thái Bình": (20.4500, 106.4000, 0.25),
	"Thanh Hóa": (19.8500, 105.6500, 0.35),
	"Sầm Sơn": (19.7500, 105.8800, 0.12),
	"Pù Luông": (20.4500, 105.2000, 0.15),
	"Vinh": (18.7500, 105.6500, 0.22),
	"Hà Tĩnh": (18.3500, 105.8500, 0.35),
	"Quảng Trị": (16.8500, 107.0500, 0.35),
	"Quảng Ngãi": (15.1000, 108.8500, 0.25),
	"Tam Kỳ": (15.5700, 108.4700, 0.20),
	"Kon Tum": (14.3500, 108.0000, 0.15),
	"Đắk Nông": (12.1000, 107.7500, 0.40),
	"Bảo Lộc": (11.5500, 107.8000, 0.20),
	"Cam Ranh": (11.9500, 109.1800, 0.15),
	"Phú Quý": (10.5300, 108.9400, 0.08),
	"Hồ Tràm": (10.5000, 107.4000, 0.13),
	"Đồng Nai": (11.1000, 107.2000, 0.45),
	"Bình Phước": (11.7500, 106.9500, 0.35),
	"Bình Dương": (11.0500, 106.6500, 0.20),
	"Long An": (10.7000, 106.3000, 0.35),
	"Mỹ Tho": (10.3800, 106.3400, 0.20),
	"Bến Tre": (10.2000, 106.3800, 0.20),
	"Vĩnh Long": (10.2000, 105.9800, 0.20),
	"Trà Vinh": (9.9000, 106.3200, 0.25),
	"Đồng Tháp": (10.5500, 105.6000, 0.35),
	"Long Xuyên": (10.3900, 105.4200, 0.15),
	"Rạch Giá": (10.0200, 105.1000, 0.20),
	"Nam Du": (9.6800, 104.3600, 0.12),
	"Hòn Sơn": (9.8100, 104.6300, 0.08),
	"Hậu Giang": (9.7800, 105.5500, 0.25),
	"Sóc Trăng": (9.6000, 105.9700, 0.25),
	"Bạc Liêu": (9.2800, 105.6500, 0.25),
}

SURE = 0.8
# More than this on one spot are pinned to a town or a street, not to where they are.
SAME_SPOT = 3
# Namesakes farther apart than this are different places, and nothing says which one is meant.
APART_KM = 1

CAFES = {"cafe", "coffee_shop", "non_alcoholic_beverage_venue", "smoothie_juice_bar", "tea_house", "bakery"}
SIGHT_GROUPS = {"cultural_and_historic", "geographic_entities"}
SIGHTS = {
	"museum", "art_gallery", "park", "amusement_park", "zoo", "aquarium", "national_park", "monument", "theatre_venue",
	"public_plaza", "fairgrounds", "recreational_trail_or_path", "farmers_market", "market", "winery",
}  # fmt: skip

# Of OpenStreetMap: the kinds people go to see. Buildings are kept by name, as most have no kind.
OSM = {
	"base/type=land": {"peak", "beach", "island", "islet", "cave_entrance", "volcano", "wood", "forest", "cliff", "dune"},
	"base/type=land_use": {
		"park", "religious", "protected", "national_park", "nature_reserve", "garden", "zoo", "theme_park", "water_park",
		"plaza", "pedestrian", "aquarium", "museum", "marketplace", "attraction",
	},
	"base/type=water": {"lake", "waterfall", "lagoon", "reservoir", "bay", "cape", "hot_spring", "water", "pond"},
	"base/type=infrastructure": {"viewpoint", "artwork", "bridge", "pier", "lighthouse", "monument", "memorial", "plaza"},
}  # fmt: skip
SIGHT_BUILDINGS = {"temple", "church", "cathedral", "pagoda", "shrine", "mosque", "chapel", "museum", "religious", "monastery"}
# "Chùa ...", "Bảo tàng ...": how a sight is called here.
SIGHT_WORDS = tuple(
	f"{word} "
	for word in (
		"chua", "nha tho", "cho", "den", "dinh", "dai noi", "lang", "bao tang", "quang truong", "thien vien", "khu du lich",
		"kdl", "thap", "tuong", "hai dang", "cong vien", "vuon", "bach dinh", "ga", "nha hat", "di tich", "cung", "dien",
		"pho di bo", "nha tu", "thanh", "hang", "dong", "thac", "ho", "doi", "nui", "bai", "cau", "suoi", "van mieu", "ngo mon",
	)
)  # fmt: skip


def dataset(s3, release: str, theme: str) -> ds.Dataset:
	return ds.dataset(f"{BUCKET}/{release}/theme={theme}/", filesystem=s3, format="parquet")


def side(name: str):
	return pc.field("bbox", name)


def around(lat: float, lon: float, reach: float):
	return (side("xmin") > lon - reach) & (side("xmax") < lon + reach) & (side("ymin") > lat - reach) & (side("ymax") < lat + reach)


def read_places(places: ds.Dataset, lat: float, lon: float, reach: float) -> list[dict]:
	columns = {
		"name": pc.field("names", "primary"),
		"kind": pc.field("basic_category"),
		"kinds": pc.field("taxonomy", "hierarchy"),
		"sure": pc.field("confidence"),
		"lat": side("ymin"),
		"lon": side("xmin"),
		"addresses": pc.field("addresses"),
		"status": pc.field("operating_status"),
	}
	return places.to_table(columns=columns, filter=around(lat, lon, reach)).to_pylist()


def read_osm(s3, release: str, theme: str, towns: list[str]) -> list[dict]:
	"""Everything with a name in all these towns at once, because each look at a theme takes long."""
	inside = None
	for at in map(TOWNS.get, towns):
		inside = around(*at) if inside is None else inside | around(*at)
	columns = {
		"name": pc.field("names", "primary"),
		"kind": pc.field("class"),
		"group": pc.field("subtype"),
		**{key: side(key) for key in ("xmin", "xmax", "ymin", "ymax")},
	}
	rows = dataset(s3, release, theme).to_table(columns=columns, filter=inside & pc.field("names", "primary").is_valid()).to_pylist()
	return [{**row, "theme": theme} for row in rows]


def is_sight_name(name: str) -> bool:
	return f"{normalize_name(name)} ".startswith(SIGHT_WORDS)


def kind_of(row: dict) -> str | None:
	kind, group = row["kind"], (row["kinds"] or [None])[0]
	if group == "food_and_drink" and kind not in SIGHTS:
		return "cafe" if kind in CAFES else "food"
	if group in SIGHT_GROUPS or kind in SIGHTS:
		return "sight"
	return None


def keep_places(rows: list[dict], town: str) -> list[list]:
	"""Name, kind, latitude, longitude and address of those that can be trusted, one for each name."""
	spots = Counter((round(row["lat"], 4), round(row["lon"], 4)) for row in rows)
	named = defaultdict(list)
	for row in rows:
		kind = row["name"] and row["status"] in (None, "open") and kind_of(row)
		name = kind and normalize_name(row["name"])
		if name and len(name) > 3 and name != normalize_name(town) and (row["sure"] or 0) >= SURE:
			if spots[round(row["lat"], 4), round(row["lon"], 4)] <= SAME_SPOT:
				named[name].append((row, kind))
	kept = []
	for found in named.values():
		# The position settles a tie, so that the same data always makes the same file.
		row, kind = max(found, key=lambda item: (item[0]["sure"], item[0]["lat"], item[0]["lon"], item[0]["name"]))
		if all(_near(row, other) for other, _ in found):
			address = next((item["freeform"] for item in row["addresses"] or [] if item.get("freeform")), "")
			kept.append([" ".join(row["name"].split())[:120], kind, round(row["lat"], 5), round(row["lon"], 5), address[:120]])
	return sorted(kept)


def _near(one: dict, other: dict) -> bool:
	return haversine_km((one["lat"], one["lon"]), (other["lat"], other["lon"])) <= APART_KM


def keep_osm(rows: list[dict], town: str) -> list[list]:
	lat, lon, reach = TOWNS[town]
	named = defaultdict(list)
	for row in rows:
		middle = {"lat": (row["ymin"] + row["ymax"]) / 2, "lon": (row["xmin"] + row["xmax"]) / 2}
		if abs(middle["lat"] - lat) > reach or abs(middle["lon"] - lon) > reach:
			continue
		if row["theme"].startswith("buildings"):
			wanted = {row["kind"], row["group"]} & SIGHT_BUILDINGS or is_sight_name(row["name"])
		else:
			wanted = {row["kind"], row["group"]} & OSM[row["theme"]]
		name = normalize_name(row["name"])
		if wanted and len(name) > 3 and name != normalize_name(town):
			named[name].append({**middle, "name": row["name"]})
	kept = []
	for found in named.values():
		row = min(found, key=lambda item: (item["lat"], item["lon"], item["name"]))
		if all(_near(row, other) for other in found):
			kept.append([" ".join(row["name"].split())[:120], "sight", round(row["lat"], 5), round(row["lon"], 5), ""])
	return sorted(kept)


def write(town: str, source: str, places: list[list]) -> None:
	OUT.mkdir(parents=True, exist_ok=True)
	text = json.dumps(places, ensure_ascii=False, separators=(",", ":"))
	# Without a time in it, so an unchanged town is an unchanged file.
	(OUT / f"{normalize_name(town).replace(' ', '-')}.{source}.json.gz").write_bytes(gzip.compress(text.encode(), 9, mtime=0))
	print(town, source, len(places), flush=True)


def wanted_towns() -> list[str]:
	"""Those named on the command line, else all."""
	if unknown := set(sys.argv[1:]) - set(TOWNS):
		sys.exit(f"not in TOWNS: {', '.join(sorted(unknown))}")
	return sys.argv[1:] or list(TOWNS)


def main() -> None:
	towns = wanted_towns()
	s3 = fs.S3FileSystem(anonymous=True, region="us-west-2", connect_timeout=10, request_timeout=60)
	folders = s3.get_file_info(fs.FileSelector(BUCKET))
	release = max(info.base_name for info in folders if info.type == fs.FileType.Directory)
	print("release", release, flush=True)
	places = dataset(s3, release, "places/type=place")
	with ThreadPoolExecutor(4) as pool:
		for town, rows in zip(towns, pool.map(lambda town: read_places(places, *TOWNS[town]), towns)):
			write(town, "overture", keep_places(rows, town))
		themes = [*OSM, "buildings/type=building"]
		osm = [row for rows in pool.map(lambda theme: read_osm(s3, release, theme, towns), themes) for row in rows]
	for town in towns:
		write(town, "osm", keep_osm(osm, town))


if __name__ == "__main__":
	main()
