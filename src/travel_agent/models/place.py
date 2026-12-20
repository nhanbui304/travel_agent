from dataclasses import dataclass
import re
from typing import Literal
import unicodedata

PlaceCategory = Literal["food", "cafe", "sight"]
MentionSource = Literal["google_maps", "web", "tour_upload", "chat"]

_NON_ALNUM_PATTERN = re.compile(r"[^a-z0-9]+")


def normalize_name(text: str) -> str:
	"""Lowercase, strip Vietnamese diacritics (including đ/Đ), drop punctuation, collapse spaces."""
	lowered = text.lower().replace("đ", "d")
	decomposed = unicodedata.normalize("NFD", lowered)
	ascii_like = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
	return _NON_ALNUM_PATTERN.sub(" ", ascii_like).strip()


@dataclass
class Place:
	place_id: str
	name: str
	category: str
	city: str
	lat: float
	lon: float
	address: str = ""
	rating: float | None = None
	reviews: int | None = None
	price: str | None = None
	hours: dict | None = None
	thumbnail: str | None = None
	mentions: int = 0
