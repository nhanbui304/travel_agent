from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
import logging
import re
from typing import Literal

from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from langgraph.graph import END, START, StateGraph

from travel_agent.agents.planner import create_planner
from travel_agent.agents.researcher import create_researcher
from travel_agent.config.settings import Settings, settings
from travel_agent.models.itinerary import Itinerary
from travel_agent.models.place import Place, normalize_name
from travel_agent.models.workflow_state import TravelWorkflowState
from travel_agent.prompts.planner_prompts import (
	PLANNER_CLEANUP_REQUEST,
	build_planner_prompt,
	build_repair_prompt,
	schedule_rules,
)
from travel_agent.prompts.researcher_prompts import RESEARCH_REQUEST
from travel_agent.services.itinerary_service import (
	match_itinerary_places,
	needs_itinerary_cleanup,
	parse_itinerary_text,
)
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.places_store import InMemoryPlacesStore, PlacesStore
from travel_agent.services.route_optimizer import compute_legs, suggest_order
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.travel_search_service import TravelSearchService
from travel_agent.services.web_content_service import fetch_source_pages

logger = logging.getLogger(__name__)

_CAFE_WORDS = ("ca phe", "cafe", "coffee", "tra sua", "tea")


def _guess_category(activity) -> str:
	if activity.is_meal:
		return "food"
	text = normalize_name(f"{activity.location} {activity.title}")
	return "cafe" if any(word in text for word in _CAFE_WORDS) else "sight"


_CATEGORY_QUERIES: tuple[tuple[str, str], ...] = (
	("sight", "điểm tham quan nổi tiếng {city}"),
	("food", "quán ăn ngon nổi tiếng {city}"),
	("cafe", "quán cà phê đẹp {city}"),
)
_MIN_FRESH_PLACES = 15
_URL_PATTERN = re.compile(r"https?://[^\s)\]>\"']+")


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
	def __init__(self, config: Settings = settings, places_store: PlacesStore | None = None):
		self.config = config
		self.places_store: PlacesStore = (
			places_store if places_store is not None else InMemoryPlacesStore()
		)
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
		builder.add_node("collect_places", self._collect_places)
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
			{"search_hotels": "search_hotels", "collect_places": "collect_places"},
		)
		builder.add_conditional_edges(
			"route_hotels",
			self._route_hotels,
			{"search_hotels": "search_hotels", "collect_places": "collect_places"},
		)
		builder.add_edge("search_hotels", "collect_places")
		builder.add_edge("collect_places", "plan_itinerary")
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

	@staticmethod
	def _safe_store_call(category: str, step: str, call):
		try:
			return call()
		except Exception as exc:
			logger.warning("collect_places %s %s failed: %s", step, category, type(exc).__name__)
			return None

	def _save_fetched(self, fetched, query: str, city: str, category: str):
		self.places_store.upsert(fetched)
		self.places_store.add_mentions(
			[place.place_id for place in fetched], "google_maps", source_url=query
		)
		return self.places_store.fresh_places(city, category)

	def _collect_places(self, state: TravelWorkflowState) -> dict:
		if not self.config.serpapi_api_key:
			return {"candidate_places": []}

		city = state["preferences"].destination
		maps_service = MapsSearchService(self.config.serpapi_api_key)
		candidates_by_id: dict[str, Place] = {}

		for category, query_template in _CATEGORY_QUERIES:
			# The catalog is a cache: if Supabase fails, still use what SerpAPI returned.
			fresh = self._safe_store_call(category, "fresh", lambda: self.places_store.fresh_places(city, category)) or []
			if len(fresh) >= _MIN_FRESH_PLACES:
				category_places = fresh
			else:
				query = query_template.format(city=city)
				try:
					fetched = maps_service.search_places(query, city, category)
				except Exception as exc:
					logger.warning("collect_places search %s failed: %s", category, type(exc).__name__)
					fetched = []
				category_places = fetched or fresh
				if fetched:
					stored = self._safe_store_call(category, "save", lambda: self._save_fetched(fetched, query, city, category))
					if stored:
						category_places = stored

			for place in category_places:
				candidates_by_id.setdefault(place.place_id, place)

		candidates = list(candidates_by_id.values())
		try:
			self._record_web_mentions(candidates, str(state.get("research_results") or ""))
		except Exception as exc:
			logger.warning("collect_places web mentions failed: %s", type(exc).__name__)
		return {"candidate_places": candidates}

	def _record_web_mentions(self, candidates: list[Place], research_text: str) -> None:
		if not candidates or not research_text:
			return
		normalized_lines = [
			(f" {normalize_name(line)} ", _first_url(line))
			for line in research_text.splitlines()
			if line.strip()
		]
		if not normalized_lines:
			return

		mentions_by_url: dict[str | None, list[str]] = defaultdict(list)
		matched_places: list[Place] = []
		for place in candidates:
			name_norm = normalize_name(place.name)
			if len(name_norm) < 6 or len(name_norm.split()) < 2:
				continue
			padded_name = f" {name_norm} "
			for padded_line, line_url in normalized_lines:
				if padded_name in padded_line:
					mentions_by_url[line_url].append(place.place_id)
					matched_places.append(place)
					break

		if not matched_places:
			return

		for source_url, place_ids in mentions_by_url.items():
			try:
				self.places_store.add_mentions(place_ids, "web", source_url=source_url)
			except Exception as exc:
				logger.warning("collect_places web mention write failed: %s", type(exc).__name__)
				return

		for place in matched_places:
			place.mentions += 1

	def _resolve_unmatched_places(self, itinerary: Itinerary, city: str, candidates: list[Place]) -> None:
		"""Look up places the planner picked outside the candidate list on Google Maps.

		ORS/OSM geocoding often lands famous local eateries in the wrong district, so a
		direct Google Maps lookup is preferred; found places also grow the catalog.
		"""
		if not self.config.serpapi_api_key:
			return
		pending = [
			activity
			for day in itinerary.days
			for activity in day.activities
			if activity.lat is None and activity.location
			and normalize_name(activity.location) != normalize_name(city)
		]
		if not pending:
			return
		near = None
		if candidates:
			lats = sorted(place.lat for place in candidates)
			lons = sorted(place.lon for place in candidates)
			near = (lats[len(lats) // 2], lons[len(lons) // 2])
		maps_service = MapsSearchService(self.config.serpapi_api_key)
		by_location = {activity.location: _guess_category(activity) for activity in pending}

		def lookup(item):
			location, category = item
			try:
				return location, maps_service.lookup_place(location, city, category, near=near)
			except Exception as exc:
				logger.warning("lookup_place failed: %s", type(exc).__name__)
				return location, None

		with ThreadPoolExecutor(max_workers=5) as pool:
			found = {loc: place for loc, place in pool.map(lookup, by_location.items()) if place}
		for activity in pending:
			place = found.get(activity.location)
			if place is None:
				continue
			activity.lat, activity.lon = place.lat, place.lon
			activity.place_id = place.place_id
			activity.rating = place.rating
			activity.reviews = place.reviews
		if found:
			places = list(found.values())
			self._safe_store_call("planned", "save", lambda: self.places_store.upsert(places))
			self._safe_store_call(
				"planned",
				"mentions",
				lambda: self.places_store.add_mentions(
					[place.place_id for place in places], "web", source_url="planner"
				),
			)

	def _plan_itinerary(self, state: TravelWorkflowState) -> dict:
		preferences = state["preferences"]
		research_results = _planner_context(state)
		rules = schedule_rules(preferences)
		candidates = state.get("candidate_places") or []
		prompt = build_planner_prompt(
			destination=preferences.destination,
			num_days=preferences.num_days,
			research_results=research_results,
			schedule_rules_text=rules,
			candidates=candidates,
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
			repair_prompt = build_repair_prompt(
				destination=preferences.destination,
				num_days=preferences.num_days,
				missing_days=missing_days or "Không có ngày liên tục hoặc có ngày thừa",
				research_results=research_results,
				schedule_rules_text=rules,
				candidates=candidates,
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
		match_itinerary_places(itinerary, candidates, destination=preferences.destination)
		self._resolve_unmatched_places(itinerary, preferences.destination, candidates)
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
			if activity.lat is not None and activity.lon is not None:
				continue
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
	def _route_hotels(state: TravelWorkflowState) -> Literal["search_hotels", "collect_places"]:
		return "search_hotels" if state["preferences"].include_hotels else "collect_places"


def _first_url(line: str) -> str | None:
	match = _URL_PATTERN.search(line)
	return match.group(0).rstrip(".,;:") if match else None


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