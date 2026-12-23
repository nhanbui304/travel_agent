from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, time
import math
import re

from travel_agent.models.place import normalize_name

# In whichever currency the trip uses.
MAX_PRICE = 10_000_000
_FOOD_KINDS = frozenset({"food", "cafe", "breakfast", "lunch", "dinner"})
_SIGHT_KINDS = frozenset({"sight", "visit"})
# Places anybody may walk into. Of all others, a price of 0 is only a guess.
_OPEN_PLACE = re.compile(
	r"^(quang truong|bai(?! (da|giu xe|do xe))|cong vien(?! (nuoc|giai tri|khung long|dia chat))|pho di bo|cho|(bo )?ke|ho(?! (boi|ca|coc)))( |$)"
	r"|(^| )(beach|public square|city square)$"
)


def _sanitize_single_price(value: object) -> int | None:
	if value is None or isinstance(value, bool):
		return None
	if isinstance(value, int):
		num = value
	elif isinstance(value, float):
		if not math.isfinite(value):
			return None
		num = int(round(value))
	else:
		return None
	if num < 0 or num > MAX_PRICE:
		return None
	return num


def sanitize_price(
	price_min: int | float | None,
	price_max: int | float | None,
) -> tuple[int | None, int | None]:
	"""Clamp out-of-range/negative prices to None and swap if min > max."""
	lo = _sanitize_single_price(price_min)
	hi = _sanitize_single_price(price_max)
	if lo is not None and hi is not None and lo > hi:
		return hi, lo
	return lo, hi


def _format_vnd_millions(value: int) -> str:
	tenths = (value + 50_000) // 100_000
	whole, frac = divmod(tenths, 10)
	return f"{whole},{frac}" if frac else str(whole)


def _format_vnd_thousands(value: int) -> str:
	return str((value + 500) // 1_000)


def _format_vnd_unit(value: int) -> tuple[str, str]:
	if value == 0:
		return "0", ""
	# Promote values that round to >= 1000k straight to millions so "~1000k" never appears.
	if value >= 999_500:
		return _format_vnd_millions(value), "tr"
	if value >= 1_000:
		return _format_vnd_thousands(value), "k"
	return str(value), "đ"


def _format_range_core(lo: int, hi: int) -> str:
	lo_num, lo_unit = _format_vnd_unit(lo)
	hi_num, hi_unit = _format_vnd_unit(hi)
	if (lo_num, lo_unit) == (hi_num, hi_unit):
		return f"~{hi_num}{hi_unit}"
	if lo_unit == hi_unit or (lo == 0 and hi_unit == "k"):
		return f"~{lo_num}–{hi_num}{hi_unit}"
	return f"~{lo_num}{lo_unit}–{hi_num}{hi_unit}"


def format_price(
	price_min: int | None,
	price_max: int | None,
	kind: str | None = None,
	currency: str = "VND",
) -> str:
	"""Format an estimated per-person price range, or '' when unknown."""
	lo, hi = sanitize_price(price_min, price_max)
	if lo is None and hi is None:
		return ""
	if lo is None:
		lo = hi
	if hi is None:
		hi = lo
	if lo == 0 and hi == 0:
		return "Miễn phí"

	if currency == "VND":
		core = _format_range_core(lo, hi)
	else:
		low, high = (f"{value:,}".replace(",", ".") for value in (lo, hi))
		core = f"~{low if lo == hi else f'{low}–{high}'} {currency}"

	if kind in _FOOD_KINDS:
		return f"{core}/người"
	if kind in _SIGHT_KINDS:
		return f"Vé {core}"
	return core


def activity_price_kind(activity: "ItineraryActivity") -> str:
	if activity.is_meal or activity.category in ("food", "cafe"):
		return "food"
	return "sight"


def format_day_total(activities: Iterable["ItineraryActivity"]) -> str:
	"""Format summed midpoints of known prices rounded to 10k VND, or '' if none known."""
	total = 0.0
	has_any = False
	for activity in activities:
		lo, hi = sanitize_price(activity.price_min, activity.price_max)
		if lo is None and hi is None:
			continue
		has_any = True
		if lo is None:
			total += hi
		elif hi is None:
			total += lo
		else:
			total += (lo + hi) / 2
	if not has_any:
		return ""
	if total == 0:
		return "Miễn phí (ước tính, chưa gồm đi lại, chỗ ở)"
	rounded = ((int(total) + 5_000) // 10_000) * 10_000
	if rounded == 0:
		rounded = 10_000
	return f"{_format_range_core(rounded, rounded)}/người (ước tính, chưa gồm đi lại, chỗ ở)"


@dataclass
class Leg:
	minutes: int
	km: float


@dataclass
class RouteSuggestion:
	order: list[int]
	saved_minutes: int


@dataclass
class ItineraryActivity:
	day_number: int
	title: str
	description: str = ""
	start_time: time | None = None
	end_time: time | None = None
	location: str | None = None
	is_meal: bool = False
	lat: float | None = None
	lon: float | None = None
	place_id: str | None = None
	rating: float | None = None
	reviews: int | None = None
	thumbnail: str | None = None
	category: str | None = None
	price_min: int | None = None
	price_max: int | None = None
	# Set by the web app: a stable id, the traveller's own note, and "keep this time".
	id: str | None = None
	note: str = ""
	locked: bool = False
	# Not to be given up when a day runs late.
	must: bool = False
	# The traveller typed the price, so 0 really means free.
	price_own: bool = False

	def __post_init__(self) -> None:
		self.set_price(self.price_min, self.price_max, own=self.price_own)

	def set_price(self, price_min: int | None, price_max: int | None, own: bool = False) -> None:
		"""A guess of 0 is kept only where nobody pays to get in; otherwise the price is not known."""
		self.price_min, self.price_max = sanitize_price(price_min, price_max)
		self.price_own = own and (self.price_min, self.price_max) != (None, None)
		if self.price_own or self.price_min or self.price_max:
			return
		food = self.is_meal or self.category in ("food", "cafe")
		if food or not _OPEN_PLACE.search(normalize_name(self.location or self.title)):
			self.price_min = self.price_max = None


@dataclass
class ItineraryOption:
	name: str
	place_id: str | None = None
	lat: float | None = None
	lon: float | None = None
	rating: float | None = None
	reviews: int | None = None
	thumbnail: str | None = None
	category: str | None = None
	distance_km: float | None = None


@dataclass
class ItineraryDay:
	day_number: int
	title: str = ""
	activities: list[ItineraryActivity] = field(default_factory=list)
	legs: list[Leg | None] = field(default_factory=list)
	suggestion: RouteSuggestion | None = None
	duration_matrix: list[list[float | None]] | None = None
	distance_matrix: list[list[float | None]] | None = None
	warnings: list[str] = field(default_factory=list)


@dataclass
class Itinerary:
	days: list[ItineraryDay] = field(default_factory=list)
	start_date: date | None = None
	raw_text: str = ""
	flight_results: list[dict] = field(default_factory=list)
	hotel_results: list[dict] = field(default_factory=list)
	notices: list[str] = field(default_factory=list)
	options: list[ItineraryOption] = field(default_factory=list)
