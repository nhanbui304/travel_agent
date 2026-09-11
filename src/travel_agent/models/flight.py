from dataclasses import dataclass


@dataclass(frozen=True)
class FlightResult:
	airline: str
	flight_number: str
	departure_airport: str
	arrival_airport: str
	departure_time: str
	arrival_time: str
	price: int | float | None = None
	currency: str = "USD"
	stops: int | None = None
	booking_token: str | None = None
