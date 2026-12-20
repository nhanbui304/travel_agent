import sys
from pathlib import Path


SRC_PATH = Path(__file__).resolve().parents[2]
if str(SRC_PATH) not in sys.path:
	sys.path.insert(0, str(SRC_PATH))

from dataclasses import asdict
from datetime import date
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.models.workflow_state import TravelWorkflowState
from travel_agent.workflows.travel_graph import TravelGraph, _destination_airport


class StudioState(TypedDict, total=False):
	destination: str
	num_days: int
	start_date: str
	include_flights: bool
	include_hotels: bool
	departure_airport: str
	adults: int
	pace: str
	transport: str
	research_results: str
	fetched_pages: list[dict]
	flight_results: list[dict]
	hotel_results: list[dict]
	itinerary: dict


_core = TravelGraph()


def _preferences(state: StudioState) -> TravelPreferences:
	start_date = date.fromisoformat(state.get("start_date", date.today().isoformat()))
	return TravelPreferences(
		destination=state["destination"],
		num_days=int(state["num_days"]),
		start_date=start_date,
		include_flights=state.get("include_flights", False),
		include_hotels=state.get("include_hotels", False),
		departure_airport=state.get("departure_airport", ""),
		arrival_airport=_destination_airport(state["destination"]),
		adults=int(state.get("adults", 2)),
		pace=state.get("pace", "balanced"),
		transport=state.get("transport", "motorbike"),
	)


def _core_state(state: StudioState) -> TravelWorkflowState:
	return {
		"preferences": _preferences(state),
		"research_results": state.get("research_results", ""),
		"fetched_pages": state.get("fetched_pages", []),
		"flight_results": state.get("flight_results", []),
		"hotel_results": state.get("hotel_results", []),
	}


def research(state: StudioState) -> dict:
	return _core._research(_core_state(state))


def fetch_sources(state: StudioState) -> dict:
	return _core._fetch_sources(_core_state(state))


def search_flights(state: StudioState) -> dict:
	return _core._search_flights(_core_state(state))


def search_hotels(state: StudioState) -> dict:
	return _core._search_hotels(_core_state(state))


def plan_itinerary(state: StudioState) -> dict:
	result = _core._plan_itinerary(_core_state(state))
	return {"itinerary": asdict(result["itinerary"])}


def route_flights(state: StudioState) -> Literal["search_flights", "route_hotels"]:
	return "search_flights" if state.get("include_flights", False) else "route_hotels"


def route_hotels(state: StudioState) -> Literal["search_hotels", "plan_itinerary"]:
	return "search_hotels" if state.get("include_hotels", False) else "plan_itinerary"


def build_graph():
	builder = StateGraph(StudioState)
	builder.add_node("research", research)
	builder.add_node("fetch_sources", fetch_sources)
	builder.add_node("search_flights", search_flights)
	builder.add_node("route_hotels", lambda _: {})
	builder.add_node("search_hotels", search_hotels)
	builder.add_node("plan_itinerary", plan_itinerary)
	builder.add_edge(START, "research")
	builder.add_edge("research", "fetch_sources")
	builder.add_conditional_edges(
		"fetch_sources",
		route_flights,
		{"search_flights": "search_flights", "route_hotels": "route_hotels"},
	)
	builder.add_conditional_edges(
		"search_flights",
		route_hotels,
		{"search_hotels": "search_hotels", "plan_itinerary": "plan_itinerary"},
	)
	builder.add_conditional_edges(
		"route_hotels",
		route_hotels,
		{"search_hotels": "search_hotels", "plan_itinerary": "plan_itinerary"},
	)
	builder.add_edge("search_hotels", "plan_itinerary")
	builder.add_edge("plan_itinerary", END)
	return builder.compile()


graph = build_graph()
