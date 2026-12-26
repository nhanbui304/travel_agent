"""Orchestrates chat intent classification, Google Maps lookups, and trip suggestions."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import date, time
import logging
import re
from pathlib import Path
from statistics import median

from travel_agent.agents.llm import StructuredLLM, friendly_llm_error
from travel_agent.config.settings import Settings
from travel_agent.models.chat_schemas import ChatIntent, PlaceAdvice, PlaceAnswer, PlanFill
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, sanitize_price
from travel_agent.models.place import Place, merge_meals, normalize_name
from travel_agent.prompts.chat_prompts import (
	ADVICE_INSTRUCTIONS,
	INTENT_INSTRUCTIONS,
	PLANNED_INSTRUCTIONS,
	build_advice_prompt,
	build_intent_prompt,
	build_planned_prompt,
	trip_summary,
)
from travel_agent.services.countries import get_country
from travel_agent.services.maps_search_service import MapsSearchService, haversine_km
from travel_agent.services.itinerary_service import match_place
from travel_agent.services.place_finder import find_places, shown_place
from travel_agent.services.place_search import infer_search_category, load_catalog_places, search_destination_places
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.tour_import import resolve_stops, route_days, sniff_image_format
from travel_agent.services.trip_editor import build_itinerary_from_stops, parse_hhmm
from travel_agent.services.trip_edits import core_tokens, prepare_edit_preview
from travel_agent.services.web_places import WebPlaceSearch
from travel_agent.models.trip_request import TripRequest

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 5 * 1024 * 1024
_ALLOWED_IMAGE_FORMATS = {
	".png": "png",
	".jpg": "jpeg",
	".jpeg": "jpeg",
	".webp": "webp",
}
_INVALID_IMAGE_ERROR = "Chỉ nhận ảnh png, jpg, webp tối đa 5 MB."
OFF_TOPIC = "Mình chỉ giúp chuyện chuyến đi thôi: tìm quán, tìm chỗ chơi, sửa lịch, hỏi về nơi bạn sắp đến. Bạn cần gì cho chuyến này?"
_MAPS_UNAVAILABLE_REPLY = "Chưa tra được Google Maps lúc này."
_PLAN_REQUEST_REPLY = "Mình đã điền sẵn form bên phải, bạn kiểm tra rồi bấm Lập kế hoạch nhé."
_PLAN_REQUEST_TRIP_OPEN_REPLY = (
	"Mình đã điền sẵn form, bấm “Chuyến mới” để xem và lập lịch nhé."
)
_NO_TRIP_EDIT_REPLY = (
	"Chưa có lịch trình nào đang mở để chỉnh sửa. Bạn nói điểm đến và số ngày để mình lập lịch trước nhé."
)
_EDIT_PREVIEW_REPLY = "Mình đề xuất thay đổi sau, bấm Áp dụng để cập nhật lịch:"
_FALLBACK_NOTICE = "\n\nGemini Lite đã hết lượt, đang dùng Gemma (chậm hơn)"
_FIT_LABELS = {
	"good": "Hợp",
	"ok": "Tạm được",
	"poor": "Không hợp lắm",
}
# Map lists put these before the name of a sight, or leave them out.
_SITE_WORDS = re.compile(r"\b(khu du lich|kdl|khu tham quan|diem tham quan|danh thang|di tich)\b")
# Two entries of one place are this near each other. Farther away, the same name is another branch.
_SAME_PLACE_KM = 1.0


@dataclass
class ChatContext:
	request: TripRequest | None
	itinerary: Itinerary | None
	history: list[tuple[str, str]]


@dataclass
class ChatResult:
	reply: str
	payload: dict | None = None
	form_fill: PlanFill | None = None
	new_trip: tuple[TripRequest, Itinerary] | None = None


def validate_image(name: str, data: bytes) -> tuple[bytes, str] | str:
	ext = Path(name or "").suffix.lower()
	ext_fmt = _ALLOWED_IMAGE_FORMATS.get(ext)
	if ext_fmt is None or not data or len(data) > MAX_IMAGE_BYTES:
		return _INVALID_IMAGE_ERROR
	sniffed_fmt = sniff_image_format(data)
	if sniffed_fmt is None or sniffed_fmt != ext_fmt:
		return _INVALID_IMAGE_ERROR
	return data, sniffed_fmt


def _trip_center(itinerary: Itinerary | None) -> tuple[float, float] | None:
	if itinerary is None:
		return None
	coords = [
		(act.lat, act.lon)
		for day in itinerary.days
		for act in day.activities
		if act.lat is not None and act.lon is not None
	]
	if not coords:
		return None
	return (median(c[0] for c in coords), median(c[1] for c in coords))


def _same_city(city: str, ctx: "ChatContext") -> bool:
	return bool(ctx.request) and normalize_name(city) == normalize_name(ctx.request.destination)


def _search_anchor(city: str, ctx: "ChatContext") -> tuple[float, float] | None:
	"""Anchor Maps lookups on the open trip only when it is in the same city."""
	return _trip_center(ctx.itinerary) if _same_city(city, ctx) else None


def _fits(query: str, name: str) -> bool:
	"""Whether one has all the words of the other that say something: an article may shorten a name."""
	asked, named = normalize_name(query).split(), normalize_name(name).split()
	return set(core_tokens(query) or asked) <= set(named) or set(core_tokens(name) or named) <= set(asked)


def _bare_name(name: str, city: str) -> frozenset[str]:
	"""The words of a name without its city and what kind of site it is. All of them when nothing else is left."""
	full = normalize_name(name)
	bare = _SITE_WORDS.sub(" ", full)
	if city_name := normalize_name(city):
		bare = re.sub(rf"\b{re.escape(city_name)}\b", " ", bare)
	return frozenset(bare.split() or full.split())


def _planned_stop(ctx: "ChatContext", name: str, place: Place | None = None) -> ItineraryActivity | None:
	"""The stop of the open trip that is this place, which may be written a little differently there."""
	if ctx.itinerary is None or ctx.request is None:
		return None
	city = ctx.request.destination
	wanted = _bare_name(name, city)
	for day in ctx.itinerary.days:
		for stop in day.activities:
			if place is not None and place.place_id and stop.place_id == place.place_id:
				return stop
			if not wanted or wanted not in (_bare_name(stop.location or "", city), _bare_name(stop.title or "", city)):
				continue
			if place is None or None in (place.lat, place.lon, stop.lat, stop.lon):
				return stop
			if haversine_km((place.lat, place.lon), (stop.lat, stop.lon)) <= _SAME_PLACE_KM:
				return stop
	return None


def _format_rating(place: Place) -> str:
	if place.rating is None:
		return ""
	if place.reviews is not None:
		if place.reviews >= 1000:
			reviews_label = f"{place.reviews / 1000:.1f}".rstrip("0").rstrip(".") + "k"
		else:
			reviews_label = str(place.reviews)
		return f"★ {place.rating:.1f} ({reviews_label})"
	return f"★ {place.rating:.1f}"


def _with_fallback_notice(reply: str, llm: StructuredLLM) -> str:
	if getattr(llm, "used_fallback", False) and "đang dùng Gemma" not in reply:
		return reply + _FALLBACK_NOTICE
	return reply


class ChatService:
	def __init__(
		self,
		llm: StructuredLLM,
		maps: MapsSearchService | None,
		places_store: PlacesStore | None,
		routing_factory: Callable[[], RoutingService | None],
		config: Settings,
	) -> None:
		self.llm = llm
		self.maps = maps
		self.places_store = places_store
		self.routing_factory = routing_factory
		self.config = config
		self.web = WebPlaceSearch(config.tavily_api_key, llm) if config.tavily_api_key else None

	def handle(
		self,
		text: str,
		image: tuple[bytes, str] | None,
		ctx: ChatContext,
	) -> ChatResult:
		try:
			return self._handle_inner(text, image, ctx)
		except Exception as exc:
			logger.warning("chat handle failed: %s", type(exc).__name__)
			message = friendly_llm_error(str(exc)) or "Đã có lỗi khi xử lý tin nhắn."
			return ChatResult(reply=message)

	def _handle_inner(
		self,
		text: str,
		image: tuple[bytes, str] | None,
		ctx: ChatContext,
	) -> ChatResult:
		has_open_trip = (
			ctx.request is not None
			and ctx.itinerary is not None
			and bool(ctx.itinerary.days)
		)
		summary = trip_summary(ctx.request, ctx.itinerary)
		prompt = build_intent_prompt(
			message=text or "",
			trip_summary_text=summary,
			history=ctx.history,
			has_image=image is not None,
			has_open_trip=has_open_trip,
		)
		deadline = (
			self.config.llm_fallback_timeout
			if image is not None
			else self.config.llm_extract_timeout
		)
		images = [image] if image is not None else ()
		intent = self.llm.run(
			prompt,
			ChatIntent,
			step="chat",
			deadline=deadline,
			instructions=INTENT_INSTRUCTIONS,
			images=images,
		)

		if intent.kind == "plan_request":
			reply = (
				_PLAN_REQUEST_TRIP_OPEN_REPLY
				if ctx.itinerary is not None
				else _PLAN_REQUEST_REPLY
			)
			return ChatResult(
				reply=_with_fallback_notice(reply, self.llm),
				form_fill=intent.plan,
			)
		if intent.kind == "place_question":
			result = self._handle_place_question(intent, ctx, summary, text)
		elif intent.kind == "edit_trip":
			if not has_open_trip:
				result = ChatResult(reply=_NO_TRIP_EDIT_REPLY)
			else:
				result = self._handle_edit_trip(intent, ctx)
		elif intent.kind == "tour_schedule":
			result = self._handle_tour_schedule(intent, ctx)
		elif intent.kind == "find_places":
			result = self._handle_find_places(intent, ctx)
		elif intent.kind == "place_list":
			result = self._handle_place_list(intent, ctx)
		elif intent.kind == "off_topic":
			result = ChatResult(reply=OFF_TOPIC)
		else:
			reply = intent.reply.strip() or "Mình chưa hiểu rõ lắm, bạn nói cụ thể hơn giúp mình nhé."
			result = ChatResult(reply=reply)

		result.reply = _with_fallback_notice(result.reply, self.llm)
		return result

	def _maps_ready(self) -> bool:
		return bool(self.config.serpapi_api_key) and self.maps is not None

	def _safe_lookup(
		self,
		name: str,
		city: str,
		category: str,
		near: tuple[float, float] | None,
		**options,
	) -> Place | None:
		if self.maps is None:
			return None
		try:
			return self.maps.lookup_place(name, city, category, near=near, **options)
		except Exception as exc:
			logger.warning("chat lookup_place failed: %s", type(exc).__name__)
			return None

	def _search_for_edit(self, ctx: ChatContext) -> Callable | None:
		"""How a place that is not saved yet is found for a change to the plan. None: on Google Maps only."""
		if self.web is None:
			return None
		country, center = get_country(ctx.request.country), _trip_center(ctx.itinerary)

		def search(query: str, city: str, category: str | None, anchor: tuple[float, float] | None) -> list[Place]:
			read = self.web.search(query, city, category or infer_search_category(query), near=center or anchor, country=country)
			placed = [place for place in read if place.lat is not None]
			fitting = [place for place in read if _fits(query, place.name)]
			# One the map does not know can be in the plan as well, but only when it is what was asked for.
			found = [place for place in fitting if place in placed] or fitting or placed
			if found:
				return found
			maps = self.maps if self._maps_ready() else None
			return search_destination_places(query, city, maps, self.places_store, center=center).places

		return search

	def _web_lookup(self, name: str, city: str, category: str, near: tuple[float, float] | None, ctx: ChatContext) -> Place | None:
		if self.web is None:
			return None
		country = get_country(ctx.request.country if ctx.request else "VN")
		found = self.web.search(name, city, category, near=near, country=country, limit=3)
		return next((place for place in found if _fits(name, place.name)), None)

	def _safe_save_places(self, places: list[Place], source: str) -> None:
		# One found on the web has no id to keep it under.
		places = [place for place in places if place.place_id]
		if not places or self.places_store is None:
			return
		try:
			self.places_store.upsert(places)
			self.places_store.add_mentions(
				[place.place_id for place in places],
				source,
				source_url="",
			)
		except Exception as exc:
			logger.warning("chat places_store failed: %s", type(exc).__name__)

	def advise_on_place(self, place: Place, ctx: ChatContext) -> ChatResult:
		"""Run place_question advice directly for an already-resolved Place (no Maps lookup)."""
		try:
			summary = trip_summary(ctx.request, ctx.itinerary)
			result = self._advise_on_place(place, ctx, summary)
			result.reply = _with_fallback_notice(result.reply, self.llm)
			return result
		except Exception as exc:
			logger.warning("chat advise_on_place failed: %s", type(exc).__name__)
			message = friendly_llm_error(str(exc)) or "Đã có lỗi khi xử lý tin nhắn."
			return ChatResult(reply=message)

	def _handle_edit_trip(self, intent: ChatIntent, ctx: ChatContext) -> ChatResult:
		if not intent.ops:
			reply = (
				intent.reply.strip()
				or "Bạn muốn sửa điểm nào, ngày nào nhỉ? Nói rõ hơn giúp mình nhé."
			)
			return ChatResult(reply=reply)
		maps = self.maps if self._maps_ready() else None
		payload, error = prepare_edit_preview(
			ctx.itinerary,
			ctx.request,
			intent.ops,
			maps=maps,
			places_store=self.places_store,
			llm=self.llm,
			config=self.config,
			search_fn=self._search_for_edit(ctx),
		)
		if error or payload is None:
			return ChatResult(reply=error or "Chưa chuẩn bị được bản xem trước thay đổi.")
		# Always use fixed proposal wording because ops are not applied until the user clicks Áp dụng.
		return ChatResult(reply=_EDIT_PREVIEW_REPLY, payload=payload)

	def _handle_place_question(
		self,
		intent: ChatIntent,
		ctx: ChatContext,
		summary: str,
		question: str = "",
	) -> ChatResult:
		name = intent.place.name.strip()
		if not name:
			return ChatResult(reply="Bạn đang hỏi về địa điểm hoặc quán nào nhỉ?")
		city = (
			intent.place.city.strip()
			or intent.city.strip()
			or (ctx.request.destination.strip() if ctx.request else "")
		)
		if not city:
			return ChatResult(reply=f"Bạn muốn tìm “{name}” ở thành phố nào?")

		near = _search_anchor(city, ctx)
		# Saved places first, because each Google Maps lookup costs a credit.
		place = match_place(name, load_catalog_places(self.places_store, city), destination=city)
		planned = _planned_stop(ctx, name) if _same_city(city, ctx) else None
		if planned is not None:
			# A saved place may only have a like name, and its rating is then not that of the stop.
			known = place if place is not None and _planned_stop(ctx, place.name, place) is planned else None
			return self._answer_on_planned(planned, known, question, summary)
		place = (
			place
			or self._web_lookup(name, city, intent.place.category, near, ctx)
			or self._safe_lookup(name, city, intent.place.category, near)
		)
		if place is None:
			if not self._maps_ready() and self.web is None:
				return ChatResult(reply=_MAPS_UNAVAILABLE_REPLY)
			return ChatResult(reply=f"Mình không tìm thấy “{name}” ở {city}.")

		if _same_city(city, ctx) and (planned := _planned_stop(ctx, place.name, place)):
			return self._answer_on_planned(planned, place, question, summary)
		return self._advise_on_place(place, ctx, summary, city=city)

	def _answer_on_planned(
		self, stop: ItineraryActivity, place: Place | None, question: str, summary: str
	) -> ChatResult:
		"""Say where a place is in the plan and answer the question. There is nothing to add or replace."""
		name = stop.location or stop.title
		rating = _format_rating(place) if place is not None else ""
		at = f", lúc {stop.start_time:%H:%M}" if stop.start_time else ""
		reply = f"{f'{name} {rating}'.strip()} đã có trong lịch ngày {stop.day_number}{at}."
		if not question.strip():
			return ChatResult(reply)
		try:
			answer = self.llm.run(
				build_planned_prompt(question, " | ".join(filter(None, (name, rating))), summary),
				PlaceAnswer,
				step="tư vấn",
				deadline=self.config.llm_extract_timeout,
				instructions=PLANNED_INSTRUCTIONS,
			).answer.strip()
		except Exception as exc:
			# Where it is in the plan is still worth knowing.
			logger.warning("chat answer on a planned place failed: %s", type(exc).__name__)
			answer = ""
		return ChatResult(f"{reply} {answer}".strip())

	def _advise_on_place(
		self,
		place: Place,
		ctx: ChatContext,
		summary: str,
		*,
		city: str | None = None,
	) -> ChatResult:
		city_name = (
			(city or "").strip()
			or (place.city or "").strip()
			or (ctx.request.destination.strip() if ctx.request else "")
		)
		self._safe_save_places([place], source="chat")
		rating_part = _format_rating(place)
		head = f"{place.name} {rating_part}".strip()

		if ctx.itinerary is None or not ctx.itinerary.days or not _same_city(city_name, ctx):
			detail = place.address or city_name
			return ChatResult(reply=f"{head} · {detail}")

		distance_lines: list[str] = []
		nearest: tuple[float, str] | None = None
		if place.lat is not None and place.lon is not None:
			for day in ctx.itinerary.days:
				for idx, act in enumerate(day.activities):
					if act.lat is None or act.lon is None:
						continue
					km = haversine_km((place.lat, place.lon), (act.lat, act.lon))
					label = act.location or act.title
					start = act.start_time.strftime("%H:%M") if act.start_time else "--:--"
					distance_lines.append(f"Ngày {day.day_number} [{idx}] {start} {label}: {km:.1f} km")
					if nearest is None or km < nearest[0]:
						nearest = (km, label)

		place_line = f"{place.name} | {place.category}"
		if rating_part:
			place_line = f"{place_line} | {rating_part}"
		if place.address:
			place_line = f"{place_line} | {place.address}"

		try:
			advice = self.llm.run(
				build_advice_prompt(
					place_line, summary, distance_lines, get_country(ctx.request.country if ctx.request else "VN")
				),
				PlaceAdvice,
				step="tư vấn",
				deadline=self.config.llm_extract_timeout,
				instructions=ADVICE_INSTRUCTIONS,
			)
		except Exception as exc:
			return ChatResult(reply=friendly_llm_error(str(exc)))

		valid_days = [day.day_number for day in ctx.itinerary.days]
		day_num = advice.day if advice.day in valid_days else valid_days[0]
		target_day = next(day for day in ctx.itinerary.days if day.day_number == day_num)
		action = advice.action
		replace_index = advice.replace_index
		if action == "replace" and (
			replace_index is None or not (0 <= replace_index < len(target_day.activities))
		):
			action = "insert"
			replace_index = None
		parsed_time = parse_hhmm(advice.time) or time(12, 0)
		time_str = parsed_time.strftime("%H:%M")

		price_min, price_max = sanitize_price(advice.price_min, advice.price_max)
		fit_label = _FIT_LABELS.get(advice.fit, advice.fit)
		dist_part = f" · cách {nearest[1]} {nearest[0]:.1f} km" if nearest is not None else ""
		reply = f"{head}{dist_part}. {fit_label}: {advice.reason.strip()}"
		payload = {
			"type": "add_place",
			"place": asdict(place),
			"day": day_num,
			"action": action,
			"time": time_str,
			"replace_index": replace_index,
			# Lets a later click detect that the day changed since this advice.
			"replace_title": (
				target_day.activities[replace_index].title if replace_index is not None else None
			),
			"price_min": price_min,
			"price_max": price_max,
			"applied": False,
		}
		return ChatResult(reply=reply, payload=payload)

	def _handle_tour_schedule(self, intent: ChatIntent, ctx: ChatContext) -> ChatResult:
		if not self._maps_ready():
			return ChatResult(reply=_MAPS_UNAVAILABLE_REPLY)
		stops = [stop for stop in intent.stops if stop.name.strip()]
		if not stops:
			return ChatResult(reply="Không tìm thấy điểm dừng nào trong lịch tour.")
		city = intent.city.strip() or (ctx.request.destination.strip() if ctx.request else "")
		if not city:
			return ChatResult(reply="Lịch tour này ở thành phố nào?")
		near = _search_anchor(city, ctx)

		resolved = resolve_stops(stops, lambda name, category: self._safe_lookup(name, city, category, near))
		if resolved:
			self._safe_save_places(list(resolved.values()), source="tour_upload")

		itinerary = build_itinerary_from_stops(stops, resolved, date.today())
		has_routable_day = any(
			sum(1 for act in day.activities if act.lat is not None and act.lon is not None) >= 2
			for day in itinerary.days
		)
		if has_routable_day:
			try:
				routing = self.routing_factory()
			except Exception as exc:
				logger.warning("routing_factory failed: %s", type(exc).__name__)
				routing = None
			if routing is not None:
				route_days(itinerary, city, "motorbike", routing)

		num_days = len(itinerary.days)
		request = TripRequest(
			destination=city,
			num_days=num_days,
			start_date=date.today(),
		)
		missing = sum(1 for stop in stops if stop.name.strip() not in resolved)
		suffix = f" ({missing} điểm chưa tìm thấy trên Google Maps)" if missing > 0 else ""
		reply = f"Đã tạo trip từ lịch tour: {num_days} ngày, {len(stops)} điểm{suffix}."
		return ChatResult(reply=reply, new_trip=(request, itinerary))

	def _handle_find_places(self, intent: ChatIntent, ctx: ChatContext) -> ChatResult:
		query, area = intent.find.query.strip(), intent.find.city.strip()
		city = ctx.request.destination.strip() if ctx.request else area
		if not query or not city:
			return ChatResult(reply="Bạn muốn tìm món gì hoặc loại nơi nào, ở đâu?")
		if normalize_name(area) == normalize_name(city):
			area = ""
		places, problem = find_places(
			query,
			intent.find.category,
			city,
			ctx.itinerary,
			self.maps if self._maps_ready() else None,
			self.places_store,
			area,
			intent.find.anything,
			self.web,
			get_country(ctx.request.country if ctx.request else "VN"),
		)
		if not places:
			if area:
				return ChatResult(f"Mình chỉ tìm được quanh {city}, điểm đến của chuyến này. Ở {area} thì chưa thêm vào lịch này được.")
			return ChatResult(problem or f"Mình không tìm thấy chỗ nào mới cho “{query}” quanh {city}.")
		roughly = " Chỗ nào tìm từ bài viết trên web thì vị trí trên bản đồ chỉ gần đúng." if any(p.source_url for p in places) else ""
		return ChatResult(
			f"Mình tìm được {len(places)} chỗ cho “{query}” quanh {city}.{roughly}",
			{"type": "places", "places": [shown_place(place) for place in places]},
		)

	def _handle_place_list(self, intent: ChatIntent, ctx: ChatContext) -> ChatResult:
		items = [item for item in intent.places if item.name.strip()]
		if not items:
			return ChatResult(reply="Không tìm thấy địa điểm nào trong danh sách.")
		city = intent.city.strip() or (ctx.request.destination.strip() if ctx.request else "")
		if not city:
			return ChatResult(reply="Danh sách địa điểm này thuộc thành phố nào?")
		near = _search_anchor(city, ctx)

		catalog = load_catalog_places(self.places_store, city)

		def lookup_one(item):
			name = item.name.strip()
			# To be saved, it needs the id that Google gives it.
			place = match_place(name, catalog, destination=city) or self._safe_lookup(
				name, city, item.category, near, google_only=True
			)
			if place is None:
				return None
			meals = merge_meals(item.meals) if item.category in ("food", "cafe") else []
			return replace(place, meals=meals)

		with ThreadPoolExecutor(max_workers=5) as pool:
			found = [place for place in pool.map(lookup_one, items) if place is not None]

		if found:
			self._safe_save_places(found, source="chat")
		elif not self._maps_ready():
			return ChatResult(reply=_MAPS_UNAVAILABLE_REPLY)

		return ChatResult(reply=f"Đã lưu {len(found)}/{len(items)} địa điểm vào kho cho {city}.")
