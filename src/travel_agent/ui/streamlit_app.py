from dataclasses import replace
from datetime import timedelta

import streamlit as st

from travel_agent.config.settings import Settings
from travel_agent.models.itinerary import Itinerary
from travel_agent.services.calendar_service import generate_ics_content
from travel_agent.services.quota_service import (
	ConsumeResult,
	InMemoryQuotaStore,
	QuotaService,
	SupabaseQuotaStore,
)
from travel_agent.ui.forms import TripRequest, render_trip_form
from travel_agent.ui.session_state import initialize_session_state
from travel_agent.workflows.travel_workflow import TravelWorkflow

STEP_LABELS = {
	"research": "🔎 Đã tìm hiểu điểm đến",
	"fetch_sources": "📰 Đã đọc thêm các nguồn du lịch",
	"search_flights": "🛫 Đã tìm chuyến bay",
	"search_hotels": "🏨 Đã tìm khách sạn",
	"plan_itinerary": "🗓️ Đã lên lịch trình",
}

CSS = """
<style>
.block-container {max-width: 860px; padding-top: 2rem;}
.hero h1 {font-size: 2.4rem; margin-bottom: 0;}
.hero p {color: #6b7280; margin-top: .25rem;}
.activity {display: flex; gap: .9rem; padding: .45rem 0; border-bottom: 1px dashed rgba(128,128,128,.25);}
.activity:last-child {border-bottom: none;}
.activity .time {font-variant-numeric: tabular-nums; font-weight: 600; min-width: 3.2rem; color: #0f766e;}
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


def _render_sidebar() -> tuple[Settings | None, str | None]:
	"""Return (settings to run with, trial email or None if BYOK)."""
	cfg = _cfg()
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
		own_serpapi = st.text_input("SerpAPI key", type="password").strip()
		own_llm = st.text_input("LLM API key", type="password").strip()
		own_model = st.text_input("LLM model", value=cfg.llm_model).strip()
		own_base_url = st.text_input("LLM base URL", value=cfg.llm_base_url).strip()

	if own_serpapi and own_llm:
		return (
			replace(
				cfg,
				serpapi_api_key=own_serpapi,
				llm_api_key=own_llm,
				llm_model=own_model,
				llm_base_url=own_base_url,
			),
			None,
		)
	if email and cfg.trial_available:
		return (
			replace(
				cfg,
				serpapi_api_key=cfg.trial_serpapi_api_key,
				llm_api_key=cfg.trial_llm_api_key,
				llm_model=cfg.trial_llm_model,
				llm_base_url=cfg.trial_llm_base_url,
			),
			email,
		)
	return None, None


# ---------- Running ----------

def _run(request: TripRequest, run_settings: Settings, trial_email: str | None) -> None:
	quota = _quota_service()
	if trial_email:
		try:
			result = quota.consume(trial_email)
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

	st.session_state.itinerary = None
	st.session_state.generation_error = None
	with st.status(f"Đang lập kế hoạch cho {request.destination}...", expanded=True) as status:
		try:
			itinerary = TravelWorkflow(run_settings).generate(
				request.destination,
				request.num_days,
				request.start_date,
				request.include_flights,
				request.include_hotels,
				request.departure_airport,
				request.adults,
				on_step=lambda node: STEP_LABELS.get(node) and st.write(STEP_LABELS[node]),
			)
		except Exception as error:
			if trial_email:
				quota.refund(trial_email)
			st.session_state.generation_error = str(error)
			status.update(label="Không tạo được lịch trình", state="error")
			return
		status.update(label="Xong! Lịch trình đã sẵn sàng", state="complete", expanded=False)
	st.session_state.itinerary = itinerary
	st.session_state.trip = request
	if trial_email:
		# Rerun so the sidebar badge shows the remaining runs after this one.
		st.rerun()


# ---------- Rendering ----------

def _render_itinerary(itinerary: Itinerary, request: TripRequest) -> None:
	st.subheader(f"🧳 {request.destination} · {request.num_days} ngày")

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
		with st.container(border=True):
			st.markdown(f"**Ngày {day.day_number}** · {day_date:%d/%m} — {day.title}")
			rows = []
			for activity in day.activities:
				time_label = activity.start_time.strftime("%H:%M") if activity.start_time else "—"
				rows.append(
					f"<div class='activity'><span class='time'>{time_label}</span>"
					f"<span>{_escape(activity.title)}</span></div>"
				)
			st.markdown("".join(rows), unsafe_allow_html=True)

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


def _escape(text: str) -> str:
	return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def run_app() -> None:
	st.set_page_config(page_title="Đi đây đi đó", page_icon="🧭", layout="centered")
	st.markdown(CSS, unsafe_allow_html=True)
	st.markdown(
		"<div class='hero'><h1>🧭 Đi đây đi đó</h1>"
		"<p>Nhập điểm đến, AI tự nghiên cứu và lên lịch trình từng ngày cho bạn.</p></div>",
		unsafe_allow_html=True,
	)
	initialize_session_state()
	run_settings, trial_email = _render_sidebar()

	request = render_trip_form(_cfg().enable_experimental)
	if request:
		if not request.destination:
			st.error("Vui lòng nhập điểm đến.")
		elif run_settings is None:
			st.info(
				"Đăng nhập Google ở thanh bên để dùng thử miễn phí, "
				"hoặc mở mục “Dùng API key riêng”."
			)
		else:
			_run(request, run_settings, trial_email)

	if st.session_state.generation_error:
		st.error(
			"Không tạo được lịch trình (nếu đang dùng thử thì lượt này không bị trừ). "
			f"Chi tiết: {st.session_state.generation_error}"
		)

	if st.session_state.itinerary and st.session_state.get("trip"):
		_render_itinerary(st.session_state.itinerary, st.session_state.trip)
