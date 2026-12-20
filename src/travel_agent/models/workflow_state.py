from typing import TypedDict

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.place import Place
from travel_agent.models.travel_preferences import TravelPreferences


class TravelWorkflowState(TypedDict, total=False):
	preferences: TravelPreferences
	research_results: str
	fetched_pages: list[dict]
	candidate_places: list[Place]
	flight_results: list[dict]
	hotel_results: list[dict]
	itinerary: Itinerary
