from dataclasses import dataclass, field


@dataclass(frozen=True)
class HotelResult:
	name: str
	address: str = ""
	rating: float | None = None
	price_per_night: int | float | None = None
	currency: str = "USD"
	amenities: list[str] = field(default_factory=list)
	free_cancellation: bool = False
	link: str | None = None