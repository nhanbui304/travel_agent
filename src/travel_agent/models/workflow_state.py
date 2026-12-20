from typing import TypedDict

from travel_agent.models.itinerary import Itinerary
from travel_agent.models.llm_schemas import ResearchFindings
from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.services.plan_builder import Candidate


class TravelWorkflowState(TypedDict, total=False):
	preferences: TravelPreferences
	notes: str
	research: ResearchFindings
	candidates: list[Candidate]
	flight_results: list[dict]
	hotel_results: list[dict]
	itinerary: Itinerary
	notices: list[str]
