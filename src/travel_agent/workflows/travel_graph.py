from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import logging
from typing import Literal

from langgraph.graph import END, START, StateGraph

from travel_agent.agents.llm import StructuredLLM
from travel_agent.config.settings import Settings, settings
from travel_agent.models.itinerary import Itinerary
from travel_agent.models.llm_schemas import PlanDraft, ResearchFindings
from travel_agent.models.place import Place, normalize_name
from travel_agent.models.workflow_state import TravelWorkflowState
from travel_agent.prompts.planner_prompts import (
	PLANNER_DESCRIPTION,
	PLANNER_INSTRUCTIONS,
	build_plan_prompt,
	schedule_rules,
)
from travel_agent.services.day_routing import refresh_day_routes
from travel_agent.services.countries import get_country
from travel_agent.services.itinerary_service import match_place
from travel_agent.services.maps_search_service import MapsSearchService, haversine_km
from travel_agent.services.places_store import InMemoryPlacesStore, PlacesStore
from travel_agent.services.plan_builder import (
	assign_zones,
	build_candidates,
	build_options,
	draft_problems,
	draft_to_itinerary,
	fix_draft,
	format_candidates,
	format_zones,
	split_candidates_by_distance,
)
from travel_agent.services.research_service import extract_findings, search_sources
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.travel_search_service import TravelSearchService

logger = logging.getLogger(__name__)

RESEARCH_SKIPPED_NOTICE = (
	"Không đọc được các bài viết du lịch lúc này, lịch được lập từ danh sách địa điểm Google Maps."
)

FALLBACK_NOTICE = "Gemini Lite đã hết lượt, đang dùng Gemma (chậm hơn)"
_CAFE_WORDS = ("ca phe", "cafe", "coffee", "tra sua", "tea")
_CATEGORY_QUERIES: tuple[tuple[str, str], ...] = (
	("sight", "điểm tham quan nổi tiếng {city}"),
	("food", "quán ăn ngon nổi tiếng {city}"),
	("cafe", "quán cà phê đẹp {city}"),
)
_MIN_FRESH_PLACES = 15
# Farther than this is another place with the city in its name, like "Cơm gà Singapore" in TP HCM.
_MAX_SAVE_KM = 200


def _guess_category(activity) -> str:
	if activity.is_meal:
		return "food"
	text = normalize_name(f"{activity.location} {activity.title}")
	return "cafe" if any(word in text for word in _CAFE_WORDS) else "sight"


def _median_coords(places: list[Place]) -> tuple[float, float] | None:
	if not places:
		return None
	lats = sorted(place.lat for place in places)
	lons = sorted(place.lon for place in places)
	return (lats[len(lats) // 2], lons[len(lons) // 2])


def _in_the_area(fetched: list[Place], known: list[Place]) -> list[Place]:
	"""Without the places far from those already known, or from most of the others when none are."""
	center = _median_coords(known or fetched)
	return [place for place in fetched if haversine_km(center, (place.lat, place.lon)) <= _MAX_SAVE_KM]


def _request_text_from_state(state: TravelWorkflowState) -> str:
	preferences = state["preferences"]
	parts = [
		preferences.destination,
		getattr(preferences, "notes", "") or "",
		state.get("notes") or "",
	]
	return "\n".join(str(part).strip() for part in parts if part and str(part).strip())


class TravelGraph:
	def __init__(self, config: Settings = settings, places_store: PlacesStore | None = None):
		self.config = config
		self.places_store: PlacesStore = (
			places_store if places_store is not None else InMemoryPlacesStore()
		)
		self.llm = StructuredLLM(config)
		self.graph = self._build_graph()

	def invoke(self, state: TravelWorkflowState, on_step=None) -> Itinerary:
		"""Run the graph; on_step(node_name) is called after each node finishes."""
		self.llm.reset()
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
		builder.add_node("search_flights", self._search_flights)
		builder.add_node("route_hotels", lambda _: {})
		builder.add_node("search_hotels", self._search_hotels)
		builder.add_node("collect_places", self._collect_places)
		builder.add_node("plan_itinerary", self._plan_itinerary)
		builder.add_node("optimize_routes", self._optimize_routes)
		builder.add_edge(START, "research")
		builder.add_conditional_edges(
			"research",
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
		snippets = search_sources(
			preferences.destination,
			preferences.num_days,
			self.config.tavily_api_key,
		)
		try:
			findings = extract_findings(
				self.llm,
				preferences.destination,
				preferences.num_days,
				snippets,
			)
		except RuntimeError as exc:
			# Research only enriches the plan: if the LLM is unavailable here, still try to
			# plan from the Google Maps catalog instead of failing the whole run.
			logger.warning("research extraction failed: %s", type(exc).__name__)
			return {"research": ResearchFindings(), "notices": [RESEARCH_SKIPPED_NOTICE]}
		return {"research": findings}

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
		findings = state.get("research") or ResearchFindings()
		if not self.config.serpapi_api_key:
			return {"candidates": build_candidates([], findings, {})}

		city = state["preferences"].destination
		maps_service = MapsSearchService(self.config.serpapi_api_key, state["preferences"].country)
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
					fetched = _in_the_area(fetched, list(candidates_by_id.values()))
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

		catalog = list(candidates_by_id.values())
		resolved: dict[str, Place] = {}
		unmatched: dict[str, str] = {}
		for rp in findings.places:
			name = rp.name.strip()
			if not name:
				continue
			matched = match_place(name, catalog, destination=city)
			if matched is not None:
				resolved[rp.name] = matched
			else:
				unmatched.setdefault(rp.name, rp.kind)

		if unmatched:
			near = _median_coords(catalog)

			def lookup(item):
				name, kind = item
				try:
					return name, maps_service.lookup_place(name, city, kind, near=near)
				except Exception as exc:
					logger.warning("collect_places lookup_place failed: %s", type(exc).__name__)
					return name, None

			with ThreadPoolExecutor(max_workers=5) as pool:
				found = {name: place for name, place in pool.map(lookup, unmatched.items()) if place is not None}
			if found:
				resolved.update(found)
				found_places = list({place.place_id: place for place in found.values()}.values())
				self._safe_store_call("research", "save", lambda: self.places_store.upsert(found_places))

		mentions_by_url: dict[str, list[str]] = defaultdict(list)
		seen_pairs: set[tuple[str, str]] = set()
		place_by_id: dict[str, Place] = {}
		for rp in findings.places:
			place = resolved.get(rp.name)
			url = rp.source_url.strip()
			if place is None or not url:
				continue
			pair = (place.place_id, url)
			if pair in seen_pairs:
				continue
			seen_pairs.add(pair)
			mentions_by_url[url].append(place.place_id)
			place_by_id[place.place_id] = place

		for source_url, place_ids in mentions_by_url.items():
			ok = self._safe_store_call(
				"research",
				"mentions",
				lambda pids=place_ids, url=source_url: self.places_store.add_mentions(pids, "web", source_url=url) or True,
			)
			if ok:
				for pid in place_ids:
					place_by_id[pid].mentions += 1

		return {"candidates": build_candidates(catalog, findings, resolved)}

	def _resolve_unmatched_places(
		self, itinerary: Itinerary, city: str, candidates: list[Place], country: str = "VN"
	) -> None:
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
		near = _median_coords(candidates)
		maps_service = MapsSearchService(self.config.serpapi_api_key, country)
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
			activity.thumbnail = place.thumbnail
			activity.category = place.category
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
		findings = state.get("research") or ResearchFindings()
		candidates = state.get("candidates") or []
		zoned_all = assign_zones(candidates, preferences.num_days)
		schedulable_raw, _ = split_candidates_by_distance(
			zoned_all,
			request_text=_request_text_from_state(state),
		)
		schedulable = assign_zones(
			schedulable_raw,
			preferences.num_days,
			keep_distance=True,
		)
		rules = schedule_rules(preferences)
		zones_text = format_zones(schedulable)
		candidates_text = format_candidates(schedulable)
		prompt = build_plan_prompt(
			destination=preferences.destination,
			num_days=preferences.num_days,
			schedule_rules_text=rules,
			candidates_text=candidates_text,
			tips=findings.tips,
			zones_text=zones_text,
			country=get_country(preferences.country),
		)
		draft = self.llm.run(
			prompt,
			PlanDraft,
			step="lập lịch",
			deadline=self.config.llm_plan_timeout,
			description=PLANNER_DESCRIPTION,
			instructions=PLANNER_INSTRUCTIONS,
		)
		problem = draft_problems(draft, preferences.num_days, preferences)
		if problem:
			retry_prompt = f"{prompt}\n\nLần trước bị lỗi: {problem}. Hãy sửa và trả lại toàn bộ lịch."
			draft = self.llm.run(
				retry_prompt,
				PlanDraft,
				step="lập lịch",
				deadline=self.config.llm_plan_timeout,
				description=PLANNER_DESCRIPTION,
				instructions=PLANNER_INSTRUCTIONS,
			)
			problem = draft_problems(draft, preferences.num_days, preferences)
			if problem:
				raise ValueError(f"LLM không trả về lịch trình hợp lệ: {problem}")

		fixed = fix_draft(draft, schedulable, preferences)
		itinerary = draft_to_itinerary(fixed, schedulable)
		self._resolve_unmatched_places(
			itinerary,
			preferences.destination,
			[cand.place for cand in zoned_all if cand.place is not None],
			preferences.country,
		)
		itinerary.options = build_options(itinerary, zoned_all)
		itinerary.start_date = preferences.start_date
		itinerary.flight_results = state.get("flight_results", [])
		itinerary.hotel_results = state.get("hotel_results", [])
		itinerary.notices.extend(state.get("notices") or [])
		if self.llm.used_fallback:
			itinerary.notices.append(FALLBACK_NOTICE)
		return {"itinerary": itinerary}

	def _optimize_routes(self, state: TravelWorkflowState) -> dict:
		itinerary = state.get("itinerary")
		if not itinerary:
			return {"itinerary": itinerary} if itinerary is not None else {}

		preferences = state["preferences"]
		if not self.config.ors_api_key and preferences.transport != "transit":
			return {"itinerary": itinerary}
		routing = RoutingService(self.config.ors_api_key, preferences.country)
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
		refresh_day_routes(day, destination, transport, routing, clear_coords_on_failure=True)

	@staticmethod
	def _route_flights(state: TravelWorkflowState) -> Literal["search_flights", "route_hotels"]:
		return "search_flights" if state["preferences"].include_flights else "route_hotels"

	@staticmethod
	def _route_hotels(state: TravelWorkflowState) -> Literal["search_hotels", "collect_places"]:
		return "search_hotels" if state["preferences"].include_hotels else "collect_places"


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
