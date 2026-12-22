from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Literal

Pace = Literal["relaxed", "balanced", "packed"]
Transport = Literal["motorbike", "car", "walk", "transit", "taxi"]

# Sightseeing stops per day, not counting meals.
PACE_STOPS: dict[str, tuple[int, int]] = {
	"relaxed": (2, 3),
	"balanced": (3, 4),
	"packed": (5, 6),
}


@dataclass(frozen=True)
class TravelPreferences:
	destination: str
	num_days: int
	start_date: date
	include_flights: bool = False
	include_hotels: bool = False
	departure_airport: str = ""
	arrival_airport: str = ""
	adults: int = 2
	pace: Pace = "balanced"
	breakfast_time: time = time(7, 30)
	lunch_time: time = time(12, 0)
	dinner_time: time = time(18, 30)
	transport: Transport = "motorbike"
	country: str = "VN"
	arrive_time: time | None = None
	leave_time: time | None = None

	@property
	def end_date(self) -> date:
		return self.start_date + timedelta(days=self.num_days)

	@property
	def meal_times(self) -> tuple[time, time, time]:
		return (self.breakfast_time, self.lunch_time, self.dinner_time)
