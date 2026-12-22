"""The countries a trip can go to, with what people pay with there."""

from dataclasses import dataclass

from travel_agent.models.place import normalize_name


@dataclass(frozen=True)
class Country:
	code: str
	name: str
	currency: str
	# Suggested when only the country is given. Empty: the whole country fits in one trip.
	cities: tuple[str, ...] = ()
	aliases: tuple[str, ...] = ()


# Mainland China is left out: Google Maps, which everything here relies on, is thin and shifted there.
_ALL = (
	Country("VN", "Việt Nam", "VND", ("Hà Nội", "Đà Nẵng", "TP HCM"), ("Vietnam",)),
	Country("SG", "Singapore", "SGD", (), ("Sing", "Xinh-ga-po")),
	Country("HK", "Hong Kong", "HKD", (), ("Hồng Kông", "Hongkong", "Hương Cảng")),
	Country("MO", "Ma Cao", "MOP", (), ("Macau", "Macao")),
	Country("TH", "Thái Lan", "THB", ("Bangkok", "Chiang Mai", "Phuket"), ("Thái", "Thailand")),
	Country("MY", "Malaysia", "MYR", ("Kuala Lumpur", "Penang", "Kota Kinabalu"), ("Mã Lai",)),
	Country("ID", "Indonesia", "IDR", ("Bali", "Jakarta", "Yogyakarta"), ("Indo",)),
	Country("PH", "Philippines", "PHP", ("Manila", "Cebu", "Boracay"), ("Philippin", "Phi")),
	# Places for visitors mostly price in dollars.
	Country("KH", "Campuchia", "USD", ("Phnom Penh", "Siem Reap"), ("Cambodia", "Cam")),
	Country("LA", "Lào", "LAK", ("Viêng Chăn", "Luang Prabang"), ("Laos",)),
	Country("JP", "Nhật Bản", "JPY", ("Tokyo", "Osaka", "Kyoto"), ("Nhật", "Japan")),
	Country("KR", "Hàn Quốc", "KRW", ("Seoul", "Busan", "Jeju"), ("Hàn", "Korea", "South Korea")),
	Country("TW", "Đài Loan", "TWD", ("Đài Bắc", "Đài Trung", "Cao Hùng"), ("Đài", "Taiwan")),
	Country("AU", "Úc", "AUD", ("Sydney", "Melbourne"), ("Australia",)),
	Country("GB", "Anh", "GBP", ("London", "Edinburgh"), ("Anh Quốc", "England", "UK", "United Kingdom")),
	Country("FR", "Pháp", "EUR", ("Paris", "Nice"), ("France",)),
	Country("IT", "Ý", "EUR", ("Rome", "Venice", "Milan"), ("Italy", "Italia")),
	Country("DE", "Đức", "EUR", ("Berlin", "Munich"), ("Germany",)),
	Country("ES", "Tây Ban Nha", "EUR", ("Barcelona", "Madrid"), ("Spain",)),
	Country("CH", "Thụy Sĩ", "CHF", ("Zurich", "Lucerne"), ("Switzerland", "Thụy Sỹ")),
	Country("US", "Mỹ", "USD", ("New York", "Los Angeles", "San Francisco"), ("Hoa Kỳ", "USA", "United States")),
	Country("AE", "UAE", "AED", ("Dubai", "Abu Dhabi"), ("Các tiểu vương quốc Ả Rập Thống nhất",)),
)

COUNTRIES = {country.code: country for country in _ALL}
VIETNAM = COUNTRIES["VN"]
_BY_NAME = {normalize_name(name): country for country in _ALL for name in (country.name, *country.aliases)}


def find_country(text: str) -> Country | None:
	"""The country with exactly this name, with or without accents."""
	return _BY_NAME.get(normalize_name(text))


def get_country(code: str) -> Country:
	return COUNTRIES.get((code or "").upper(), VIETNAM)
