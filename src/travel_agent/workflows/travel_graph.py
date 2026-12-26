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
from travel_agent.models.travel_preferences import PACE_STOPS, TravelPreferences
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
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.open_places import famous_places, find_open_place
from travel_agent.services.place_search import _MIN_FRESH_PLACES, fetch_category, median_coords, stock_catalog
from travel_agent.services.places_store import InMemoryPlacesStore, PlacesStore
from travel_agent.services.plan_builder import (
	Candidate,
	assign_zones,
	build_candidates,
	build_options,
	draft_problems,
	draft_to_itinerary,
	famous_far_sights,
	fix_draft,
	format_candidates,
	format_zones,
	refresh_texts,
	split_candidates_by_distance,
)
from travel_agent.services.plan_edit import EditContext
from travel_agent.services.research_service import extract_findings, search_sources
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.travel_search_service import TravelSearchService
from travel_agent.services.travel_times import TravelTimes
from travel_agent.services.trip_order import put_in_order

logger = logging.getLogger(__name__)

RESEARCH_SKIPPED_NOTICE = (
	"Không đọc được các bài viết du lịch lúc này, lịch được lập từ danh sách địa điểm Google Maps."
)

FALLBACK_NOTICE = "Gemini Lite đã hết lượt, đang dùng Gemma (chậm hơn)"
_CAFE_WORDS = ("ca phe", "cafe", "coffee", "tra sua", "tea")
_COLLECT_CATEGORIES = ("sight", "food", "cafe")
_MAX_VN_UNMATCHED_LOOKUPS = 3


def _merge_category_places(catalog: list[Place], fetched: list[Place], category: str) -> list[Place]:
	"""Put newly fetched Google places before unrated famous ones of the same kind, without duplicates."""
	other = [place for place in catalog if place.category != category]
	existing = [place for place in catalog if place.category == category]
	seen_keys = {place.key for place in other}
	seen_names: set[str] = set()
	merged: list[Place] = []
	for place in (*fetched, *existing):
		name = normalize_name(place.name)
		if place.key in seen_keys or (not place.place_id and name in seen_names):
			continue
		seen_keys.add(place.key)
		if name:
			seen_names.add(name)
		merged.append(place)
	return [*other, *merged]


def _guess_category(activity) -> str:
	if activity.is_meal:
		return "food"
	text = normalize_name(f"{activity.location} {activity.title}")
	return "cafe" if any(word in text for word in _CAFE_WORDS) else "sight"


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

	def _record_web_mentions(self, findings: ResearchFindings, resolved: dict[str, Place]) -> None:
		mentions_by_url: dict[str, list[Place]] = defaultdict(list)
		seen_pairs: set[tuple[str, str]] = set()
		for rp in findings.places:
			place = resolved.get(rp.name)
			url = rp.source_url.strip()
			if place is None or not url:
				continue
			pair = (place.key, url)
			if pair in seen_pairs:
				continue
			seen_pairs.add(pair)
			mentions_by_url[url].append(place)

		for source_url, named in mentions_by_url.items():
			place_ids = [place.place_id for place in named if place.place_id]
			ok = self._safe_store_call(
				"research",
				"mentions",
				lambda pids=place_ids, url=source_url: self.places_store.add_mentions(pids, "web", source_url=url) or True,
			)
			if ok:
				for place in named:
					place.mentions += 1

	def _collect_places(self, state: TravelWorkflowState) -> dict:
		findings = state.get("research") or ResearchFindings()
		city = state["preferences"].destination
		country = state["preferences"].country
		maps_service = MapsSearchService(self.config.serpapi_api_key, country)
		if country.upper() == "VN":
			return self._collect_places_vn(city, findings, maps_service)
		return self._collect_places_abroad(city, country, findings, maps_service)

	def _collect_places_vn(
		self, city: str, findings: ResearchFindings, maps_service: MapsSearchService
	) -> dict:
		# Free sources first: saved catalog, famous sights, and open data.
		catalog = stock_catalog(self.places_store, None, city, country="VN")
		resolved: dict[str, Place] = {}
		near = median_coords(catalog)
		for rp in findings.places:
			name = rp.name.strip()
			if not name:
				continue
			matched = match_place(name, catalog, destination=city)
			if matched is None:
				matched = find_open_place(name, city, rp.kind, near=near)
			if matched is not None:
				resolved[rp.name] = matched

		def positioned_count(category: str) -> int:
			keys = {
				place.key
				for place in catalog
				if place.category == category and place.lat is not None and place.lon is not None
			}
			for rp in findings.places:
				if rp.kind != category:
					continue
				place = resolved.get(rp.name)
				if place is not None and place.lat is not None and place.lon is not None:
					keys.add(place.key)
			return len(keys)

		fetched_any = False
		for category in _COLLECT_CATEGORIES:
			if positioned_count(category) >= _MIN_FRESH_PLACES:
				continue
			fetched = fetch_category(self.places_store, maps_service, city, category, catalog)
			if not fetched:
				continue
			fetched_any = True
			catalog = _merge_category_places(catalog, fetched, category)

		if fetched_any:
			for rp in findings.places:
				name = rp.name.strip()
				if not name:
					continue
				current = resolved.get(rp.name)
				if current is not None and current.place_id:
					continue
				matched = match_place(name, catalog, destination=city)
				if matched is not None and (current is None or matched.place_id):
					resolved[rp.name] = matched

		self._record_web_mentions(findings, resolved)
		counts = {category: positioned_count(category) for category in _COLLECT_CATEGORIES}
		kept_places = [
			rp
			for rp in findings.places
			if (
				(place := resolved.get(rp.name)) is not None
				and place.lat is not None
				and place.lon is not None
			)
			or counts.get(rp.kind, 0) < _MIN_FRESH_PLACES
		]
		return {"candidates": build_candidates(catalog, findings.model_copy(update={"places": kept_places}), resolved)}

	def _collect_places_abroad(
		self, city: str, country: str, findings: ResearchFindings, maps_service: MapsSearchService
	) -> dict:
		catalog = stock_catalog(self.places_store, maps_service, city, country=country)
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
			near = median_coords(catalog)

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
				found_places = list({place.key: place for place in found.values()}.values())
				self._safe_store_call("research", "save", lambda: self.places_store.upsert(found_places))

		self._record_web_mentions(findings, resolved)
		return {"candidates": build_candidates(catalog, findings, resolved)}

	def _resolve_unmatched_places(
		self, itinerary: Itinerary, city: str, candidates: list[Place], country: str = "VN"
	) -> None:
		"""Look up places the planner picked outside the candidate list in open data and on Google Maps.

		In Việt Nam open data is tried first, and Google Maps is asked for at most 3 remaining names.
		"""
		pending = [
			activity
			for day in itinerary.days
			for activity in day.activities
			if activity.lat is None and activity.location
			and normalize_name(activity.location) != normalize_name(city)
		]
		if not pending:
			return
		near = median_coords(candidates)
		by_location = {activity.location: _guess_category(activity) for activity in pending}
		found: dict[str, Place] = {}
		if country.upper() == "VN":
			remaining: list[tuple[str, str]] = []
			for location, category in by_location.items():
				known = find_open_place(location, city, category, near=near)
				if known is not None:
					found[location] = known
				else:
					remaining.append((location, category))
			to_lookup = remaining[:_MAX_VN_UNMATCHED_LOOKUPS]
		else:
			to_lookup = list(by_location.items())

		if to_lookup and self.config.serpapi_api_key:
			maps_service = MapsSearchService(self.config.serpapi_api_key, country)

			def lookup(item):
				location, category = item
				try:
					return location, maps_service.lookup_place(location, city, category, near=near)
				except Exception as exc:
					logger.warning("lookup_place failed: %s", type(exc).__name__)
					return location, None

			with ThreadPoolExecutor(max_workers=5) as pool:
				for loc, place in pool.map(lookup, to_lookup):
					if place is not None:
						found[loc] = place

		for activity in pending:
			place = found.get(activity.location)
			if place is None:
				continue
			activity.lat, activity.lon = place.lat, place.lon
			activity.place_id = place.place_id or None
			activity.rating = place.rating
			activity.reviews = place.reviews
			activity.thumbnail = place.thumbnail
			activity.category = place.category
		saved = [place for place in found.values() if place.place_id]
		if saved:
			self._safe_store_call("planned", "save", lambda: self.places_store.upsert(saved))
			self._safe_store_call(
				"planned",
				"mentions",
				lambda: self.places_store.add_mentions(
					[place.place_id for place in saved], "web", source_url="planner"
				),
			)

	def _plan_itinerary(self, state: TravelWorkflowState) -> dict:
		preferences = state["preferences"]
		findings = state.get("research") or ResearchFindings()
		candidates = state.get("candidates") or []
		zoned_all = assign_zones(candidates, preferences.num_days)
		schedulable_raw, far = split_candidates_by_distance(
			zoned_all,
			request_text=_request_text_from_state(state),
		)
		famous = famous_places(preferences.destination) if preferences.country.upper() == "VN" else []
		out_of_town = famous_far_sights(
			schedulable_raw,
			far,
			{normalize_name(place.name) for place in famous},
			enough=preferences.num_days * PACE_STOPS[preferences.pace][0],
		)
		schedulable = assign_zones(
			[*schedulable_raw, *out_of_town],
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
			spread_out=bool(out_of_town),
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
		itinerary.start_date = preferences.start_date
		itinerary = self._put_in_order(itinerary, schedulable, preferences)
		itinerary.options = build_options(itinerary, zoned_all)
		itinerary.flight_results = state.get("flight_results", [])
		itinerary.hotel_results = state.get("hotel_results", [])
		itinerary.notices.extend(state.get("notices") or [])
		if self.llm.used_fallback:
			itinerary.notices.append(FALLBACK_NOTICE)
		return {"itinerary": itinerary}

	def _put_in_order(
		self, itinerary: Itinerary, candidates: list[Candidate], preferences: TravelPreferences
	) -> Itinerary:
		routing = RoutingService(self.config.ors_api_key, preferences.country)
		context = EditContext(
			travel=TravelTimes(routing),
			transport=preferences.transport,
			meal_times=(preferences.breakfast_time, preferences.lunch_time, preferences.dinner_time),
			hours={cand.place.place_id: cand.place.hours for cand in candidates if cand.place and cand.place.hours},
		)
		try:
			itinerary = put_in_order(itinerary, candidates, context)
		except Exception as exc:
			# The plan is fine without it, only with more travel.
			logger.warning("putting the trip in order failed: %s", type(exc).__name__)
			return itinerary
		refresh_texts(itinerary)
		return itinerary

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
