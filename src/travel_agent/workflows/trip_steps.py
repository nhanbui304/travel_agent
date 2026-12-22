"""Make a trip one step at a time, keeping what each step found as plain JSON in between.

TravelWorkflow runs the same work in one go, for LangGraph Studio and scripts/measure_plan.py.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass
import logging

from travel_agent.agents.llm import OutOfTime, StructuredLLM
from travel_agent.config.settings import Settings
from travel_agent.models.chat_schemas import TourStop
from travel_agent.models.itinerary import Itinerary
from travel_agent.models.llm_schemas import ResearchFindings
from travel_agent.models.place import Place
from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.destinations import Destination, resolve_destination
from travel_agent.services.itinerary_service import match_place
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.plan_builder import Candidate, build_options
from travel_agent.services.plan_edit import check_days
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.tour_import import TourSchedule, read_tour, resolve_stops, route_days
from travel_agent.services.trip_codec import (
	itinerary_from_dict,
	itinerary_to_dict,
	request_from_dict,
)
from travel_agent.services.trip_editor import build_itinerary_from_stops
from travel_agent.workflows.travel_graph import TravelGraph

logger = logging.getLogger(__name__)

# A call may run for 300 seconds; the rest is for Google Maps lookups and saving.
LLM_BUDGET = 220.0
# Someone is waiting at the form for this one.
FIND_BUDGET, FIND_DEADLINE = 100.0, 20.0
_CATEGORIES = ("sight", "food", "cafe")


class UnfinishedStep(Exception):
	"""The step did not work out this time. Running it again may help."""

	def __init__(self, state: dict):
		super().__init__("step not finished")
		self.state = state


@dataclass
class TripSteps:
	config: Settings
	places: PlacesStore
	graph_factory: Callable[..., TravelGraph] = TravelGraph

	def run(self, step: str, state: dict) -> dict:
		"""Returns the state for the next step. Raises UnfinishedStep when it should run again."""
		if step == "stops":
			return self._stops(state)
		graph = self.graph_factory(self.config, places_store=self.places)
		graph.llm = StructuredLLM(self.config, budget=LLM_BUDGET)
		graph.llm.used_fallback = state.get("used_fallback", False)
		try:
			found = getattr(graph, _GRAPH_STEPS[step])(_to_graph(state))
		except OutOfTime as error:
			raise UnfinishedStep({**state, "used_fallback": error.use_fallback}) from error
		except ValueError as error:
			# The model answered with a plan that cannot be used.
			logger.warning("step %s gave no usable result: %s", step, error)
			raise UnfinishedStep({**state, "used_fallback": graph.llm.used_fallback}) from error
		if step == "routes" and found.get("itinerary") is not None:
			self._check_hours(found["itinerary"])
		return {**state, **_from_graph(found), "used_fallback": graph.llm.used_fallback}

	def _check_hours(self, itinerary: Itinerary) -> None:
		ids = [activity.place_id for day in itinerary.days for activity in day.activities if activity.place_id]
		try:
			known = self.places.get_many(ids)
		except Exception as error:
			# Opening hours are a bonus; the plan itself is fine without them.
			logger.warning("opening hours failed: %s", type(error).__name__)
			known = {}
		check_days(itinerary, {place_id: place.hours for place_id, place in known.items() if place.hours})

	def _stops(self, state: dict) -> dict:
		request = request_from_dict(state["request"])
		city = request.destination
		stops = [TourStop.model_validate(stop) for stop in state["stops"]]
		catalog = self._catalog(city)
		maps = MapsSearchService(self.config.serpapi_api_key, request.country)

		def lookup(name: str, category: str) -> Place | None:
			known = match_place(name, catalog, destination=city)
			if known is not None or not self.config.serpapi_api_key:
				return known
			try:
				return maps.lookup_place(name, city, category)
			except Exception as error:
				logger.warning("tour lookup failed: %s", type(error).__name__)
				return None

		resolved = resolve_stops(stops, lookup)
		try:
			places = list(resolved.values())
			self.places.upsert(places)
			self.places.add_mentions([place.place_id for place in places], "tour_upload")
		except Exception as error:
			logger.warning("tour places were not saved: %s", type(error).__name__)
		itinerary = build_itinerary_from_stops(stops, resolved, request.start_date)
		found = {place.place_id: place for place in resolved.values()}
		for activity in (a for day in itinerary.days for a in day.activities):
			if activity.place_id in found:
				# The web shows this as the stop's name; the tour's own words stay in the title.
				activity.location = found[activity.place_id].name
		if self.config.ors_api_key or request.transport == "transit":
			routing = RoutingService(self.config.ors_api_key, request.country)
			route_days(itinerary, city, request.transport, routing)
		check_days(itinerary, {place.place_id: place.hours for place in found.values() if place.hours})
		itinerary.options = build_options(
			itinerary, [Candidate(place.place_id, place.name, place.category, place=place) for place in catalog]
		)
		return {**state, "itinerary": itinerary_to_dict(itinerary)}

	def _catalog(self, city: str) -> list[Place]:
		try:
			return [place for category in _CATEGORIES for place in self.places.fresh_places(city, category)]
		except Exception as error:
			logger.warning("tour catalog failed: %s", type(error).__name__)
			return []

	def resolve_destination(self, text: str, hint: str | None = None) -> Destination:
		llm = StructuredLLM(self.config, budget=FIND_BUDGET)
		return resolve_destination(text, llm, deadline=FIND_DEADLINE, hint=hint)

	def read_tour(self, text: str, image: tuple[bytes, str] | None) -> TourSchedule:
		llm = StructuredLLM(self.config, budget=LLM_BUDGET)
		schedule = read_tour(llm, text, image, deadline=self.config.llm_plan_timeout)
		stops = [stop for stop in schedule.stops if stop.name.strip()]
		return TourSchedule(city=schedule.city.strip(), country_code=schedule.country_code, stops=stops)


_GRAPH_STEPS = {
	"research": "_research",
	"places": "_collect_places",
	"plan": "_plan_itinerary",
	"routes": "_optimize_routes",
}


def _to_graph(state: dict) -> dict:
	request: TripRequest = request_from_dict(state["request"])
	breakfast, lunch, dinner = request.meal_times
	graph_state = {
		"preferences": TravelPreferences(
			destination=request.destination,
			num_days=request.num_days,
			start_date=request.start_date,
			pace=request.pace,
			breakfast_time=breakfast,
			lunch_time=lunch,
			dinner_time=dinner,
			transport=request.transport,
			country=request.country,
			arrive_time=request.arrive_time,
			leave_time=request.leave_time,
		),
		"notices": state.get("notices", []),
	}
	if "research" in state:
		graph_state["research"] = ResearchFindings.model_validate(state["research"])
	if "candidates" in state:
		graph_state["candidates"] = [
			Candidate(**{**item, "place": Place(**item["place"]) if item["place"] else None})
			for item in state["candidates"]
		]
	if "itinerary" in state:
		graph_state["itinerary"] = itinerary_from_dict(state["itinerary"])
	return graph_state


def _from_graph(found: dict) -> dict:
	state: dict = {}
	if "notices" in found:
		state["notices"] = found["notices"]
	if "research" in found:
		state["research"] = found["research"].model_dump()
	if "candidates" in found:
		state["candidates"] = [asdict(candidate) for candidate in found["candidates"]]
	itinerary: Itinerary | None = found.get("itinerary")
	if itinerary is not None:
		state["itinerary"] = itinerary_to_dict(itinerary)
	return state
