from datetime import date

from serpapi import GoogleSearch

from travel_agent.models.flight import FlightResult
from travel_agent.models.hotel import HotelResult


class TravelSearchService:
	def __init__(self, api_key: str):
		if not api_key:
			raise ValueError("SERPAPI_API_KEY is required for flight or hotel search.")
		self.api_key = api_key

	def search_flights(
		self,
		departure_id: str,
		arrival_id: str,
		outbound_date: date,
		return_date: date,
		currency: str = "VND",
	) -> list[FlightResult]:
		params = {
			"engine": "google_flights",
			"api_key": self.api_key,
			"departure_id": departure_id.upper(),
			"arrival_id": arrival_id.upper(),
			"outbound_date": outbound_date.isoformat(),
			"return_date": return_date.isoformat(),
			"type": "1",
			"currency": currency,
			"gl": "vn",
			"hl": "vi",
		}
		results = GoogleSearch(params).get_dict()
		return [_to_flight_result(item) for item in results.get("best_flights", [])]

	def search_hotels(
		self,
		destination: str,
		check_in_date: date,
		check_out_date: date,
		adults: int = 2,
		currency: str = "VND",
	) -> list[HotelResult]:
		params = {
			"engine": "google_hotels",
			"api_key": self.api_key,
			"q": f"hotels in {destination}",
			"check_in_date": check_in_date.isoformat(),
			"check_out_date": check_out_date.isoformat(),
			"adults": adults,
			"currency": currency,
			"gl": "vn",
			"hl": "vi",
		}
		results = GoogleSearch(params).get_dict()
		return [_to_hotel_result(item) for item in results.get("properties", [])]


def _to_flight_result(item: dict) -> FlightResult:
	segments = item.get("flights", [])
	first = segments[0] if segments else {}
	last = segments[-1] if segments else {}
	departure = first.get("departure_airport", {})
	arrival = last.get("arrival_airport", {})
	return FlightResult(
		airline=first.get("airline", "Unknown airline"),
		flight_number=first.get("flight_number", "Unknown flight"),
		departure_airport=departure.get("id", ""),
		arrival_airport=arrival.get("id", ""),
		departure_time=departure.get("time", ""),
		arrival_time=arrival.get("time", ""),
		price=item.get("price"),
		stops=len(item.get("layovers", [])),
		booking_token=item.get("booking_token"),
	)


def _to_hotel_result(item: dict) -> HotelResult:
	rate = item.get("rate_per_night", {})
	return HotelResult(
		name=item.get("name", "Unknown hotel"),
		address=item.get("address", ""),
		rating=item.get("overall_rating"),
		price_per_night=rate.get("extracted_lowest", item.get("extracted_price")),
		amenities=item.get("amenities", []),
		free_cancellation=item.get("free_cancellation", False),
		link=item.get("link") or item.get("serpapi_property_details_link"),
	)