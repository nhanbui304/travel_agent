from dataclasses import dataclass
from datetime import date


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

	@property
	def end_date(self) -> date:
		from datetime import timedelta

		return self.start_date + timedelta(days=self.num_days)
