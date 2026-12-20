from dataclasses import asdict
from datetime import date
import logging
from typing import Literal

from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from langgraph.graph import END, START, StateGraph

from travel_agent.agents.planner import create_planner
from travel_agent.agents.researcher import create_researcher
from travel_agent.config.settings import Settings, settings
from travel_agent.models.itinerary import Itinerary
from travel_agent.models.workflow_state import TravelWorkflowState
from travel_agent.prompts.planner_prompts import (
	PLANNER_CLEANUP_REQUEST,
	PLANNER_REPAIR_REQUEST,
	PLANNER_REQUEST,
	schedule_rules,
)
from travel_agent.prompts.researcher_prompts import RESEARCH_REQUEST
from travel_agent.services.itinerary_service import (
	needs_itinerary_cleanup,
	parse_itinerary_text,
)
from travel_agent.services.route_optimizer import compute_legs, suggest_order
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.travel_search_service import TravelSearchService
from travel_agent.services.web_content_service import fetch_source_pages

logger = logging.getLogger(__name__)


def _planner_context(state: TravelWorkflowState) -> str:
	"""Keep external research within a context budget suitable for small models."""
	research = str(state.get("research_results", ""))[:10000]
	pages = [
		{"url": page.get("url", ""), "content": page.get("content", "")[:2000]}
		for page in state.get("fetched_pages", [])[:5]
	]
	flights = state.get("flight_results", [])[:4]
	hotels = state.get("hotel_results", [])[:4]
	return (
		f"Nghiên cứu:\n{research}\n"
		f"Nguồn web chọn lọc:\n{pages}\n"
		f"Chuyến bay:\n{flights}\n"
		f"Khách sạn:\n{hotels}"
	)



def _ensure_ok(result: RunOutput, step: str) -> RunOutput:
	"""Agno returns errors as content instead of raising; surface them instead."""
	if result.status == RunStatus.error:
		raise RuntimeError(f"Bước {step} lỗi khi gọi LLM: {str(result.content)[:300]}")
	return result


class TravelGraph:
	def __init__(self, config: Settings = settings):
		self.config = config
		self.researcher = create_researcher(config)
		self.planner = create_planner(config)
		self.graph = self._build_graph()

	def invoke(self, state: TravelWorkflowState, on_step=None) -> Itinerary:
		"""Run the graph; on_step(node_name) is called after each node finishes."""
		itinerary = None
		for update in self.graph.stream(state, stream_mode="updates"):
			for node_name, node_output in update.items():
				if on_step:
					on_step(node_name)
				if node_output and "itinerary" in node_output:
					itinerary = node_output["itinerary"]
		if itinerary is None:
			raise ValueError("Workflow kết thúc nhưng không tạo được lịch trình.")
		return itinerary

	def _build_graph(self):
		builder = StateGraph(TravelWorkflowState)
		builder.add_node("research", self._research)
		builder.add_node("fetch_sources", self._fetch_sources)
		builder.add_node("search_flights", self._search_flights)
		builder.add_node("route_hotels", lambda _: {})
		builder.add_node("search_hotels", self._search_hotels)
		builder.add_node("plan_itinerary", self._plan_itinerary)
		builder.add_node("optimize_routes", self._optimize_routes)
		builder.add_edge(START, "research")
		builder.add_edge("research", "fetch_sources")
		builder.add_conditional_edges(
			"fetch_sources",
			self._route_flights,
			{"search_flights": "search_flights", "route_hotels": "route_hotels"},
		)
		builder.add_conditional_edges(
			"search_flights",
			self._route_hotels,
			{"search_hotels": "search_hotels", "plan_itinerary": "plan_itinerary"},
		)
		builder.add_conditional_edges(
			"route_hotels",
			self._route_hotels,
			{"search_hotels": "search_hotels", "plan_itinerary": "plan_itinerary"},
		)
		builder.add_conditional_edges(
			"search_hotels",
			lambda _: "plan_itinerary",
			{"plan_itinerary": "plan_itinerary"},
		)
		builder.add_edge("plan_itinerary", "optimize_routes")
		builder.add_edge("optimize_routes", END)
		return builder.compile()

	def _research(self, state: TravelWorkflowState) -> dict:
		preferences = state["preferences"]
		result: RunOutput = self.researcher.run(
			RESEARCH_REQUEST.format(
				destination=preferences.destination,
				num_days=preferences.num_days,
			),
			stream=False,
		)
		_ensure_ok(result, "nghiên cứu")
		return {"research_results": result.content}

	def _search_flights(self, state: TravelWorkflowState) -> dict:
		preferences = state["preferences"]
		departure_airport = preferences.departure_airport
		if not departure_airport:
			raise ValueError("Departure airport IATA code is required for flight search.")
		service = TravelSearchService(self.config.serpapi_api_key)
		flights = service.search_flights(
			departure_id=departure_airport,
			arrival_id=preferences.arrival_airport,
			outbound_date=preferences.start_date,
			return_date=preferences.end_date,
		)
		return {"flight_results": [asdict(flight) for flight in flights]}

	def _fetch_sources(self, state: TravelWorkflowState) -> dict:
		pages = fetch_source_pages(state.get("research_results", ""))
		return {"fetched_pages": pages}

	def _search_hotels(self, state: TravelWorkflowState) -> dict:
		preferences = state["preferences"]
		service = TravelSearchService(self.config.serpapi_api_key)
		hotels = service.search_hotels(
			destination=preferences.destination,
			check_in_date=preferences.start_date,
			check_out_date=preferences.end_date,
			adults=preferences.adults,
		)
		return {"hotel_results": [asdict(hotel) for hotel in hotels]}

	def _plan_itinerary(self, state: TravelWorkflowState) -> dict:
		preferences = state["preferences"]
		research_results = _planner_context(state)
		rules = schedule_rules(preferences)
		prompt = PLANNER_REQUEST.format(
			destination=preferences.destination,
			num_days=preferences.num_days,
			research_results=research_results,
			schedule_rules=rules,
		)
		response: RunOutput = _ensure_ok(self.planner.run(prompt, stream=False), "lập lịch")
		if not response.content:
			raise ValueError(
				"LLM không trả về nội dung. Model có thể bị rate-limit hoặc hết token; "
				"hãy đổi LLM_MODEL sang model cố định và thử lại."
			)
		itinerary = parse_itinerary_text(response.content)
		if not itinerary.days:
			raise ValueError(
				"LLM không trả về lịch trình hợp lệ. Hãy kiểm tra LLM_MODEL/API key "
				"hoặc thử lại với model khác."
			)
		day_numbers = {day.day_number for day in itinerary.days}
		expected_days = set(range(1, preferences.num_days + 1))
		if day_numbers != expected_days:
			missing_days = ", ".join(
				str(day_number) for day_number in sorted(expected_days - day_numbers)
			)
			repair_prompt = PLANNER_REPAIR_REQUEST.format(
				destination=preferences.destination,
				num_days=preferences.num_days,
				missing_days=missing_days or "Không có ngày liên tục hoặc có ngày thừa",
				research_results=research_results,
				schedule_rules=rules,
			)
			response = _ensure_ok(self.planner.run(repair_prompt, stream=False), "sửa lịch")
			if not response.content:
				raise ValueError("LLM trả về nội dung rỗng khi sửa lại lịch trình.")
			itinerary = parse_itinerary_text(response.content)
		if needs_itinerary_cleanup(itinerary.raw_text):
			cleanup_prompt = PLANNER_CLEANUP_REQUEST.format(
				itinerary=itinerary.raw_text[:12000],
				schedule_rules=rules,
			)
			response = self.planner.run(cleanup_prompt, stream=False)
			if response.content:
				cleaned_itinerary = parse_itinerary_text(response.content)
				if cleaned_itinerary.days:
					itinerary = cleaned_itinerary
		itinerary.start_date = preferences.start_date
		itinerary.flight_results = state.get("flight_results", [])
		itinerary.hotel_results = state.get("hotel_results", [])
		return {"itinerary": itinerary}

	def _optimize_routes(self, state: TravelWorkflowState) -> dict:
		itinerary = state.get("itinerary")
		if not itinerary or not self.config.ors_api_key:
			return {"itinerary": itinerary} if itinerary is not None else {}

		preferences = state["preferences"]
		routing = RoutingService(self.config.ors_api_key)
		for day in itinerary.days:
			try:
				self._optimize_day(day, preferences.destination, preferences.transport, routing)
			except Exception as exc:
				logger.warning(
					"optimize_routes failed for day %s: %s",
					day.day_number,
					type(exc).__name__,
				)
				continue
		return {"itinerary": itinerary}

	@staticmethod
	def _optimize_day(day, destination: str, transport, routing: RoutingService) -> None:
		for activity in day.activities:
			query = activity.location or activity.title
			coords = routing.geocode(query, destination)
			if coords is not None:
				activity.lat, activity.lon = coords

		valid_indices = [
			i
			for i, activity in enumerate(day.activities)
			if activity.lat is not None and activity.lon is not None
		]
		if len(valid_indices) < 2:
			return

		coords_list = [
			(day.activities[i].lat, day.activities[i].lon)
			for i in valid_indices
		]
		result = routing.matrix(coords_list, transport)
		if result is None:
			for activity in day.activities:
				activity.lat = None
				activity.lon = None
			return

		sub_durations, sub_distances = result
		n = len(day.activities)
		full_durations: list[list[float | None]] = [[None] * n for _ in range(n)]
		full_distances: list[list[float | None]] = [[None] * n for _ in range(n)]
		for r, src_idx in enumerate(valid_indices):
			for c, dst_idx in enumerate(valid_indices):
				full_durations[src_idx][dst_idx] = sub_durations[r][c]
				full_distances[src_idx][dst_idx] = sub_distances[r][c]

		day.duration_matrix = full_durations
		day.distance_matrix = full_distances
		day.legs = compute_legs(full_durations, full_distances)
		day.suggestion = suggest_order(day.activities, full_durations)

	@staticmethod
	def _route_flights(state: TravelWorkflowState) -> Literal["search_flights", "route_hotels"]:
		return "search_flights" if state["preferences"].include_flights else "route_hotels"

	@staticmethod
	def _route_hotels(state: TravelWorkflowState) -> Literal["search_hotels", "plan_itinerary"]:
		return "search_hotels" if state["preferences"].include_hotels else "plan_itinerary"


def _destination_airport(destination: str) -> str:
	"""Resolve common Vietnamese destinations to airport codes."""
	airport_codes = {
		"hanoi": "HAN",
		"ha noi": "HAN",
		"ho chi minh": "SGN",
		"ho chi minh city": "SGN",
		"saigon": "SGN",
		"da nang": "DAD",
		"danang": "DAD",
		"phu quoc": "PQC",
		"nha trang": "CXR",
	}
	return airport_codes.get(destination.lower().strip(), destination.upper()[:3])