"""Hotels and flights from Google through SerpAPI. Every search costs one credit."""

from datetime import date
import logging
import re

from serpapi import GoogleSearch

from travel_agent.models.flight import FlightResult
from travel_agent.models.hotel import HotelResult
from travel_agent.services.usage_service import may_search

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 40
MAX_RESULTS = 20


class TravelSearchError(RuntimeError):
	"""Google could not be asked. Says nothing about why, because the reason can hold the key."""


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
		return_date: date | None = None,
		currency: str = "VND",
		adults: int = 1,
		departure_token: str = "",
	) -> list[FlightResult]:
		"""Flights there, or with the token of one of them the flights back. Prices are for both ways."""
		params = {
			"engine": "google_flights",
			"departure_id": departure_id.upper(),
			"arrival_id": arrival_id.upper(),
			"outbound_date": outbound_date.isoformat(),
			"type": "1" if return_date else "2",
			"adults": adults,
			"currency": currency,
		}
		if return_date:
			params["return_date"] = return_date.isoformat()
		if departure_token:
			params["departure_token"] = departure_token
		results = self._ask(params)
		items = [*(results.get("best_flights") or []), *(results.get("other_flights") or [])]
		flights = [_to_flight_result(item, currency) for item in items]
		return [flight for flight in flights if flight][:MAX_RESULTS]

	def search_hotels(
		self,
		destination: str,
		check_in_date: date,
		check_out_date: date,
		adults: int = 2,
		currency: str = "VND",
	) -> list[HotelResult]:
		results = self._ask(
			{
				"engine": "google_hotels",
				"q": f"khách sạn {destination}",
				"check_in_date": check_in_date.isoformat(),
				"check_out_date": check_out_date.isoformat(),
				"adults": adults,
				"currency": currency,
			}
		)
		hotels = [_to_hotel_result(item, currency) for item in results.get("properties") or [] if item.get("name")]
		return hotels[:MAX_RESULTS]

	def _ask(self, params: dict) -> dict:
		if not may_search(self.api_key):
			raise TravelSearchError()
		search = GoogleSearch({**params, "api_key": self.api_key, "gl": "vn", "hl": "vi"})
		# Its own default is most of a day.
		search.timeout = TIMEOUT_SECONDS
		try:
			results = search.get_dict()
		except Exception as error:
			logger.warning("%s failed: %s", params["engine"], type(error).__name__)
			raise TravelSearchError() from None
		if not isinstance(results, dict):
			raise TravelSearchError()
		if results.get("error"):
			if "hasn't returned any results" in str(results["error"]):
				return {}
			logger.warning("%s returned an error response", params["engine"])
			raise TravelSearchError()
		return results


def clock(text: str | None) -> str | None:
	"""Google writes "3:00 PM", or "3:00 CH" in Vietnamese."""
	found = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*(AM|PM|SA|CH)?\s*", text or "", re.IGNORECASE)
	if not found:
		return None
	hour, minute, half = int(found[1]), int(found[2]), (found[3] or "").upper()
	if half:
		hour = hour % 12 + (12 if half in ("PM", "CH") else 0)
	return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None


def _to_flight_result(item: dict, currency: str) -> FlightResult | None:
	legs = item.get("flights") or []
	if not legs:
		return None
	start, end = legs[0].get("departure_airport") or {}, legs[-1].get("arrival_airport") or {}
	start_date, _, start_time = str(start.get("time", "")).partition(" ")
	end_date, _, end_time = str(end.get("time", "")).partition(" ")
	return FlightResult(
		numbers=[leg["flight_number"] for leg in legs if leg.get("flight_number")],
		airlines=list(dict.fromkeys(leg["airline"] for leg in legs if leg.get("airline"))),
		from_place=start.get("id", ""),
		to_place=end.get("id", ""),
		start_date=start_date,
		start_time=start_time,
		end_date=end_date,
		end_time=end_time,
		minutes=item.get("total_duration"),
		via=[stop.get("id", "") for stop in item.get("layovers") or []],
		price=item.get("price"),
		currency=currency,
		logo=legs[0].get("airline_logo"),
		token=item.get("departure_token"),
	)


def _to_hotel_result(item: dict, currency: str) -> HotelResult:
	at = item.get("gps_coordinates") or {}
	photos = item.get("images") or [{}]
	return HotelResult(
		name=item["name"],
		lat=at.get("latitude"),
		lon=at.get("longitude"),
		rating=item.get("overall_rating"),
		reviews=item.get("reviews"),
		stars=item.get("extracted_hotel_class"),
		per_night=(item.get("rate_per_night") or {}).get("extracted_lowest"),
		total=(item.get("total_rate") or {}).get("extracted_lowest"),
		currency=currency,
		check_in_time=clock(item.get("check_in_time")),
		check_out_time=clock(item.get("check_out_time")),
		thumbnail=photos[0].get("thumbnail"),
		link=item.get("link"),
		amenities=[name for name in item.get("amenities") or [] if isinstance(name, str)][:6],
	)
