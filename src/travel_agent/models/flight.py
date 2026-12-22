from dataclasses import dataclass, field


@dataclass(frozen=True)
class FlightResult:
	"""One way, with every plane change on it. Dates and times are local, as on the ticket."""

	numbers: list[str]
	airlines: list[str]
	from_place: str
	to_place: str
	start_date: str
	start_time: str
	end_date: str
	end_time: str
	minutes: int | None = None
	# Airports where the plane is changed.
	via: list[str] = field(default_factory=list)
	# For everybody together, and both ways when a way back was asked for.
	price: int | float | None = None
	currency: str = "VND"
	logo: str | None = None
	# Finds the ways back that go with this flight.
	token: str | None = None
