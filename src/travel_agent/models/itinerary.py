from dataclasses import dataclass, field
from datetime import date, time


@dataclass
class ItineraryActivity:
	day_number: int
	title: str
	description: str = ""
	start_time: time | None = None
	end_time: time | None = None
	location: str | None = None


@dataclass
class ItineraryDay:
	day_number: int
	title: str = ""
	activities: list[ItineraryActivity] = field(default_factory=list)


@dataclass
class Itinerary:
	days: list[ItineraryDay] = field(default_factory=list)
	start_date: date | None = None
	raw_text: str = ""
	flight_results: list[dict] = field(default_factory=list)
	hotel_results: list[dict] = field(default_factory=list)
