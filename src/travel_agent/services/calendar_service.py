from datetime import date, datetime, timedelta

from icalendar import Calendar, Event

from travel_agent.models.itinerary import Itinerary


def generate_ics_content(
	itinerary: Itinerary,
	start_date: date | None = None,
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
			event.add("description", "\n".join(activity.description for activity in day.activities))
			event.add("dtstart", current_date)
			event.add("dtend", current_date + timedelta(days=1))
			event.add("dtstamp", datetime.now())
			calendar.add_component(event)
			continue

		for index, activity in enumerate(timed_activities):
			event = Event()
			event.add("summary", activity.title)
			event.add("description", activity.description)
			if activity.location:
				event.add("location", activity.location)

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
