from dataclasses import dataclass, field
import math
import re
from typing import Iterable, Literal
import unicodedata

PlaceCategory = Literal["food", "cafe", "sight"]
MentionSource = Literal["google_maps", "web", "tour_upload", "chat"]
MEAL_ORDER = ("breakfast", "lunch", "dinner")

_NON_ALNUM_PATTERN = re.compile(r"[^a-z0-9]+")


def merge_meals(*groups: Iterable[str]) -> list[str]:
	"""Union meal tags in canonical order (breakfast, lunch, dinner), deduped."""
	present = {meal for group in groups for meal in group if meal in MEAL_ORDER}
	return [meal for meal in MEAL_ORDER if meal in present]


def normalize_name(text: str) -> str:
	"""Lowercase, strip Vietnamese diacritics (including đ/Đ), drop punctuation, collapse spaces."""
	lowered = text.lower().replace("đ", "d")
	decomposed = unicodedata.normalize("NFD", lowered)
	ascii_like = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
	return _NON_ALNUM_PATTERN.sub(" ", ascii_like).strip()


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
	lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
	h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
	return 2 * 6371.0 * math.asin(math.sqrt(h))


@dataclass
class Place:
	place_id: str
	name: str
	category: str
	city: str
	lat: float | None
	lon: float | None
	address: str = ""
	rating: float | None = None
	reviews: int | None = None
	price: str | None = None
	hours: dict | None = None
	thumbnail: str | None = None
	mentions: int = 0
	meals: list[str] = field(default_factory=list)
	# The article that names it, for a place found on the web. Its position is only roughly right, and it has no place_id.
	source_url: str = ""

	@property
	def key(self) -> str:
		"""Tells places apart, also those that Google did not give an id."""
		return self.place_id or normalize_name(self.name)
