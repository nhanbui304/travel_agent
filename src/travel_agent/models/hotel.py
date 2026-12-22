from dataclasses import dataclass, field


@dataclass(frozen=True)
class HotelResult:
	name: str
	lat: float | None = None
	lon: float | None = None
	rating: float | None = None
	reviews: int | None = None
	stars: int | None = None
	per_night: int | float | None = None
	# For the whole stay and everybody together.
	total: int | float | None = None
	currency: str = "VND"
	check_in_time: str | None = None
	check_out_time: str | None = None
	thumbnail: str | None = None
	link: str | None = None
	amenities: list[str] = field(default_factory=list)
