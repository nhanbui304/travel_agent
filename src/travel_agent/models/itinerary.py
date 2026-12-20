from dataclasses import dataclass, field
from datetime import date, time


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
