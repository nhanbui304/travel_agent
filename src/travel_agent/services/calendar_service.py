from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import uuid

from icalendar import Calendar, Event

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, activity_price_kind, format_price
from travel_agent.models.place import normalize_name
from travel_agent.services.maps_links import place_url


def _format_location(place_name: str, destination: str) -> str:
	loc = place_name.strip()
	dest = destination.strip()
	if loc and dest:
		if normalize_name(dest) and normalize_name(dest) in normalize_name(loc):
			return loc
		return f"{loc}, {dest}"
	return loc or dest


def _activity_maps_link(place_name: str, destination: str, lat: float | None, lon: float | None) -> str:
	if lat is not None and lon is not None:
		return f"https://www.google.com/maps/search/?api=1&query={lat},{lon}"
	return place_url(place_name, destination)


def _details(activity: ItineraryActivity, currency: str) -> list[str]:
	price = format_price(activity.price_min, activity.price_max, activity_price_kind(activity), currency)
	lines = [(activity.description or "").strip(), (activity.note or "").strip(), price and f"Giá ước tính: {price}"]
	return [line for line in lines if line]


@dataclass(frozen=True)
class TripEvent:
	# The same each time for the same stop, so that adding the trip again updates the event.
	uid: str
	summary: str
	description: str
	# Dates for a whole day, else the clock time at the place.
	start: date
	end: date
	location: str = ""
	geo: tuple[float, float] | None = None


def _uid(text: str) -> str:
	return f"{uuid.uuid5(uuid.NAMESPACE_URL, text)}@didaydido"


def trip_events(itinerary: Itinerary, start_date: date | None, destination: str, currency: str) -> list[TripEvent]:
	"""One event per timed stop, and one for the whole day with the stops that have no time."""
	start_date = start_date or itinerary.start_date or datetime.today().date()
	events: list[TripEvent] = []
	for day in itinerary.days:
		current_date = start_date + timedelta(days=day.day_number - 1)
		timed = [activity for activity in day.activities if activity.start_time]
		untimed = [activity for activity in day.activities if not activity.start_time]

		if untimed or not timed:
			lines = [line for activity in untimed for line in (_details(activity, currency) or [activity.title])]
			title = day.title or f"Ngày {day.day_number}"
			if timed:
				title = f"Ngày {day.day_number}: {', '.join(activity.title for activity in untimed)}"
			uid = _uid(f"{destination}/{current_date}")
			events.append(TripEvent(uid, title, "\n".join(lines), current_date, current_date + timedelta(days=1)))

		for index, activity in enumerate(timed):
			place_name = (activity.location or activity.title).strip()
			maps_link = _activity_maps_link(place_name, destination, activity.lat, activity.lon)
			start = datetime.combine(current_date, activity.start_time)
			following = timed[index + 1].start_time if index + 1 < len(timed) else None
			if activity.end_time and activity.end_time > activity.start_time:
				end = datetime.combine(current_date, activity.end_time)
			elif following and following > activity.start_time:
				end = datetime.combine(current_date, following)
			else:
				end = start + timedelta(hours=1)
			placed = activity.lat is not None and activity.lon is not None
			events.append(
				TripEvent(
					_uid(f"{destination}/{current_date}/{activity.id or f'{index}/{activity.title}'}"),
					activity.title,
					"\n".join([*_details(activity, currency), maps_link]),
					start,
					end,
					_format_location(place_name, destination),
					(float(activity.lat), float(activity.lon)) if placed else None,
				)
			)
	return events


def generate_ics_content(
	itinerary: Itinerary,
	start_date: date | None = None,
	destination: str = "",
	currency: str = "VND",
) -> bytes:
	calendar = Calendar()
	calendar.add("prodid", "-//AI Travel Planner//project_001//")
	calendar.add("version", "2.0")
	for found in trip_events(itinerary, start_date, destination, currency):
		event = Event()
		event.add("uid", found.uid)
		event.add("summary", found.summary)
		event.add("description", found.description)
		event.add("dtstart", found.start)
		event.add("dtend", found.end)
		event.add("dtstamp", datetime.now(timezone.utc))
		if found.location:
			event.add("location", found.location)
		if found.geo:
			event.add("geo", found.geo)
		calendar.add_component(event)
	return calendar.to_ical()


_ZONES = {
	"VN": "Asia/Ho_Chi_Minh",
	"SG": "Asia/Singapore",
	"HK": "Asia/Hong_Kong",
	"MO": "Asia/Macau",
	"TH": "Asia/Bangkok",
	"MY": "Asia/Kuala_Lumpur",
	"PH": "Asia/Manila",
	"KH": "Asia/Phnom_Penh",
	"LA": "Asia/Vientiane",
	"JP": "Asia/Tokyo",
	"KR": "Asia/Seoul",
	"TW": "Asia/Taipei",
	"GB": "Europe/London",
	"FR": "Europe/Paris",
	"IT": "Europe/Rome",
	"DE": "Europe/Berlin",
	"ES": "Europe/Madrid",
	"CH": "Europe/Zurich",
	"AE": "Asia/Dubai",
}


def time_zone(country: str, itinerary: Itinerary) -> str:
	"""The zone of the trip. Wide countries are split by where the stops are: right for cities, not exact at the borders."""
	points = [(a.lat, a.lon) for day in itinerary.days for a in day.activities if a.lat is not None and a.lon is not None]
	lat, lon = points[0] if points else (None, None)
	code = country.upper()
	if code == "ID":
		if lon is None or lon < 114.5:
			return "Asia/Jakarta"
		return "Asia/Makassar" if lon < 130 else "Asia/Jayapura"
	if code == "AU":
		if lon is None or lon >= 141:
			return "Australia/Brisbane" if lat is not None and lat > -28.2 else "Australia/Sydney"
		if lon < 129:
			return "Australia/Perth"
		return "Australia/Darwin" if lat > -26 else "Australia/Adelaide"
	if code == "US":
		if lon is None or lon > -86:
			return "America/New_York"
		if lon > -102:
			return "America/Chicago"
		if lon > -114.1:
			return "America/Phoenix" if lat < 37 and lon < -109.05 else "America/Denver"
		if lon > -125:
			return "America/Los_Angeles"
		return "Pacific/Honolulu" if lat < 30 else "America/Anchorage"
	return _ZONES.get(code, _ZONES["VN"])


def google_calendar(itinerary: Itinerary, start_date: date | None, destination: str, currency: str, country: str) -> dict:
	"""The trip as Google's Calendar API takes it, for the browser to send. See web/lib/googleCalendar.ts."""
	start_date = start_date or itinerary.start_date or datetime.today().date()
	zone = time_zone(country, itinerary)

	def moment(when: date) -> dict:
		if isinstance(when, datetime):
			return {"dateTime": when.isoformat(), "timeZone": zone}
		return {"date": when.isoformat()}

	return {
		"name": f"{destination or 'Chuyến đi'} {start_date:%d/%m/%Y}",
		"time_zone": zone,
		"start": start_date.isoformat(),
		"events": [
			{
				"summary": event.summary,
				"description": event.description,
				"location": event.location,
				"start": moment(event.start),
				"end": moment(event.end),
				"extendedProperties": {"private": {"didaydido": event.uid}},
			}
			for event in trip_events(itinerary, start_date, destination, currency)
		],
	}
