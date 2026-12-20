from dataclasses import replace
from datetime import timedelta

import streamlit as st

from travel_agent.agents.llm import friendly_llm_error
from travel_agent.config.settings import Settings
from travel_agent.models.itinerary import Itinerary
from travel_agent.services.calendar_service import generate_ics_content
from travel_agent.services.maps_links import day_directions_urls, place_url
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
from travel_agent.services.trip_store import (
	InMemoryTripStore,
	SupabaseTripStore,
	TripStore,
	is_valid_trip_id,
	maybe_purge,
)
from travel_agent.ui.forms import TripRequest, render_trip_form
from travel_agent.ui.session_state import initialize_session_state
from travel_agent.workflows.travel_workflow import TravelWorkflow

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
.block-container {max-width: 860px; padding-top: 2rem;}
.hero h1 {font-size: 2.4rem; margin-bottom: 0;}
.hero p {color: #6b7280; margin-top: .25rem;}
.activity {display: flex; gap: .9rem; padding: .45rem 0; border-bottom: 1px dashed rgba(128,128,128,.25);}
.activity:last-child {border-bottom: none;}
.activity .time {font-variant-numeric: tabular-nums; font-weight: 600; min-width: 3.2rem; color: #0f766e;}
.activity a {color: inherit; text-decoration: none;}
.activity a:hover {text-decoration: underline; color: #0f766e;}
.activity .rating {color: #6b7280; font-size: .85rem; white-space: nowrap;}
.leg {padding: .15rem 0 .25rem 4.1rem; font-size: .82rem; color: #6b7280;}
.quota {display: inline-block; padding: .2rem .6rem; border-radius: 999px; background: rgba(15,118,110,.12); color: #0f766e; font-weight: 600; font-size: .85rem;}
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
		maybe_purge(store, cfg.trip_retention_days)
	if trial_email:
		# Rerun so the sidebar badge shows the remaining runs after this one.
		st.rerun()


# ---------- Rendering ----------

def _render_itinerary(itinerary: Itinerary, request: TripRequest) -> None:
	st.subheader(f"🧳 {request.destination} · {request.num_days} ngày")
	trip_id = st.session_state.trip_id
	if trip_id:
		st.caption("🔗 Link trip (bấm biểu tượng copy để sao chép)")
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

	for day in itinerary.days:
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
					f"<div class='activity'><span class='time'>{time_label}</span>"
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


def run_app() -> None:
	st.set_page_config(page_title="Đi đây đi đó", page_icon="🧭", layout="centered")
	st.markdown(CSS, unsafe_allow_html=True)
	st.markdown(
		"<div class='hero'><h1>🧭 Đi đây đi đó</h1>"
		"<p>Nhập điểm đến, AI tự nghiên cứu và lên lịch trình từng ngày cho bạn.</p></div>",
		unsafe_allow_html=True,
	)
	initialize_session_state()
	run_settings, trial_email, global_only = _render_sidebar()

	qid = st.query_params.get("trip")
	if qid and qid != st.session_state.loaded_trip_id:
		st.session_state.loaded_trip_id = qid
		if not is_valid_trip_id(qid):
			st.session_state.trip_id = None
			st.warning(
				f"Không tìm thấy trip (có thể đã quá {_cfg().trip_retention_days} ngày không ai mở)."
			)
		else:
			try:
				found = _trip_store().get(qid)
			except Exception:
				st.session_state.trip_id = None
				st.error("Không tải được trip lúc này, thử lại sau.")
			else:
				if found is not None:
					found_request, found_itinerary = found
					st.session_state.trip = found_request
					st.session_state.itinerary = found_itinerary
					st.session_state.trip_id = qid
					st.session_state.generation_error = None
					st.session_state.trip_save_warning = False
				else:
					st.session_state.trip_id = None
					st.warning(
						f"Không tìm thấy trip (có thể đã quá {_cfg().trip_retention_days} ngày không ai mở)."
					)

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

	if st.session_state.itinerary and st.session_state.get("trip"):
		_render_itinerary(st.session_state.itinerary, st.session_state.trip)
