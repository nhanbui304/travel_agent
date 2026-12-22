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


def _event(uid: str, summary: str, lines: list[str], start: date, end: date) -> Event:
	event = Event()
	# The same uid each time, so importing the file again updates the event instead of adding another.
	event.add("uid", f"{uuid.uuid5(uuid.NAMESPACE_URL, uid)}@didaydido")
	event.add("summary", summary)
	event.add("description", "\n".join(lines))
	event.add("dtstart", start)
	event.add("dtend", end)
	event.add("dtstamp", datetime.now(timezone.utc))
	return event


def generate_ics_content(
	itinerary: Itinerary,
	start_date: date | None = None,
	destination: str = "",
	currency: str = "VND",
) -> bytes:
	"""One event per timed stop, and one for the whole day with the stops that have no time."""
	calendar = Calendar()
	calendar.add("prodid", "-//AI Travel Planner//project_001//")
	calendar.add("version", "2.0")
	start_date = start_date or itinerary.start_date or datetime.today().date()

	for day in itinerary.days:
		current_date = start_date + timedelta(days=day.day_number - 1)
		timed = [activity for activity in day.activities if activity.start_time]
		untimed = [activity for activity in day.activities if not activity.start_time]

		if untimed or not timed:
			lines = [line for activity in untimed for line in (_details(activity, currency) or [activity.title])]
			title = day.title or f"Ngày {day.day_number}"
			if timed:
				title = f"Ngày {day.day_number}: {', '.join(activity.title for activity in untimed)}"
			uid = f"{destination}/{current_date}"
			calendar.add_component(_event(uid, title, lines, current_date, current_date + timedelta(days=1)))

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
			uid = f"{destination}/{current_date}/{activity.id or f'{index}/{activity.title}'}"
			event = _event(uid, activity.title, [*_details(activity, currency), maps_link], start, end)
			location = _format_location(place_name, destination)
			if location:
				event.add("location", location)
			if activity.lat is not None and activity.lon is not None:
				event.add("geo", (float(activity.lat), float(activity.lon)))
			calendar.add_component(event)

	return calendar.to_ical()
