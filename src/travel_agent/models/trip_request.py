from dataclasses import dataclass, field
from datetime import date, time


@dataclass
class TripRequest:
	destination: str
	num_days: int
	start_date: date
	include_flights: bool = False
	include_hotels: bool = False
	departure_airport: str = ""
	adults: int = 2
	pace: str = "balanced"
	meal_times: tuple[time, time, time] = field(
		default_factory=lambda: (time(7, 30), time(12, 0), time(18, 30))
	)
	transport: str = "motorbike"
