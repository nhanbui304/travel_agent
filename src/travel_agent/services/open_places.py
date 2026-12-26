"""Where a named place is, from open data kept with the app. Free, and without asking anybody.

scripts/open_places.py makes the files. They know names, kinds and positions, but no ratings, photos or opening hours.
"""

from collections import defaultdict
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
from statistics import median

from travel_agent.models.place import Place, haversine_km, normalize_name

_FOLDER = Path(__file__).parents[1] / "data" / "open_places"
_SOURCES = ("famous", "osm", "overture")
_APART_KM = 1
# Nobody drives farther than this for a restaurant, so one farther off is a namesake.
_MEAL_KM = 15

# What people call a town, next to the name of its files.
_ALIASES = {
	"tp-hcm": ("ho chi minh", "sai gon", "hcm", "hcmc", "tphcm", "ho chi minh city"),
	"vung-tau": ("ba ria vung tau",),
	"da-lat": ("lam dong",),
	"nha-trang": ("khanh hoa",),
	"ha-long": ("quang ninh", "vinh ha long"),
	"ninh-binh": ("trang an", "tam coc"),
	"phu-yen": ("tuy hoa",),
	"quy-nhon": ("binh dinh", "qui nhon"),
	"phan-thiet": ("mui ne", "binh thuan"),
	"phan-rang": ("ninh thuan", "vinh hy", "phan rang thap cham"),
	"buon-ma-thuot": ("dak lak", "buon me thuot", "dak lac"),
	"pleiku": ("gia lai",),
	"quang-binh": ("phong nha", "dong hoi"),
	"hue": ("thua thien hue",),
	"hoi-an": ("quang nam",),
	"tam-dao": ("vinh phuc",),
	"vinh": ("cua lo", "nghe an"),
	"ba-be": ("bac kan", "bac can", "ho ba be"),
	"dien-bien-phu": ("dien bien",),
	"quang-tri": ("dong ha",),
	"dong-thap": ("sa dec", "cao lanh"),
	"my-tho": ("tien giang",),
	"rach-gia": ("kien giang",),
	"chau-doc": ("an giang",),
	"phu-tho": ("viet tri",),
	"ha-nam": ("phu ly",),
	"dak-nong": ("gia nghia", "ta dung"),
	"ho-tram": ("ho coc",),
	"dong-nai": ("bien hoa",),
	"binh-phuoc": ("dong xoai",),
	"binh-duong": ("thu dau mot",),
	"long-an": ("tan an",),
	"hau-giang": ("vi thanh",),
}
_TOWN_KINDS = ("thanh pho ", "tp ", "tinh ", "thi xa ", "thi tran ", "huyen ", "dao ")
# They say what a place is, not which one.
_PLAIN = frozenset(
	"quan nha hang tiem an cafe ca phe coffee restaurant the khu du lich kdl di tich lich su dac san ngon va o tai".split()
)
# "Bản Tả Van" is "Tả Van" in the data, and the other way round.
_KINDS_OF_SIGHT = ("nui ", "dinh nui ", "dinh ", "ban ", "lang ", "thon ", "xa ", "khu du lich ", "bai bien ", "bai ")
_SAME_SIGHT = _PLAIN | {word for kind in _KINDS_OF_SIGHT for word in kind.split()}
_FANSIPAN = re.compile(r"\b(phan xi pang|phan xi phang|phan si pang|fan si pan|phanxipang)\b")
_STREETS = ("duong ", "ngo ", "hem ", "kiet ")


def _plain(name: str) -> str:
	return _FANSIPAN.sub("fansipan", normalize_name(name))


def _squeeze(name: str) -> str:
	return name.replace(" ", "")


@lru_cache(maxsize=1)
def _towns() -> dict[str, str]:
	slugs = {path.name.split(".")[0] for path in _FOLDER.glob("*.json.gz")}
	towns = {_squeeze(alias): slug for slug, aliases in _ALIASES.items() if slug in slugs for alias in aliases}
	return towns | {slug.replace("-", ""): slug for slug in slugs}


def _town(city: str) -> str | None:
	# "Đà Lạt, Lâm Đồng" is about the first of the two.
	name = normalize_name(city.split(",")[0])
	for kind in ("", *_TOWN_KINDS):
		if name.startswith(kind) and (found := _towns().get(_squeeze(name.removeprefix(kind)))):
			return found
	return None


class _Town:
	def __init__(self, slug: str) -> None:
		self.rows: list[tuple[str, list]] = []
		self.from_famous = 0
		self.from_osm = 0
		self.by_name: dict[str, list[int]] = defaultdict(list)
		self.by_word: dict[str, set[int]] = defaultdict(set)
		self.own = slug.replace("-", " ")
		for source in _SOURCES:
			path = _FOLDER / f"{slug}.{source}.json.gz"
			for row in json.loads(gzip.decompress(path.read_bytes())) if path.exists() else []:
				name = _plain(row[0])
				self.by_name[self.short(name)].append(len(self.rows))
				for word in set(name.split()):
					self.by_word[word].add(len(self.rows))
				self.rows.append((name, row))
			if source == "famous":
				self.from_famous = len(self.rows)
			elif source == "osm":
				self.from_osm = len(self.rows)
		self.middle = (
			(median(row[2] for _, row in self.rows), median(row[3] for _, row in self.rows))
			if self.rows
			else (0.0, 0.0)
		)

	def short(self, name: str) -> str:
		"""Without the town at its end: "Chùa Linh Phước Đà Lạt" is "Chùa Linh Phước"."""
		cut = name.removesuffix(f" {self.own}")
		return cut if len(cut.split()) > 1 else name


@lru_cache(maxsize=8)
def _load(slug: str) -> _Town:
	return _Town(slug)


def _place(row: list, city: str) -> Place:
	name, kind, lat, lon, address = row
	return Place("", name, kind, city, lat, lon, address=address)


def find_open_place(name: str, city: str, category: str = "", near: tuple[float, float] | None = None, max_km: float = 40.0) -> Place | None:
	"""The place with this name, or None when it is unknown or could be several."""
	slug = _town(city)
	wanted = _plain(name)
	if slug is None or not wanted or _town(name) == slug:
		return None
	town = _load(slug)

	def fits(index: int) -> bool:
		_, (_, kind, lat, lon, _) = town.rows[index]
		if category and (kind == "sight") != (category == "sight"):
			return False
		if kind != "sight" and haversine_km(near or town.middle, (lat, lon)) > _MEAL_KM:
			return False
		return near is None or haversine_km(near, (lat, lon)) <= max_km

	short = town.short(wanted)
	found = [index for index in town.by_name.get(short, ()) if fits(index)]
	if not found:
		found = [index for index in _with_words(town, short) if fits(index)]
	if not found and category in ("", "sight"):
		cores = {short.removeprefix(kind) for kind in _KINDS_OF_SIGHT if short.startswith(kind)}
		names = cores | {f"{kind}{short}" for kind in _KINDS_OF_SIGHT}
		found = [index for name in names if len(name) > 5 for index in town.by_name.get(name, ()) if fits(index)]
	# Curated famous sights and OpenStreetMap are the better ones for sights, also when several sources know the place.
	famous = [index for index in found if index < town.from_famous]
	sights = [index for index in found if index < town.from_osm]
	found = famous or sights or found
	points = [tuple(town.rows[index][1][2:4]) for index in found]
	if not found or any(haversine_km(points[0], point) > _APART_KM for point in points):
		return None
	return _place(town.rows[found[0]][1], city)


def _with_words(town: _Town, wanted: str) -> list[int]:
	"""Places whose longer name has this one in it, when it has at least two words that say something."""
	words = wanted.split()
	while words and words[0] in _PLAIN:
		words.pop(0)
	while words and words[-1] in _PLAIN:
		words.pop()
	if sum(word not in _PLAIN and word not in town.own.split() for word in words) < 2:
		return []
	together = set.intersection(*(town.by_word.get(word, set()) for word in words))
	phrase = f" {' '.join(words)} "

	def fits(index: int) -> bool:
		name, (_, kind, *_) = town.rows[index]
		before, found, _ = f" {name} ".partition(phrase)
		# "Chợ hải sản" is not "Chợ hải sản du lịch Phước Lâm".
		if not found or len(words) * 2 < len(town.short(name).split()) or name.startswith(_STREETS):
			return False
		# "Sông Hương" is not "Nhà hát Sông Hương".
		return kind != "sight" or _SAME_SIGHT.issuperset(before.split())

	return sorted(index for index in together if fits(index))


def search_open_places(city: str, query: str, limit: int = 8) -> list[Place]:
	"""Places with all these words in the name, those that start with them first."""
	slug = _town(city)
	words = _plain(query).split()
	if slug is None or not words:
		return []
	town = _load(slug)
	last = words[-1]
	# The last word may still be half typed.
	ends = [indexes for word, indexes in town.by_word.items() if word.startswith(last)]
	together = set().union(*ends)
	for word in words[:-1]:
		together &= town.by_word.get(word, set())
	start = " ".join(words)

	def rank(index: int) -> tuple:
		name = town.rows[index][0]
		# "Bánh căn" comes before "Bánh canh".
		return not name.startswith(start), last not in name.split(), len(name), index

	order = sorted(together, key=rank)
	found: dict[str, Place] = {}
	for index in order:
		found.setdefault(town.short(town.rows[index][0]), _place(town.rows[index][1], city))
		if len(found) >= limit:
			break
	return list(found.values())


@lru_cache(maxsize=8)
def _famous(slug: str) -> list[list]:
	path = _FOLDER / f"{slug}.famous.json.gz"
	return json.loads(gzip.decompress(path.read_bytes())) if path.exists() else []


def famous_places(city: str) -> list[Place]:
	"""Well-known sights of a Vietnamese town, in order of fame. Empty for unknown or foreign towns."""
	slug = _town(city)
	return [_place(row, city) for row in _famous(slug)] if slug else []


@lru_cache(maxsize=8)
def _stays(slug: str) -> list[list]:
	path = _FOLDER / f"{slug}.stays.json.gz"
	return json.loads(gzip.decompress(path.read_bytes())) if path.exists() else []


def stays_near(city: str, stops: list[tuple[float, float]], per_kind: int = 30) -> list[dict]:
	"""Hotels, homestays and so on, the nearest to all the stops first, and so many of each kind. No prices or ratings.

	scripts/open_stays.py makes the files.
	"""
	slug = _town(city)
	rows = _stays(slug) if slug else []
	if not rows:
		return []
	around = stops or [(median(row[2] for row in rows), median(row[3] for row in rows))]
	names: set[str] = set()
	count: dict[str, int] = defaultdict(int)
	found = []
	for name, kind, lat, lon, address, phone in sorted(rows, key=lambda row: sum(haversine_km((row[2], row[3]), stop) for stop in around)):
		if count[kind] < per_kind and name not in names:
			names.add(name)
			count[kind] += 1
			found.append({"name": name, "kind": kind, "lat": lat, "lon": lon, "address": address, "phone": phone})
	return found
