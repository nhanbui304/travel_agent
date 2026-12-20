from datetime import date, time

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.travel_preferences import Pace, TravelPreferences, Transport
from travel_agent.config.settings import Settings, settings
from travel_agent.services.places_store import PlacesStore
from travel_agent.workflows.travel_graph import TravelGraph, _destination_airport


class TravelWorkflow:
	def __init__(self, config: Settings = settings, places_store: PlacesStore | None = None):
		self.graph = TravelGraph(config, places_store=places_store)

	def generate(
		self,
		destination: str,
		num_days: int,
		start_date: date | None = None,
		include_flights: bool = False,
		include_hotels: bool = False,
		departure_airport: str = "",
		adults: int = 2,
		on_step=None,
		pace: Pace = "balanced",
		meal_times: tuple[time, time, time] = (time(7, 30), time(12, 0), time(18, 30)),
		transport: Transport = "motorbike",
		notes: str = "",
	) -> Itinerary:
		preferences = TravelPreferences(
			destination=destination,
			num_days=num_days,
			start_date=start_date or date.today(),
			include_flights=include_flights,
			include_hotels=include_hotels,
			departure_airport=departure_airport,
			arrival_airport=_destination_airport(destination),
			adults=adults,
			pace=pace,
			breakfast_time=meal_times[0],
			lunch_time=meal_times[1],
			dinner_time=meal_times[2],
			transport=transport,
		)
		return self.graph.invoke(
			{
				"preferences": preferences,
				"notes": notes,
				"flight_results": [],
				"hotel_results": [],
			},
			on_step=on_step,
		)
