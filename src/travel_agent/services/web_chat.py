"""The chat assistant on a trip page of the web app."""

from collections.abc import Callable, Collection, Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import time
import logging
import re

from travel_agent.models.chat_schemas import ChatIntent, PictureAdd, PictureComparison, PictureEditOp
from travel_agent.models.itinerary import Itinerary, ItineraryActivity
from travel_agent.models.place import Place, haversine_km, normalize_name
from travel_agent.models.travel_preferences import PACE_STOPS
from travel_agent.models.trip_request import TripRequest
from travel_agent.prompts.chat_prompts import PICTURE_COMPARE_INSTRUCTIONS, build_picture_compare_prompt
from travel_agent.services.chat_service import (
	ChatContext,
	ChatResult,
	ChatService,
	_bare_name,
	_format_rating,
	_planned_stop,
	_trip_center,
	_with_fallback_notice,
)
from travel_agent.services.itinerary_service import match_place
from travel_agent.services.maps_search_service import MapsSearchService, SearchesUsedUp
from travel_agent.services.open_places import find_open_place
from travel_agent.services.place_finder import shown_place
from travel_agent.services.place_search import load_catalog_places, stock_catalog
from travel_agent.services.plan_edit import free_for
from travel_agent.services.tour_import import guess_stop_category, read_tour
from travel_agent.services.trip_editor import _sort_activities_preserving_untimed, parse_hhmm
from travel_agent.services.trip_edits import EditOpError, day_to_dict, prepare_edit_preview, replan_single_day
from travel_agent.services.trip_order import TripArrangement

logger = logging.getLogger(__name__)

NEW_TRIP = "Mình chỉ giúp được với chuyến đang mở. Muốn lập chuyến mới, bạn về trang chủ và điền điểm đến nhé."
TOUR = (
	"Muốn tạo chuyến từ lịch tour, bạn về trang chủ, phần “Đã có lịch từ công ty tour?”, rồi gửi ảnh hoặc dán chữ nhé. "
	"Còn muốn đối chiếu ảnh lịch trình với chuyến này, bạn bấm nút gửi ảnh ngay cạnh ô nhập tin nhắn."
)
_NO_STOPS_REPLY = "Mình chưa đọc được lịch trình nào trong ảnh này. Bạn thử ảnh rõ hơn, hoặc cắt sát phần lịch nhé."
_APPLY_SUFFIX = "Bấm Áp dụng nếu bạn muốn đổi như dưới đây."
_MAX_PICTURE_STOPS = 60
_MAX_COMPARE_OPS = 6
_MAX_COMPARE_ADDS = 6
_MIN_GAP_MINUTES = 45
_COMPARE_OPS = frozenset({"move", "retime", "remove"})

# The AI sometimes says that a change is made, when it is only offered.
_CHANGE = r"(?:đổi|dời|chuyển|sắp|xếp|thêm|bỏ(?! qua)|xoá|xóa|cập nhật|điều chỉnh|chỉnh|sửa|thay|giữ|lùi|đẩy|đảo|hoán đổi|áp dụng|thực hiện)\b"
_MINE = re.compile(rf"\b(mình) (?:(?:đã|vừa|mới) )*(?={_CHANGE})", re.IGNORECASE)
_NOBODYS = re.compile(rf"(^|[.!?:\n]\s*)(?:đã|vừa) (?={_CHANGE})", re.IGNORECASE)
_JOINED = re.compile(rf"\b(và|nên|rồi|đồng thời) (?:đã|vừa) (?={_CHANGE})", re.IGNORECASE)
# "Đã được xếp vào ngày 2" may only tell what the trip has, so it stays.
_PASSIVE = re.compile(r"\b(?:đã|vừa) được (?=(?:đổi|dời|chuyển|cập nhật|điều chỉnh|sắp lại|sắp xếp lại)\b)", re.IGNORECASE)

# One day needs far fewer places to choose from than a whole trip.
ENOUGH_FOR_A_DAY = 5


@dataclass
class _PictureStop:
	day: int
	time: str
	name: str
	note: str
	category: str
	planned: ItineraryActivity | None = None
	place: Place | None = None
	nearest_label: str = ""
	nearest_day: int | None = None
	nearest_km: float | None = None


def _find_open(name: str, city: str, category: str, near: tuple[float, float] | None) -> Place | None:
	"""Fall back to any kind only for the default 'sight' guess so food/cafe names do not match sights."""
	found = find_open_place(name, city, category, near)
	if found is None and category == "sight":
		return find_open_place(name, city, "", near)
	return found


def _as_offer(reply: str) -> str:
	"""Nothing changes before the person agrees, so "mình đã đổi" becomes "mình đề xuất đổi"."""
	reply = _MINE.sub(r"\1 đề xuất ", reply)
	reply = _NOBODYS.sub(r"\1Mình đề xuất ", reply)
	reply = _JOINED.sub(r"\1 đề xuất ", reply)
	return _PASSIVE.sub("có thể ", reply)


def _nearest_stop(itinerary: Itinerary | None, place: Place | None) -> tuple[str, int | None, float | None]:
	if itinerary is None or place is None or place.lat is None or place.lon is None:
		return "", None, None
	best: tuple[float, str, int] | None = None
	for day in itinerary.days:
		for stop in day.activities:
			if stop.lat is None or stop.lon is None:
				continue
			km = haversine_km((place.lat, place.lon), (stop.lat, stop.lon))
			if best is None or km < best[0]:
				best = (km, (stop.location or stop.title or "").strip(), day.day_number)
	return (best[1], best[2], best[0]) if best is not None else ("", None, None)


def _format_picture_line(number: int, item: _PictureStop) -> str:
	head = f"{number}. Ngày {item.day}"
	if item.time:
		head += f" · {item.time}"
	head += f" · {item.name}"
	if item.note:
		head += f" ({item.note})"
	if item.planned is not None:
		status = f"đã có trong lịch ngày {item.planned.day_number}"
	elif item.place is not None and item.place.lat is not None and item.place.lon is not None:
		if item.nearest_day is not None and item.nearest_km is not None:
			status = f"đã biết vị trí, gần {item.nearest_label} (ngày {item.nearest_day}) nhất: {item.nearest_km:.1f} km"
		else:
			status = "đã biết vị trí"
		if rating := _format_rating(item.place):
			status = f"{status}, {rating}"
	else:
		status = "chưa rõ vị trí"
	return f"{head} — {status}"


def _preview_local(itinerary: Itinerary, request: TripRequest, ops: Sequence[dict]) -> tuple[dict | None, str | None]:
	return prepare_edit_preview(
		itinerary, request, ops, catalog=(), maps=None, places_store=None, llm=None, config=None, search_fn=None
	)


def _minutes(clock: time) -> int:
	return clock.hour * 60 + clock.minute


def _apply_sim(itinerary: Itinerary, resolved_ops: Sequence[dict]) -> tuple[Itinerary, dict[int, ItineraryActivity]]:
	sim = deepcopy(itinerary)
	orig = {(day.day_number, idx): act for day in sim.days for idx, act in enumerate(day.activities)}
	by_day = {day.day_number: day for day in sim.days}
	targets: dict[int, ItineraryActivity] = {}
	for i, rop in enumerate(resolved_ops):
		act = orig[(rop["day"], rop["index"])]
		kind = rop["op"]
		if kind == "remove":
			by_day[act.day_number].activities.remove(act)
		elif kind == "retime":
			act.start_time = parse_hhmm(rop["time"])
			targets[i] = act
		elif kind == "move":
			by_day[act.day_number].activities.remove(act)
			act.day_number = rop["to_day"]
			if rop.get("time"):
				act.start_time = parse_hhmm(rop["time"])
			by_day[act.day_number].activities.append(act)
			targets[i] = act
	for day in sim.days:
		day.activities = _sort_activities_preserving_untimed(day.activities)
	return sim, targets


def _colliding_op(sim: Itinerary, targets: dict[int, ItineraryActivity]) -> int | None:
	by_day = {day.day_number: day.activities for day in sim.days}
	for i in sorted(targets, reverse=True):
		act = targets[i]
		stops = by_day.get(act.day_number, ())
		if act not in stops or act.start_time is None:
			continue
		start = _minutes(act.start_time)
		if any(other is not act and other.start_time is not None and abs(start - _minutes(other.start_time)) < _MIN_GAP_MINUTES for other in stops):
			return i
	return None


def _draining_move(itinerary: Itinerary, sim: Itinerary, resolved_ops: Sequence[dict]) -> int | None:
	orig_counts = {day.day_number: len(day.activities) for day in itinerary.days}
	sim_counts = {day.day_number: len(day.activities) for day in sim.days}
	for i in range(len(resolved_ops) - 1, -1, -1):
		rop = resolved_ops[i]
		if rop["op"] == "move" and rop["to_day"] != rop["day"]:
			old_day = rop["day"]
			if orig_counts.get(old_day, 0) >= 2 and sim_counts.get(old_day, 0) < 2:
				return i
	return None


def _route_km(itinerary: Itinerary) -> float:
	total = 0.0
	for day in itinerary.days:
		ordered = _sort_activities_preserving_untimed(list(day.activities))
		pts = [(act.lat, act.lon) for act in ordered if act.lat is not None and act.lon is not None]
		for a, b in zip(pts, pts[1:]):
			total += haversine_km(a, b)
	return total


def _worsening_move(before_km: float, sim: Itinerary, resolved_ops: Sequence[dict]) -> int | None:
	if not any(rop["op"] == "move" for rop in resolved_ops):
		return None
	if _route_km(sim) <= before_km + 1e-9:
		return None
	return next(i for i in range(len(resolved_ops) - 1, -1, -1) if resolved_ops[i]["op"] == "move")


def _rebuild_preview(itinerary: Itinerary, request: TripRequest, ops: Sequence[dict]) -> tuple[list[dict], dict | None]:
	kept: list[dict] = []
	last: dict | None = None
	for op in ops:
		preview, error = _preview_local(itinerary, request, [*kept, op])
		if not error and preview is not None:
			kept.append(op)
			last = preview
	return kept, last


def _prune_day_problems(
	itinerary: Itinerary, request: TripRequest, kept_raw: list[dict], preview: dict
) -> dict | None:
	"""Drop ops that collide in time (<45m), leave an old day with <2 stops, or make moves longer."""
	before_km = _route_km(itinerary)
	ops, current = list(kept_raw), preview
	while ops and current is not None:
		sim, targets = _apply_sim(itinerary, current["ops"])
		bad = _colliding_op(sim, targets)
		if bad is None:
			bad = _draining_move(itinerary, sim, current["ops"])
		if bad is None:
			bad = _worsening_move(before_km, sim, current["ops"])
		if bad is None:
			return current
		ops.pop(bad)
		ops, current = _rebuild_preview(itinerary, request, ops)
	return current


def _filter_ops(
	itinerary: Itinerary,
	request: TripRequest,
	raw_ops: Sequence[PictureEditOp],
	*,
	allow_remove: bool,
	fixed_ids: set[str],
) -> dict | None:
	"""Validate AI-proposed ops one by one so one bad op never drops the good ones."""
	valid_days = {day.day_number for day in itinerary.days}
	orig_stops = {
		(day.day_number, idx): stop
		for day in itinerary.days
		for idx, stop in enumerate(day.activities)
	}
	current_days = {id(stop): stop.day_number for stop in orig_stops.values()}
	current_times = {id(stop): stop.start_time for stop in orig_stops.values()}

	kept_raw: list[dict] = []
	last_preview: dict | None = None
	for op in raw_ops:
		if len(kept_raw) >= _MAX_COMPARE_OPS:
			break
		kind = (op.op or "").strip()
		if kind not in _COMPARE_OPS or (kind == "remove" and not allow_remove):
			continue
		if op.day not in valid_days or (kind == "move" and op.to_day not in valid_days):
			continue
		candidate = {
			"op": kind,
			"day": op.day,
			"index": op.index,
			"place_name": (op.place_name or "").strip(),
			"to_day": op.to_day,
			"time": (op.time or "").strip(),
		}
		preview, error = _preview_local(itinerary, request, [*kept_raw, candidate])
		if error or preview is None:
			continue
		resolved = preview["ops"][-1]
		# Prevent an untitled index from drifting to a neighbour after earlier ops shifted the day.
		if op.index is not None and not candidate["place_name"] and resolved.get("index") != op.index:
			continue
		orig = orig_stops.get((resolved["day"], resolved.get("index")))
		if orig is None or orig.title != resolved.get("expected_title"):
			continue
		if orig.locked or (orig.id and orig.id in fixed_ids):
			continue
		if kind == "retime" and resolved.get("old_time") == resolved.get("time"):
			continue
		if kind == "move":
			raw_time = candidate["time"]
			same_day = resolved["to_day"] == current_days[id(orig)]
			same_time = (not raw_time) or (parse_hhmm(raw_time) == current_times[id(orig)])
			if same_day and same_time:
				continue
		kept_raw.append(candidate)
		last_preview = preview
		if kind == "move":
			current_days[id(orig)] = resolved["to_day"]
			if resolved.get("time"):
				current_times[id(orig)] = parse_hhmm(resolved["time"])
		elif kind == "retime" and resolved.get("time"):
			current_times[id(orig)] = parse_hhmm(resolved["time"])
	return _prune_day_problems(itinerary, request, kept_raw, last_preview) if last_preview is not None else None


def _arrange_preview_stops(itinerary: Itinerary, arrangement: TripArrangement) -> list[str]:
	lines: list[str] = []
	for old_day, new_day in zip(itinerary.days, arrangement.itinerary.days):
		if [s.id for s in old_day.activities] == [s.id for s in new_day.activities]:
			continue
		for stop in new_day.activities:
			clock = f"{stop.start_time:%H:%M} " if stop.start_time else ""
			label = (stop.title or stop.location or "").strip()
			lines.append(f"Ngày {new_day.day_number}, {clock}{label}".strip())
	return lines


def _arrange_prompt_text(itinerary: Itinerary, arrangement: TripArrangement | None) -> str:
	if arrangement is None:
		return ""
	lines = _arrange_preview_stops(itinerary, arrangement)
	body = "\n".join(f"- {line}" for line in lines)
	return f"Thứ tự gọn hơn (bớt khoảng {arrangement.saved_minutes} phút đi đường):\n{body}"


def _arrange_proposal(itinerary: Itinerary, arrangement: TripArrangement) -> dict:
	return {
		"type": "edit_trip",
		"ops": [
			{
				"op": "arrange_trip",
				"days": arrangement.order,
				"preview_stops": _arrange_preview_stops(itinerary, arrangement),
			}
		],
		"labels": [f"Sắp lại cả chuyến, bớt khoảng {arrangement.saved_minutes} phút đi đường"],
	}


def _build_cards(items: Sequence[_PictureStop], adds: Sequence[PictureAdd], valid_days: set[int]) -> list[dict]:
	cards: list[dict] = []
	seen: set[int] = set()
	for add in adds:
		if len(cards) >= _MAX_COMPARE_ADDS:
			break
		if not (1 <= add.number <= len(items)) or add.number in seen:
			continue
		item = items[add.number - 1]
		if item.planned is not None:
			continue
		seen.add(add.number)
		if item.place is not None and item.place.lat is not None and item.place.lon is not None:
			card = shown_place(item.place)
		else:
			card = {"name": item.name, "category": item.category, "unsaved": True}
		day = add.day if add.day in valid_days else item.nearest_day
		if day is not None:
			card["day"] = day
		reason = " ".join((add.reason or "").split())[:240].strip()
		if reason:
			card["reason"] = reason
		cards.append(card)
	return cards


class WebChatService(ChatService):
	def answer(self, text: str, ctx: ChatContext) -> ChatResult:
		"""Raises when the AI cannot answer, so nothing is kept and the person can send it again."""
		self._search_in(ctx)
		result = self._handle_inner(text, None, ctx)
		return ChatResult(NEW_TRIP) if result.form_fill else result

	def _search_in(self, ctx: ChatContext) -> None:
		if self.maps is not None and ctx.request is not None:
			self.maps.country = ctx.request.country

	def _match_picture_stops(self, raw_stops, ctx: ChatContext) -> list[_PictureStop]:
		destination = ctx.request.destination.strip() if ctx.request else ""
		in_vietnam = (ctx.request.country if ctx.request else "VN").upper() == "VN"
		catalog = load_catalog_places(self.places_store, destination)
		near = _trip_center(ctx.itinerary)
		seen: set[tuple] = set()
		items: list[_PictureStop] = []
		for stop in raw_stops:
			name = " ".join(stop.name.split())[:100].strip()
			if not name:
				continue
			note = " ".join((stop.note or "").split())[:150].strip()
			clock = " ".join((stop.time or "").split())[:20].strip()
			category = guess_stop_category(name, note)
			planned = _planned_stop(ctx, name)
			place: Place | None = None
			if planned is None:
				saved = match_place(name, catalog, destination=destination)
				if saved is not None:
					planned = _planned_stop(ctx, saved.name, saved)
					if planned is None:
						place = saved
				elif in_vietnam:
					opened = _find_open(name, destination, category, near)
					if opened is not None:
						planned = _planned_stop(ctx, opened.name, opened)
						if planned is None:
							place = opened
			if planned is not None:
				key: tuple = ("stop", planned.id or id(planned))
			elif place is not None and place.place_id:
				key = ("place", place.place_id)
			elif place is not None:
				key = ("open", normalize_name(place.name))
			else:
				key = ("name", _bare_name(name, destination) or frozenset({name.lower()}))
			if key in seen:
				continue
			seen.add(key)
			nearest_label, nearest_day, nearest_km = _nearest_stop(ctx.itinerary, place)
			items.append(
				_PictureStop(
					day=max(1, stop.day),
					time=clock,
					name=name,
					note=note,
					category=place.category if place is not None else category,
					planned=planned,
					place=place,
					nearest_label=nearest_label,
					nearest_day=nearest_day,
					nearest_km=nearest_km,
				)
			)
		return items

	def compare_picture(
		self,
		image: tuple[bytes, str],
		text: str,
		ctx: ChatContext,
		booked: Collection[str] = (),
		arrange: Callable[[], TripArrangement | None] | None = None,
	) -> ChatResult:
		"""Read a schedule picture and compare it against the open trip without paid/network lookups."""
		schedule = read_tour(self.llm, "", image, deadline=self.config.llm_plan_timeout)
		raw_stops = [stop for stop in schedule.stops if (stop.name or "").strip()][:_MAX_PICTURE_STOPS]
		if not raw_stops:
			return ChatResult(_with_fallback_notice(_NO_STOPS_REPLY, self.llm))

		items = self._match_picture_stops(raw_stops, ctx)
		if not items:
			return ChatResult(_with_fallback_notice(_NO_STOPS_REPLY, self.llm))

		destination = ctx.request.destination.strip() if ctx.request else ""
		read_city = " ".join((schedule.city or "").split())[:100].strip()
		rc, dn = normalize_name(read_city), normalize_name(destination)
		matched_any = any(item.planned is not None or item.place is not None for item in items)
		if rc and dn and rc not in dn and dn not in rc and not matched_any:
			reply = f"Ảnh này là lịch trình cho {read_city}, còn chuyến đang mở ở {destination} nên chưa đối chiếu được nhé."
			return ChatResult(_with_fallback_notice(reply, self.llm))

		arrangement = None
		if arrange is not None:
			try:
				arrangement = arrange()
			except Exception as error:
				logger.warning("chat picture arrange_trip failed: %s", type(error).__name__)

		question = text.strip()
		picture_lines = [_format_picture_line(n, item) for n, item in enumerate(items, 1)]
		prompt = build_picture_compare_prompt(
			question,
			ctx.request,
			ctx.itinerary,
			booked,
			picture_lines,
			read_city,
			_arrange_prompt_text(ctx.itinerary, arrangement),
		)
		comparison = self.llm.run(
			prompt,
			PictureComparison,
			step="đối chiếu ảnh",
			deadline=self.config.llm_plan_timeout,
			instructions=PICTURE_COMPARE_INSTRUCTIONS,
		)

		if arrangement is not None and not comparison.keep_order:
			proposal = _arrange_proposal(ctx.itinerary, arrangement)
		else:
			fixed_ids = {
				stop.id for day in ctx.itinerary.days for stop in day.activities if stop.locked and stop.id
			} | set(booked)
			proposal = _filter_ops(
				ctx.itinerary,
				ctx.request,
				comparison.ops,
				allow_remove=bool(question),
				fixed_ids=fixed_ids,
			)
		valid_days = {day.day_number for day in ctx.itinerary.days}
		cards = _build_cards(items, comparison.adds, valid_days)

		in_trip = sum(1 for item in items if item.planned is not None)
		parts = [f"Ảnh có {len(items)} điểm, {in_trip} điểm bạn đã có trong lịch."]
		if body := _as_offer((comparison.reply or "").strip()):
			parts.append(body)
		if proposal is not None:
			parts.append(_APPLY_SUFFIX)
		reply = _with_fallback_notice(" ".join(parts), self.llm)

		payload: dict | None
		if proposal is not None and cards:
			payload = {**proposal, "places": cards}
		elif proposal is not None:
			payload = proposal
		elif cards:
			payload = {"type": "places", "places": cards}
		else:
			payload = None
		return ChatResult(reply, payload)

	def find_card_place(self, name: str, category: str, ctx: ChatContext) -> Place | None:
		"""Look up one chosen place card: saved -> open data -> Tavily -> Google Maps."""
		self._search_in(ctx)
		destination = ctx.request.destination.strip() if ctx.request else ""
		country_code = (ctx.request.country if ctx.request else "VN").upper()
		near = _trip_center(ctx.itinerary)
		cat = category or guess_stop_category(name)

		saved = match_place(name, load_catalog_places(self.places_store, destination), destination=destination)
		if saved is not None:
			return saved
		if country_code == "VN":
			opened = _find_open(name, destination, cat, near)
			if opened is not None:
				return opened
		from_web = self._web_lookup(name, destination, cat, near, ctx)
		if from_web is not None:
			self._safe_save_places([from_web], source="chat")
			return from_web
		if not self._maps_ready():
			return None
		try:
			if isinstance(self.maps, MapsSearchService):
				found = self.maps.lookup_place(name, destination, cat, near=near, google_only=True, raise_on_error=True)
			else:
				found = self.maps.lookup_place(name, destination, cat, near=near)
		except SearchesUsedUp:
			return None
		if found is not None:
			self._safe_save_places([found], source="chat")
		return found

	def suggest_day(self, number: int, ctx: ChatContext) -> ChatResult:
		"""Propose stops for what is still free of one day. Raises when the AI cannot answer."""
		self._search_in(ctx)
		maps = self.maps if self._maps_ready() else None
		day = next(day for day in ctx.itinerary.days if day.day_number == number)
		own = [
			f"{stop.start_time:%H:%M} {stop.location or stop.title}" if stop.start_time else stop.location or stop.title
			for stop in day.activities
		]
		try:
			planned = replan_single_day(
				number,
				"gợi ý lịch cho ngày này",
				ctx.request,
				ctx.itinerary,
				llm=self.llm,
				places_store=self.places_store,
				maps=maps,
				config=self.config,
				catalog=stock_catalog(self.places_store, maps, ctx.request.destination, ENOUGH_FOR_A_DAY),
				keep=own,
			)
		except EditOpError:
			return ChatResult(f"Mình chưa xếp được ngày {number}, bạn bấm gợi ý lại nhé.")
		# A meal without a place says nothing new.
		stops = free_for(ctx.itinerary, number, [stop for stop in planned.activities if stop.location])
		room = PACE_STOPS.get(ctx.request.pace, PACE_STOPS["balanced"])[1] - sum(not stop.is_meal for stop in day.activities)
		visits = [stop for stop in stops if not stop.is_meal][: max(0, room)]
		planned.activities = [stop for stop in stops if stop.is_meal or stop in visits]
		if not planned.activities:
			return ChatResult(f"Mình chưa tìm được gì hợp để thêm vào ngày {number}.")
		op = {
			"op": "fill_day",
			"day": number,
			"planned_day": day_to_dict(planned),
			"preview_stops": [f"{stop.start_time:%H:%M} {stop.location}" for stop in planned.activities],
		}
		kept = ", giữ nguyên các điểm bạn đã có" if own else ""
		return ChatResult(
			f"Mình gợi ý cho ngày {number} như sau{kept}. Bấm Áp dụng để đưa vào lịch:",
			{"type": "edit_trip", "ops": [op], "labels": [f"Thêm vào ngày {number}"]},
		)

	def _handle_tour_schedule(self, intent: ChatIntent, ctx: ChatContext) -> ChatResult:
		return ChatResult(TOUR)
