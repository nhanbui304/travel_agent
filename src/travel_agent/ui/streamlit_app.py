from dataclasses import replace
from datetime import timedelta
import logging

import streamlit as st

from travel_agent.agents.llm import StructuredLLM, friendly_llm_error
from travel_agent.config.settings import Settings
from travel_agent.models.itinerary import Itinerary, ItineraryDay
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.calendar_service import generate_ics_content
from travel_agent.services.chat_service import ChatContext, ChatResult, ChatService, validate_image
from travel_agent.services.maps_links import day_directions_urls, place_url
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.places_store import (
	InMemoryPlacesStore,
	PlacesStore,
	SupabasePlacesStore,
)
from travel_agent.services.quota_service import (
	ConsumeResult,
	InMemoryQuotaStore,
	QuotaService,
	SupabaseQuotaStore,
)
from travel_agent.services.route_optimizer import apply_order
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.trip_store import (
	InMemoryTripStore,
	SupabaseTripStore,
	TripStore,
	is_valid_trip_id,
	maybe_purge,
)
from travel_agent.ui.chat_panel import render_chat
from travel_agent.ui.forms import prefill_form, render_trip_form
from travel_agent.ui.map_view import render_day_map
from travel_agent.ui.session_state import initialize_session_state
from travel_agent.workflows.travel_workflow import TravelWorkflow

logger = logging.getLogger(__name__)

STEP_LABELS = {
	"research": "🔎 Đã tìm hiểu điểm đến",
	"search_flights": "🛫 Đã tìm chuyến bay",
	"search_hotels": "🏨 Đã tìm khách sạn",
	"collect_places": "📍 Đã lấy danh sách địa điểm từ Google Maps",
	"plan_itinerary": "🗓️ Đã lên lịch trình",
	"optimize_routes": "🧭 Đã tính lộ trình di chuyển",
}

CSS = """
<style>
.block-container {max-width: 100%; padding: 1.25rem 1.5rem 5rem;}
.hero {margin-bottom: .75rem;}
.hero h1 {font-size: 1.65rem; font-weight: 700; margin: 0; color: #1f6f5c; letter-spacing: -.02em;}
.hero p {color: #5b6470; margin: .15rem 0 0; font-size: .92rem;}
.start-title {font-size: 1.55rem; font-weight: 700; margin: 0 0 .35rem; color: #1f2937;}
.start-sub {color: #5b6470; margin: 0 0 1rem; font-size: .95rem;}
.st-key-chat_box {background: #f7f5ef; border-color: rgba(31,111,92,.2); border-radius: 12px;}
.activity {display: flex; align-items: baseline; gap: .65rem; padding: .5rem 0; border-bottom: 1px dashed rgba(31,111,92,.18);}
.activity:last-child {border-bottom: none;}
.activity .idx {display: inline-flex; align-items: center; justify-content: center; min-width: 1.5rem; height: 1.5rem; border-radius: 999px; background: #1f6f5c; color: #fff; font-size: .78rem; font-weight: 700; flex-shrink: 0;}
.activity .time {font-variant-numeric: tabular-nums; font-weight: 600; min-width: 3.1rem; color: #1f6f5c;}
.activity a {color: inherit; text-decoration: none; font-weight: 500;}
.activity a:hover {text-decoration: underline; color: #1f6f5c;}
.activity .rating {color: #6b7280; font-size: .82rem; white-space: nowrap; margin-left: auto;}
.leg {padding: .15rem 0 .25rem 5.25rem; font-size: .8rem; color: #b4690e; font-weight: 500;}
.quota {display: inline-block; padding: .2rem .6rem; border-radius: 999px; background: rgba(31,111,92,.12); color: #1f6f5c; font-weight: 600; font-size: .85rem;}
</style>
"""


# ---------- Auth & quota ----------

def _auth_configured() -> bool:
	try:
		return bool(st.secrets["auth"]["google"]["client_id"])
	except Exception:
		return False


def _current_email() -> str | None:
	try:
		if st.user.is_logged_in:
			return st.user.email
	except Exception:
		pass
	return None


def _cfg() -> Settings:
	# Re-read every call so changes to Streamlit secrets apply without rebooting the app.
	return Settings.load()


def _quota_service() -> QuotaService:
	cfg = _cfg()
	return _build_quota_service(
		cfg.supabase_url, cfg.supabase_key, cfg.weekly_quota, cfg.daily_global_cap
	)


@st.cache_resource
def _build_quota_service(url: str, key: str, weekly: int, daily: int) -> QuotaService:
	store = SupabaseQuotaStore(url, key) if url and key else InMemoryQuotaStore()
	return QuotaService(store, weekly, daily)


def _places_store() -> PlacesStore:
	cfg = _cfg()
	return _build_places_store(cfg.supabase_url, cfg.supabase_key)


@st.cache_resource
def _build_places_store(url: str, key: str) -> PlacesStore:
	return SupabasePlacesStore(url, key) if url and key else InMemoryPlacesStore()


def _trip_store() -> TripStore:
	cfg = _cfg()
	return _build_trip_store(cfg.supabase_url, cfg.supabase_key)


@st.cache_resource
def _build_trip_store(url: str, key: str) -> TripStore:
	return SupabaseTripStore(url, key) if url and key else InMemoryTripStore()


def trip_link(base_url: str | None, trip_id: str) -> str:
	base = (base_url or "").split("#", 1)[0].split("?", 1)[0]
	return f"{base}?trip={trip_id}"


def _persist_message(trip_id: str | None, msg: dict) -> None:
	if not trip_id:
		return
	try:
		msg_id = _trip_store().add_message(
			trip_id,
			msg["role"],
			msg["content"],
			payload=msg.get("payload"),
		)
		msg["id"] = msg_id
	except Exception as exc:
		logger.warning("add_message failed: %s", type(exc).__name__)
		st.toast("Chưa lưu được tin nhắn.")


def _flush_pending_messages(trip_id: str) -> None:
	for msg in st.session_state.get("messages", []):
		if msg.get("id") is None:
			_persist_message(trip_id, msg)


def apply_pending_selected_day() -> None:
	pending = st.session_state.pop("pending_selected_day", None)
	if pending is not None:
		st.session_state.selected_day = pending


def reset_current_trip() -> None:
	st.session_state.itinerary = None
	st.session_state.trip = None
	st.session_state.trip_id = None
	st.session_state.loaded_trip_id = None
	st.session_state.messages = []
	st.session_state.generation_error = None
	st.session_state.trip_save_warning = False
	st.session_state.show_tour_hint = False
	st.session_state.pending_selected_day = 1
	if "trip" in st.query_params:
		del st.query_params["trip"]


def _render_sidebar() -> tuple[Settings | None, str | None, bool]:
	"""Return (settings to run with, trial email or None, global-only quota flag)."""
	cfg = _cfg()
	email = None
	if cfg.open_access:
		st.sidebar.info("Bản dev: dùng chung API của server")
		if not cfg.trial_available:
			st.sidebar.caption("Chưa cấu hình API key dùng chung trên máy chủ này.")
	else:
		email = _current_email()
		st.sidebar.markdown("### Tài khoản")
		if email:
			st.sidebar.write(email)
			if cfg.trial_available:
				try:
					remaining = _quota_service().remaining(email)
					st.sidebar.markdown(
						f"<span class='quota'>Còn {remaining}/{cfg.weekly_quota} lượt miễn phí tuần này</span>",
						unsafe_allow_html=True,
					)
				except Exception:
					st.sidebar.caption("Không đọc được số lượt còn lại, thử tải lại trang sau.")
			if st.sidebar.button("Đăng xuất"):
				st.logout()
		elif _auth_configured() and cfg.trial_available:
			st.sidebar.caption(
				f"Đăng nhập Google để dùng thử miễn phí {cfg.weekly_quota} lượt mỗi tuần."
			)
			if st.sidebar.button("Đăng nhập với Google", type="primary", use_container_width=True):
				st.login("google")
		else:
			st.sidebar.caption("Chế độ dùng thử chưa được bật trên máy chủ này.")

	with st.sidebar.expander("Dùng API key riêng", expanded=False):
		st.caption("Key chỉ dùng trong phiên hiện tại, không được lưu.")
		# Never prefill secret values: Streamlit sends widget values to the browser.
		own_tavily = st.text_input("Tavily key", type="password").strip()
		own_llm = st.text_input("LLM API key", type="password").strip()
		own_model = st.text_input("LLM model", value=cfg.llm_model).strip()
		own_base_url = st.text_input("LLM base URL", value=cfg.llm_base_url).strip()
		own_ors = st.text_input("OpenRouteService key (tuỳ chọn)", type="password").strip()

	if own_tavily and own_llm:
		return (
			replace(
				cfg,
				tavily_api_key=own_tavily,
				serpapi_api_key="",
				llm_api_key=own_llm,
				llm_model=own_model,
				llm_base_url=own_base_url,
				ors_api_key=own_ors,
			),
			None,
			False,
		)
	if cfg.open_access and cfg.trial_available:
		return (
			replace(
				cfg,
				tavily_api_key=cfg.trial_tavily_api_key,
				serpapi_api_key=cfg.trial_serpapi_api_key or cfg.serpapi_api_key,
				llm_api_key=cfg.trial_llm_api_key,
				llm_model=cfg.trial_llm_model,
				llm_base_url=cfg.trial_llm_base_url,
			),
			None,
			True,
		)
	if email and cfg.trial_available:
		return (
			replace(
				cfg,
				tavily_api_key=cfg.trial_tavily_api_key,
				serpapi_api_key=cfg.trial_serpapi_api_key or cfg.serpapi_api_key,
				llm_api_key=cfg.trial_llm_api_key,
				llm_model=cfg.trial_llm_model,
				llm_base_url=cfg.trial_llm_base_url,
			),
			email,
			False,
		)
	return None, None, False


# ---------- Running ----------

def _run(
	request: TripRequest,
	run_settings: Settings,
	trial_email: str | None,
	global_only: bool = False,
) -> None:
	quota = _quota_service()
	if trial_email or global_only:
		try:
			result = quota.consume_global() if global_only else quota.consume(trial_email)
		except Exception:
			st.error("Hệ thống đếm lượt dùng thử đang lỗi, vui lòng thử lại sau hoặc dùng API key riêng.")
			return
		if result is ConsumeResult.USER_LIMIT:
			st.warning(
				"Bạn đã dùng hết lượt miễn phí tuần này. Lượt mới có vào thứ Hai, "
				"hoặc nhập API key riêng ở thanh bên."
			)
			return
		if result is ConsumeResult.GLOBAL_LIMIT:
			st.warning(
				"Hôm nay app đã hết lượt miễn phí chung. Quay lại vào ngày mai "
				"hoặc nhập API key riêng ở thanh bên."
			)
			return

	include_flights = request.include_flights
	include_hotels = request.include_hotels
	if (include_flights or include_hotels) and not run_settings.serpapi_api_key:
		st.warning(
			"Chưa cấu hình SerpAPI key nên bỏ qua tìm chuyến bay/khách sạn; "
			"vẫn tiếp tục tạo lịch trình."
		)
		include_flights = False
		include_hotels = False

	st.session_state.itinerary = None
	st.session_state.generation_error = None
	st.session_state.trip_id = None
	st.session_state.trip_save_warning = False
	with st.status(f"Đang lập kế hoạch cho {request.destination}...", expanded=True) as status:
		try:
			itinerary = TravelWorkflow(run_settings, places_store=_places_store()).generate(
				request.destination,
				request.num_days,
				request.start_date,
				include_flights,
				include_hotels,
				request.departure_airport,
				request.adults,
				on_step=lambda node: STEP_LABELS.get(node) and st.write(STEP_LABELS[node]),
				pace=request.pace,
				meal_times=request.meal_times,
				transport=request.transport,
			)
		except Exception as error:
			if global_only:
				quota.refund_global()
			elif trial_email:
				quota.refund(trial_email)
			st.session_state.generation_error = friendly_llm_error(str(error))
			status.update(label="Không tạo được lịch trình", state="error")
			return
		status.update(label="Xong! Lịch trình đã sẵn sàng", state="complete", expanded=False)
	st.session_state.itinerary = itinerary
	st.session_state.trip = request
	st.session_state.pending_selected_day = itinerary.days[0].day_number if itinerary.days else 1
	cfg = _cfg()
	store = _trip_store()
	try:
		trip_id = store.create(request, itinerary, "generated", trial_email)
	except Exception:
		st.session_state.trip_id = None
		st.session_state.loaded_trip_id = None
		st.session_state.trip_save_warning = True
		if "trip" in st.query_params:
			del st.query_params["trip"]
	else:
		st.session_state.trip_id = trip_id
		st.session_state.loaded_trip_id = trip_id
		st.query_params["trip"] = trip_id
		_flush_pending_messages(trip_id)
		maybe_purge(store, cfg.trip_retention_days)
	st.rerun()


def _handle_chat_submission(
	text: str,
	uploaded_file,
	run_settings: Settings | None,
	trial_email: str | None,
) -> None:
	user_text = (text or "").strip()
	image_tuple: tuple[bytes, str] | None = None
	if uploaded_file is not None:
		validated = validate_image(uploaded_file.name, uploaded_file.getvalue())
		if isinstance(validated, str):
			warn_msg = {"id": None, "role": "assistant", "content": f"⚠️ {validated}", "payload": None}
			st.session_state.messages.append(warn_msg)
			_persist_message(st.session_state.trip_id, warn_msg)
			st.rerun()
			return
		image_tuple = validated

	if not user_text and image_tuple is None:
		return

	display_text = user_text or "📷 (đã gửi ảnh)"
	if user_text and image_tuple is not None:
		display_text = f"📷 {user_text}"
	user_msg = {"id": None, "role": "user", "content": display_text, "payload": None}

	if run_settings is None:
		st.session_state.messages.append(user_msg)
		_persist_message(st.session_state.trip_id, user_msg)
		hint = (
			"Máy chủ chưa cấu hình API key dùng chung. "
			"Hãy mở mục “Dùng API key riêng” ở thanh bên."
			if _cfg().open_access
			else "Đăng nhập Google ở thanh bên hoặc mở mục “Dùng API key riêng” để chat."
		)
		assistant_msg = {"id": None, "role": "assistant", "content": hint, "payload": None}
		st.session_state.messages.append(assistant_msg)
		_persist_message(st.session_state.trip_id, assistant_msg)
		st.rerun()
		return

	history = [
		(m["role"], m["content"])
		for m in st.session_state.messages[-6:]
	]
	ctx = ChatContext(
		request=st.session_state.get("trip"),
		itinerary=st.session_state.itinerary,
		history=history,
	)
	with st.spinner("Đang xử lý tin nhắn..."):
		try:
			maps = MapsSearchService(run_settings.serpapi_api_key) if run_settings.serpapi_api_key else None
			routing_factory = (
				(lambda: RoutingService(run_settings.ors_api_key))
				if run_settings.ors_api_key
				else (lambda: None)
			)
			chat_service = ChatService(
				llm=StructuredLLM(run_settings),
				maps=maps,
				places_store=_places_store(),
				routing_factory=routing_factory,
				config=run_settings,
			)
			result = chat_service.handle(user_text, image_tuple, ctx)
		except Exception as exc:
			logger.warning("chat submission failed: %s", type(exc).__name__)
			message = friendly_llm_error(str(exc)) or "Đã có lỗi khi xử lý tin nhắn."
			result = ChatResult(reply=f"⚠️ {message}")

	assistant_msg = {
		"id": None,
		"role": "assistant",
		"content": result.reply,
		"payload": result.payload,
	}

	if result.new_trip is not None:
		new_req, new_it = result.new_trip
		st.session_state.messages = [dict(user_msg, id=None), assistant_msg]
		st.session_state.trip = new_req
		st.session_state.itinerary = new_it
		st.session_state.pending_selected_day = new_it.days[0].day_number if new_it.days else 1
		st.session_state.generation_error = None
		st.session_state.trip_save_warning = False
		store = _trip_store()
		try:
			trip_id = store.create(new_req, new_it, "uploaded", trial_email)
		except Exception:
			st.session_state.trip_id = None
			st.session_state.loaded_trip_id = None
			st.session_state.trip_save_warning = True
		else:
			st.session_state.trip_id = trip_id
			st.session_state.loaded_trip_id = trip_id
			st.query_params["trip"] = trip_id
			_flush_pending_messages(trip_id)
			maybe_purge(store, _cfg().trip_retention_days)
		st.rerun()
		return

	st.session_state.messages.append(user_msg)
	_persist_message(st.session_state.trip_id, user_msg)
	st.session_state.messages.append(assistant_msg)
	_persist_message(st.session_state.trip_id, assistant_msg)
	if result.form_fill is not None:
		prefill_form(result.form_fill)
	st.rerun()


# ---------- Rendering ----------

def _render_day_card(itinerary: Itinerary, request: TripRequest, day: ItineraryDay) -> None:
	trip_id = st.session_state.trip_id
	day_date = request.start_date + timedelta(days=day.day_number - 1)
	known_legs = [leg for leg in day.legs if leg is not None]
	travel_suffix = (
		f" · ~{sum(leg.minutes for leg in known_legs)} phút di chuyển"
		if known_legs
		else ""
	)
	with st.container(border=True):
		st.markdown(
			f"**Ngày {day.day_number}** · {day_date:%d/%m} — {day.title}{travel_suffix}"
		)
		rows = []
		for idx, activity in enumerate(day.activities):
			time_label = activity.start_time.strftime("%H:%M") if activity.start_time else "—"
			url = place_url(activity.location or activity.title, request.destination)
			rating_badge = _format_rating(activity.rating, activity.reviews)
			rating_html = (
				f"<span class='rating'>{_escape(rating_badge)}</span>"
				if rating_badge
				else ""
			)
			rows.append(
				f"<div class='activity'><span class='idx'>{idx + 1}</span>"
				f"<span class='time'>{time_label}</span>"
				f"<a href='{_escape(url)}' target='_blank' rel='noopener noreferrer'>"
				f"{_escape(activity.title)}</a>{rating_html}</div>"
			)
			if idx < len(day.legs) and day.legs[idx] is not None:
				leg = day.legs[idx]
				km_label = f"{leg.km:.1f}".replace(".", ",")
				rows.append(f"<div class='leg'>↓ {leg.minutes} phút · {km_label} km</div>")
		st.markdown("".join(rows), unsafe_allow_html=True)

		day_locations = [a.location or a.title for a in day.activities]
		day_urls = day_directions_urls(day_locations, request.destination, request.transport)
		for part_idx, url in enumerate(day_urls, start=1):
			label = (
				f"🗺️ Mở lộ trình ngày {day.day_number} trên Google Maps"
				if len(day_urls) == 1
				else f"🗺️ Mở lộ trình ngày {day.day_number} trên Google Maps (chặng {part_idx}/{len(day_urls)})"
			)
			st.link_button(label, url)

		if day.suggestion:
			suggested_lines = []
			for new_pos, old_idx in enumerate(day.suggestion.order):
				slot_time = day.activities[new_pos].start_time
				time_str = slot_time.strftime("%H:%M") if slot_time else "—"
				suggested_lines.append(f"- **{time_str}** {day.activities[old_idx].title}")
			st.info(
				f"💡 Đổi thứ tự này tiết kiệm ~{day.suggestion.saved_minutes} phút\n\n"
				+ "\n".join(suggested_lines)
			)
			suggested_locations = [
				day.activities[old_idx].location or day.activities[old_idx].title
				for old_idx in day.suggestion.order
			]
			suggested_urls = day_directions_urls(
				suggested_locations, request.destination, request.transport
			)
			col_apply, col_map = st.columns([1, 2])
			with col_apply:
				if st.button("Áp dụng", key=f"apply_route_day_{day.day_number}", type="primary"):
					apply_order(day, day.suggestion.order)
					if trip_id:
						try:
							_trip_store().update_itinerary(trip_id, itinerary)
						except Exception:
							st.toast("Chưa lưu được thay đổi")
					st.rerun()
			with col_map:
				for part_idx, url in enumerate(suggested_urls, start=1):
					label = (
						"🗺️ Xem lộ trình đề xuất trên Google Maps"
						if len(suggested_urls) == 1
						else f"🗺️ Xem lộ trình đề xuất (chặng {part_idx}/{len(suggested_urls)})"
					)
					st.link_button(label, url)


def _render_itinerary_header(itinerary: Itinerary, request: TripRequest) -> None:
	head_col, btn_col = st.columns([3, 2])
	with head_col:
		st.markdown(f"#### 🧳 {request.destination} · {request.num_days} ngày")
	with btn_col:
		if st.button("🆕 Lập chuyến mới", key="new_trip_btn", use_container_width=True):
			reset_current_trip()
			st.rerun()
	trip_id = st.session_state.trip_id
	if trip_id:
		with st.expander("🔗 Link trip (bấm biểu tượng copy để sao chép)", expanded=False):
			st.code(trip_link(st.context.url, trip_id), language=None)
	elif st.session_state.get("trip_save_warning"):
		st.warning("Chưa lưu được trip, link chưa sẵn sàng")
	for notice in itinerary.notices:
		st.warning(notice)

	if itinerary.flight_results:
		with st.expander("Chuyến bay tham khảo (thử nghiệm)"):
			for f in itinerary.flight_results:
				st.write(
					f"{f['airline']} {f['flight_number']}: {f['departure_airport']} → "
					f"{f['arrival_airport']} ({f['departure_time']} – {f['arrival_time']}) · "
					f"{f['price'] or 'Chưa có giá'}"
				)
	if itinerary.hotel_results:
		with st.expander("Khách sạn tham khảo (thử nghiệm)"):
			for h in itinerary.hotel_results:
				parts = [h["name"]]
				if h.get("rating"):
					parts.append(f"⭐ {h['rating']}")
				if h.get("price_per_night"):
					parts.append(f"{h['price_per_night']}/đêm")
				st.write(" · ".join(parts))


def _render_itinerary_footer(itinerary: Itinerary, request: TripRequest) -> None:
	st.download_button(
		label="📅 Tải lịch trình (.ics) để thêm vào Google/Apple Calendar",
		data=generate_ics_content(itinerary),
		file_name="travel_itinerary.ics",
		mime="text/calendar",
		use_container_width=True,
	)

	if _cfg().enable_experimental:
		_render_google_calendar_button(itinerary, request)


def _render_google_calendar_button(itinerary: Itinerary, request: TripRequest) -> None:
	from travel_agent.services.google_calendar_service import create_google_calendar

	if st.button("Thêm vào Google Calendar (chỉ chạy local)"):
		try:
			with st.spinner("Đang tạo lịch riêng trên Google Calendar..."):
				_, calendar_url = create_google_calendar(
					itinerary,
					calendar_name=f"{request.destination} Trip - {request.start_date}",
					start_date=request.start_date,
					time_zone=_cfg().google_calendar_timezone,
				)
			st.success("Đã tạo Google Calendar riêng.")
			st.link_button("Mở Google Calendar", calendar_url)
		except Exception as error:
			st.error(f"Không thể tạo Google Calendar: {error}")


def _format_rating(rating: float | None, reviews: int | None) -> str:
	if rating is None:
		return ""
	if reviews is None:
		return f"⭐ {rating:.1f}"
	if reviews >= 1000:
		reviews_label = f"{reviews / 1000:.1f}".rstrip("0").rstrip(".") + "k"
	else:
		reviews_label = str(reviews)
	return f"⭐ {rating:.1f} ({reviews_label})"


def _escape(text: str) -> str:
	return (
		text.replace("&", "&amp;")
		.replace("<", "&lt;")
		.replace(">", "&gt;")
		.replace('"', "&quot;")
		.replace("'", "&#39;")
	)


def _load_trip_from_query() -> None:
	qid = st.query_params.get("trip")
	if not qid or qid == st.session_state.loaded_trip_id:
		return
	st.session_state.loaded_trip_id = qid
	if not is_valid_trip_id(qid):
		st.session_state.trip_id = None
		st.warning(
			f"Không tìm thấy trip (có thể đã quá {_cfg().trip_retention_days} ngày không ai mở)."
		)
		return
	store = _trip_store()
	try:
		found = store.get(qid)
	except Exception:
		st.session_state.trip_id = None
		st.error("Không tải được trip lúc này, thử lại sau.")
		return
	if found is None:
		st.session_state.trip_id = None
		st.warning(
			f"Không tìm thấy trip (có thể đã quá {_cfg().trip_retention_days} ngày không ai mở)."
		)
		return

	found_request, found_itinerary = found
	st.session_state.trip = found_request
	st.session_state.itinerary = found_itinerary
	st.session_state.trip_id = qid
	st.session_state.selected_day = (
		found_itinerary.days[0].day_number if found_itinerary.days else 1
	)
	st.session_state.generation_error = None
	st.session_state.trip_save_warning = False
	try:
		loaded_msgs = store.list_messages(qid)
		st.session_state.messages = [
			{
				"id": msg.id,
				"role": msg.role,
				"content": msg.content,
				"payload": msg.payload,
			}
			for msg in loaded_msgs
		]
	except Exception as exc:
		logger.warning("list_messages failed: %s", type(exc).__name__)
		st.session_state.messages = []
		st.toast("Chưa tải được lịch sử chat.")


def _render_start_screen(
	run_settings: Settings | None,
	trial_email: str | None,
	global_only: bool,
) -> None:
	st.markdown("<div class='start-title'>Bạn muốn đi đâu?</div>", unsafe_allow_html=True)
	st.markdown(
		"<div class='start-sub'>Chọn nhanh gợi ý, trò chuyện ở khung bên trái hoặc điền form bên dưới.</div>",
		unsafe_allow_html=True,
	)
	c1, c2, c3 = st.columns(3)
	if c1.button("Đà Lạt 3 ngày", use_container_width=True):
		st.session_state.pending_chat_text = "Đà Lạt 3 ngày"
		st.rerun()
	if c2.button("Hội An 2 ngày", use_container_width=True):
		st.session_state.pending_chat_text = "Hội An 2 ngày"
		st.rerun()
	if c3.button("📷 Tải lịch tour", use_container_width=True):
		st.session_state.show_tour_hint = True

	if st.session_state.get("show_tour_hint"):
		st.info("Bấm biểu tượng đính kèm (📎) ở ô chat bên dưới để gửi ảnh lịch tour (png/jpg/webp ≤ 5 MB) hoặc dán trực tiếp lịch tour bằng chữ.")

	request = render_trip_form(_cfg().enable_experimental)
	if request:
		if not request.destination:
			st.error("Vui lòng nhập điểm đến.")
		elif run_settings is None:
			if _cfg().open_access:
				st.info(
					"Máy chủ chưa cấu hình API key dùng chung. "
					"Hãy mở mục “Dùng API key riêng” ở thanh bên."
				)
			else:
				st.info(
					"Đăng nhập Google ở thanh bên để dùng thử miễn phí, "
					"hoặc mở mục “Dùng API key riêng”."
				)
		else:
			_run(request, run_settings, trial_email, global_only)

	if st.session_state.generation_error:
		st.error(
			"Không tạo được lịch trình (nếu đang dùng thử thì lượt này không bị trừ). "
			f"Chi tiết: {st.session_state.generation_error}"
		)


def run_app() -> None:
	st.set_page_config(
		page_title="Đi đây đi đó",
		page_icon="🧭",
		layout="wide",
		initial_sidebar_state="collapsed",
	)
	st.markdown(CSS, unsafe_allow_html=True)
	st.markdown(
		"<div class='hero'><h1>🧭 Đi đây đi đó</h1>"
		"<p>Chat tư vấn, lịch trình từng ngày và bản đồ trực quan trên cùng một màn hình.</p></div>",
		unsafe_allow_html=True,
	)
	initialize_session_state()
	apply_pending_selected_day()
	run_settings, trial_email, global_only = _render_sidebar()
	_load_trip_from_query()

	routing_factory = (
		(lambda: RoutingService(run_settings.ors_api_key))
		if run_settings is not None and run_settings.ors_api_key
		else (lambda: None)
	)
	itinerary: Itinerary | None = st.session_state.itinerary
	trip: TripRequest | None = st.session_state.get("trip")

	if itinerary and trip and itinerary.days:
		col_chat, col_plan, col_map = st.columns([4, 5, 5], gap="medium")
		with col_chat:
			render_chat(itinerary, trip, st.session_state.trip_id, _trip_store(), routing_factory)
		with col_plan:
			_render_itinerary_header(itinerary, trip)
			day_numbers = [day.day_number for day in itinerary.days]
			if st.session_state.get("selected_day") not in day_numbers:
				st.session_state.selected_day = day_numbers[0]
			selected_day_num = st.segmented_control(
				"Chọn ngày",
				options=day_numbers,
				format_func=lambda n: f"Ngày {n}",
				key="selected_day",
				label_visibility="collapsed",
			)
			if selected_day_num not in day_numbers:
				selected_day_num = day_numbers[0]
			selected_day = next(
				day for day in itinerary.days if day.day_number == selected_day_num
			)
			_render_day_card(itinerary, trip, selected_day)
			_render_itinerary_footer(itinerary, trip)
		with col_map:
			render_day_map(selected_day)
	else:
		col_chat, col_start = st.columns([4, 7], gap="large")
		with col_chat:
			render_chat(None, None, st.session_state.trip_id, _trip_store(), routing_factory)
		with col_start:
			_render_start_screen(run_settings, trial_email, global_only)

	pending_text = st.session_state.pop("pending_chat_text", None)
	if pending_text:
		_handle_chat_submission(pending_text, None, run_settings, trial_email)

	chat_value = st.chat_input(
		"Hỏi quán, gửi ảnh lịch tour hoặc gõ “Đà Lạt 3 ngày”…",
		accept_file=True,
		file_type=["png", "jpg", "jpeg", "webp"],
		max_chars=2000,
	)
	if chat_value is not None:
		if isinstance(chat_value, str):
			_handle_chat_submission(chat_value, None, run_settings, trial_email)
		else:
			files = getattr(chat_value, "files", None) or []
			uploaded = files[0] if files else None
			_handle_chat_submission(
				getattr(chat_value, "text", ""),
				uploaded,
				run_settings,
				trial_email,
			)
