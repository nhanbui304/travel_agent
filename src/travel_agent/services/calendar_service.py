from datetime import date, datetime, timedelta

from icalendar import Calendar, Event

from travel_agent.models.itinerary import Itinerary, activity_price_kind, format_price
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


def generate_ics_content(
	itinerary: Itinerary,
	start_date: date | None = None,
	destination: str = "",
) -> bytes:
	"""Create one VEVENT per timed activity and a fallback event per empty day."""
	calendar = Calendar()
	calendar.add("prodid", "-//AI Travel Planner//project_001//")
	calendar.add("version", "2.0")
	start_date = start_date or itinerary.start_date or datetime.today().date()

	for day in itinerary.days:
		current_date = start_date + timedelta(days=day.day_number - 1)
		timed_activities = [activity for activity in day.activities if activity.start_time]

		if not timed_activities:
			event = Event()
			event.add("summary", day.title or f"Day {day.day_number} Itinerary")
			fallback_lines: list[str] = []
			for activity in day.activities:
				if activity.description:
					fallback_lines.append(activity.description)
				price_text = format_price(
					activity.price_min,
					activity.price_max,
					activity_price_kind(activity),
				)
				if price_text:
					fallback_lines.append(f"Giá ước tính: {price_text}")
			event.add("description", "\n".join(fallback_lines))
			event.add("dtstart", current_date)
			event.add("dtend", current_date + timedelta(days=1))
			event.add("dtstamp", datetime.now())
			calendar.add_component(event)
			continue

		for index, activity in enumerate(timed_activities):
			event = Event()
			event.add("summary", activity.title)
			place_name = (activity.location or activity.title).strip()
			location = _format_location(place_name, destination)
			if location:
				event.add("location", location)

			maps_link = _activity_maps_link(place_name, destination, activity.lat, activity.lon)
			desc_lines: list[str] = []
			if activity.description and activity.description.strip():
				desc_lines.append(activity.description.strip())
			price_text = format_price(
				activity.price_min,
				activity.price_max,
				activity_price_kind(activity),
			)
			if price_text:
				desc_lines.append(f"Giá ước tính: {price_text}")
			desc_lines.append(maps_link)
			event.add("description", "\n".join(desc_lines))

			if activity.lat is not None and activity.lon is not None:
				event.add("geo", (float(activity.lat), float(activity.lon)))

			event_start = datetime.combine(current_date, activity.start_time)
			next_start = (
				timed_activities[index + 1].start_time
				if index + 1 < len(timed_activities)
				else None
			)
			event_end = (
				datetime.combine(current_date, next_start)
				if next_start and next_start > activity.start_time
				else event_start + timedelta(hours=1)
			)
			event.add("dtstart", event_start)
			event.add("dtend", event_end)
			event.add("dtstamp", datetime.now())
			calendar.add_component(event)

	return calendar.to_ical()
