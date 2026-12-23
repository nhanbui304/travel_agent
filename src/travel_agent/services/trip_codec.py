"""Compact JSON serialization for TripRequest and Itinerary."""

from datetime import date, time
import math

from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	ItineraryOption,
	Leg,
	RouteSuggestion,
)
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.countries import get_country

_DEFAULT_MEAL_TIMES = (time(7, 30), time(12, 0), time(18, 30))


def request_to_dict(req: TripRequest) -> dict:
	return {
		"destination": req.destination,
		"num_days": req.num_days,
		"start_date": req.start_date.isoformat(),
		"include_flights": req.include_flights,
		"include_hotels": req.include_hotels,
		"departure_airport": req.departure_airport,
		"adults": req.adults,
		"pace": req.pace,
		"meal_times": [t.strftime("%H:%M") for t in req.meal_times],
		"transport": req.transport,
		"country": req.country,
		"currency": req.currency,
		"rate": req.rate,
		"rate_date": req.rate_date,
		"arrive_time": req.arrive_time.strftime("%H:%M") if req.arrive_time else None,
		"leave_time": req.leave_time.strftime("%H:%M") if req.leave_time else None,
	}


def _rate(value: object) -> float | None:
	if isinstance(value, bool) or not isinstance(value, (int, float)):
		return None
	return float(value) if math.isfinite(value) and value > 0 else None


def request_from_dict(d: dict) -> TripRequest:
	raw_date = d.get("start_date")
	start_date = date.fromisoformat(raw_date) if raw_date else date.today()
	raw_meals = d.get("meal_times")
	if isinstance(raw_meals, list) and len(raw_meals) == 3:
		meal_times = (
			time.fromisoformat(raw_meals[0]),
			time.fromisoformat(raw_meals[1]),
			time.fromisoformat(raw_meals[2]),
		)
	else:
		meal_times = _DEFAULT_MEAL_TIMES
	country = get_country(str(d.get("country") or "VN"))
	arrive, leave = d.get("arrive_time"), d.get("leave_time")
	return TripRequest(
		destination=str(d.get("destination", "")),
		num_days=int(d.get("num_days", 1)),
		start_date=start_date,
		include_flights=bool(d.get("include_flights", False)),
		include_hotels=bool(d.get("include_hotels", False)),
		departure_airport=str(d.get("departure_airport", "")),
		adults=int(d.get("adults", 2)),
		pace=str(d.get("pace", "balanced")),
		meal_times=meal_times,
		transport=str(d.get("transport", "motorbike")),
		country=country.code,
		currency=country.currency,
		rate=_rate(d.get("rate")),
		rate_date=str(d.get("rate_date") or ""),
		arrive_time=time.fromisoformat(arrive) if arrive else None,
		leave_time=time.fromisoformat(leave) if leave else None,
	)


def _activity_to_dict(activity: ItineraryActivity) -> dict:
	data: dict = {
		"day_number": activity.day_number,
		"title": activity.title,
	}
	optional = {
		"description": activity.description,
		"start_time": activity.start_time.strftime("%H:%M") if activity.start_time is not None else None,
		"end_time": activity.end_time.strftime("%H:%M") if activity.end_time is not None else None,
		"location": activity.location,
		"is_meal": activity.is_meal,
		"lat": activity.lat,
		"lon": activity.lon,
		"place_id": activity.place_id,
		"rating": activity.rating,
		"reviews": activity.reviews,
		"thumbnail": activity.thumbnail,
		"category": activity.category,
		"price_min": activity.price_min,
		"price_max": activity.price_max,
		"price_own": activity.price_own,
		"id": activity.id,
		"note": activity.note,
		"locked": activity.locked,
		"must": activity.must,
	}
	for key, value in optional.items():
		if value is None or value == "" or value is False:
			continue
		data[key] = value
	return data


def _activity_from_dict(d: dict, fallback_day: int) -> ItineraryActivity:
	return ItineraryActivity(
		day_number=int(d.get("day_number", fallback_day)),
		title=str(d.get("title", "")),
		description=str(d.get("description") or ""),
		start_time=time.fromisoformat(d["start_time"]) if d.get("start_time") else None,
		end_time=time.fromisoformat(d["end_time"]) if d.get("end_time") else None,
		location=d.get("location"),
		is_meal=bool(d.get("is_meal", False)),
		lat=float(d["lat"]) if d.get("lat") is not None else None,
		lon=float(d["lon"]) if d.get("lon") is not None else None,
		place_id=d.get("place_id"),
		rating=float(d["rating"]) if d.get("rating") is not None else None,
		reviews=int(d["reviews"]) if d.get("reviews") is not None else None,
		thumbnail=str(d["thumbnail"]) if d.get("thumbnail") else None,
		category=str(d["category"]) if d.get("category") else None,
		price_min=d.get("price_min"),
		price_max=d.get("price_max"),
		price_own=d.get("price_own") is True,
		id=str(d["id"]) if d.get("id") else None,
		note=str(d.get("note") or ""),
		locked=bool(d.get("locked", False)),
		must=bool(d.get("must", False)),
	)


def _option_to_dict(option: ItineraryOption) -> dict:
	data: dict = {"name": option.name}
	optional = {
		"place_id": option.place_id,
		"lat": option.lat,
		"lon": option.lon,
		"rating": option.rating,
		"reviews": option.reviews,
		"thumbnail": option.thumbnail,
		"category": option.category,
		"distance_km": option.distance_km,
	}
	for key, value in optional.items():
		if value is None or value == "":
			continue
		data[key] = value
	return data


def _option_from_dict(d: dict) -> ItineraryOption:
	return ItineraryOption(
		name=str(d.get("name", "")),
		place_id=str(d["place_id"]) if d.get("place_id") else None,
		lat=float(d["lat"]) if d.get("lat") is not None else None,
		lon=float(d["lon"]) if d.get("lon") is not None else None,
		rating=float(d["rating"]) if d.get("rating") is not None else None,
		reviews=int(d["reviews"]) if d.get("reviews") is not None else None,
		thumbnail=str(d["thumbnail"]) if d.get("thumbnail") else None,
		category=str(d["category"]) if d.get("category") else None,
		distance_km=float(d["distance_km"]) if d.get("distance_km") is not None else None,
	)


def _encode_duration_matrix(
	matrix: list[list[float | None]] | None,
) -> list[list[int | None]] | None:
	if matrix is None:
		return None
	# Route matrices are stored in seconds in memory; persist rounded minutes to keep JSON compact.
	return [
		[round(cell / 60) if cell is not None else None for cell in row]
		for row in matrix
	]


def _decode_duration_matrix(
	matrix: list[list[float | int | None]] | None,
) -> list[list[float | None]] | None:
	if matrix is None:
		return None
	return [
		[float(cell * 60) if cell is not None else None for cell in row]
		for row in matrix
	]


def _encode_distance_matrix(
	matrix: list[list[float | None]] | None,
) -> list[list[float | None]] | None:
	if matrix is None:
		return None
	# Distance matrices are stored in meters in memory; persist km rounded to 1 decimal.
	return [
		[round(cell / 1000, 1) if cell is not None else None for cell in row]
		for row in matrix
	]


def _decode_distance_matrix(
	matrix: list[list[float | int | None]] | None,
) -> list[list[float | None]] | None:
	if matrix is None:
		return None
	return [
		[float(round(cell * 1000)) if cell is not None else None for cell in row]
		for row in matrix
	]


def _day_to_dict(day: ItineraryDay) -> dict:
	data: dict = {
		"day_number": day.day_number,
		"title": day.title,
		"activities": [_activity_to_dict(a) for a in day.activities],
		"legs": [
			[leg.minutes, leg.km] if leg is not None else None
			for leg in day.legs
		],
	}
	if day.suggestion is not None:
		data["suggestion"] = {
			"order": list(day.suggestion.order),
			"saved_minutes": day.suggestion.saved_minutes,
		}
	if day.duration_matrix is not None:
		data["duration_matrix"] = _encode_duration_matrix(day.duration_matrix)
	if day.distance_matrix is not None:
		data["distance_matrix"] = _encode_distance_matrix(day.distance_matrix)
	if day.warnings:
		data["warnings"] = list(day.warnings)
	return data


def _day_from_dict(d: dict) -> ItineraryDay:
	day_number = int(d.get("day_number", 1))
	raw_suggestion = d.get("suggestion")
	suggestion = (
		RouteSuggestion(
			order=[int(i) for i in raw_suggestion["order"]],
			saved_minutes=int(raw_suggestion["saved_minutes"]),
		)
		if isinstance(raw_suggestion, dict)
		and "order" in raw_suggestion
		and "saved_minutes" in raw_suggestion
		else None
	)
	return ItineraryDay(
		day_number=day_number,
		title=str(d.get("title") or ""),
		activities=[_activity_from_dict(a, day_number) for a in d.get("activities") or []],
		legs=[
			Leg(minutes=int(leg[0]), km=float(leg[1])) if leg is not None else None
			for leg in d.get("legs") or []
		],
		suggestion=suggestion,
		duration_matrix=_decode_duration_matrix(d.get("duration_matrix")),
		distance_matrix=_decode_distance_matrix(d.get("distance_matrix")),
		warnings=[str(w) for w in d.get("warnings") or []],
	)


def itinerary_to_dict(it: Itinerary) -> dict:
	data: dict = {
		"days": [_day_to_dict(day) for day in it.days],
		"flight_results": list(it.flight_results),
		"hotel_results": list(it.hotel_results),
		"notices": list(it.notices),
	}
	if it.start_date is not None:
		data["start_date"] = it.start_date.isoformat()
	if it.options:
		data["options"] = [_option_to_dict(opt) for opt in it.options]
	return data


def itinerary_from_dict(d: dict) -> Itinerary:
	raw_date = d.get("start_date")
	return Itinerary(
		days=[_day_from_dict(day) for day in d.get("days") or []],
		start_date=date.fromisoformat(raw_date) if raw_date else None,
		raw_text="",
		flight_results=list(d.get("flight_results") or []),
		hotel_results=list(d.get("hotel_results") or []),
		notices=list(d.get("notices") or []),
		options=[
			_option_from_dict(opt)
			for opt in d.get("options") or []
			if isinstance(opt, dict) and opt.get("name")
		],
	)
