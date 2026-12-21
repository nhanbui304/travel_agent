from copy import deepcopy
from dataclasses import replace
from datetime import time
import logging

import streamlit as st

from travel_agent.agents.llm import StructuredLLM, friendly_llm_error
from travel_agent.config.settings import Settings
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.place import Place, normalize_name
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.calendar_service import generate_ics_content
from travel_agent.services.chat_service import ChatContext, ChatResult, ChatService, validate_image
from travel_agent.services.day_routing import refresh_day_routes
from travel_agent.services.maps_links import day_directions_urls
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.place_details import (
	PlaceDetailsError,
	fetch_place_details,
	is_food_place,
)
from travel_agent.services.place_search import (
	PlaceSearchResult,
	load_catalog_places,
	search_destination_places,
	trip_destination_center,
)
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
from travel_agent.services.trip_editor import (
	add_place_to_day,
	is_real_meal_slot,
	option_to_place,
	pick_insertion_slot,
)
from travel_agent.services.trip_store import (
	InMemoryTripStore,
	SupabaseTripStore,
	TripStore,
	is_valid_trip_id,
	maybe_purge,
)
from travel_agent.ui.chat_panel import render_chat
from travel_agent.ui.forms import prefill_form, render_trip_form
from travel_agent.ui.session_state import initialize_session_state
from travel_agent.ui.trip_board import render_trip_board
from travel_agent.workflows.travel_workflow import TravelWorkflow

logger = logging.getLogger(__name__)

STEP_LABELS = {
	"research": "Đã tìm hiểu điểm đến",
	"search_flights": "Đã tìm chuyến bay",
	"search_hotels": "Đã tìm khách sạn",
	"collect_places": "Đã lấy danh sách địa điểm từ Google Maps",
	"plan_itinerary": "Đã lên lịch trình",
	"optimize_routes": "Đã tính lộ trình di chuyển",
}

CSS = """
<style>
/* Compact page shell built on the light palette in .streamlit/config.toml */
/* Hide Streamlit header bar, deploy button, menu, footer and decoration line,
   while keeping the sidebar toggle clickable. */
[data-testid="stDecoration"],
[data-testid="stToolbarActions"],
[data-testid="stAppDeployButton"],
.stDeployButton,
[data-testid="stMainMenu"],
#MainMenu,
footer {display: none !important;}
[data-testid="stHeader"] {
	background: transparent !important;
	height: 2.6rem;
	pointer-events: none;
}
[data-testid="stHeader"] [data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="stSidebarCollapseButton"],
[data-testid="collapsedControl"] {
	pointer-events: auto;
}
.block-container {max-width: 100%; padding: 1.5rem 1.5rem 6rem;}

.hero {
	display: flex;
	align-items: baseline;
	flex-wrap: wrap;
	gap: 0.2rem 0.9rem;
	margin: 0 0 0.75rem;
	padding-bottom: 0.55rem;
	border-bottom: 1px solid #d6e3dc;
}
.hero h1 {
	font-size: 1.4rem;
	font-weight: 700;
	margin: 0;
	color: #1f6f5c;
	letter-spacing: -0.02em;
	line-height: 1.2;
}
.hero p {color: #4f6660; margin: 0; font-size: 0.88rem; line-height: 1.4;}

.st-key-start_shell {
	max-width: 760px;
	margin: 0.4rem auto 0;
	transition: margin-right 0.18s ease-out;
}
.start-title {
	font-size: 1.5rem;
	font-weight: 700;
	margin: 0 0 0.3rem;
	color: #16302a;
	letter-spacing: -0.015em;
	line-height: 1.25;
}
.start-sub {color: #4f6660; margin: 0 0 1rem; font-size: 0.92rem; line-height: 1.5;}

.st-key-chat_messages::-webkit-scrollbar {width: 6px;}
.st-key-chat_messages::-webkit-scrollbar-thumb {
	background: #c2d4cb;
	border-radius: 999px;
}
.st-key-chat_messages::-webkit-scrollbar-track {background: transparent;}

.st-key-undo_toast {
	background: #eef4f1;
	border: 1px solid #1f6f5c55;
	border-radius: 10px;
	padding: 0.45rem 0.75rem;
	margin-bottom: 0.55rem;
}
.st-key-undo_toast p {margin: 0; font-size: 0.88rem; color: #16302a; font-weight: 500;}

/* Quota badge in sidebar */
.quota {
	display: inline-block;
	padding: 0.2rem 0.6rem;
	border-radius: 999px;
	background: #eef4f1;
	border: 1px solid #d6e3dc;
	color: #1f6f5c;
	font-weight: 600;
	font-size: 0.84rem;
}

/* Floating chat panel + bottom-left pill launcher (bottom-right kept completely clear) */
.st-key-chat_panel {
	position: fixed;
	left: 20px;
	right: auto;
	bottom: 76px;
	z-index: 999995;
	width: 380px;
	max-width: calc(100vw - 32px);
	height: min(calc(100vh - 108px), 580px);
	background: #ffffff;
	border: 1px solid #d6e3dc;
	border-radius: 16px;
	box-shadow: 0 12px 32px rgba(22, 48, 42, 0.16), 0 2px 8px rgba(22, 48, 42, 0.08);
	overflow: hidden;
	display: flex;
	flex-direction: column;
	gap: 0 !important;
	padding: 0 !important;
	opacity: 1;
	visibility: visible;
	transform: translateY(0);
	transition: opacity 200ms ease-out, transform 200ms ease-out, visibility 200ms ease-out;
}
.st-key-chat_panel > [data-testid="stElementContainer"] {
	flex: 0 0 auto;
	min-height: 44px;
}
.st-key-chat_panel > [data-testid="stLayoutWrapper"]:has(.st-key-chat_header) {
	flex: 0 0 auto;
}
.st-key-chat_panel > [data-testid="stLayoutWrapper"]:has(.st-key-chat_messages) {
	flex: 1 1 auto;
	min-height: 0;
	display: flex;
	flex-direction: column;
	overflow: hidden;
}
.st-key-chat_panel > [data-testid="stLayoutWrapper"]:has(.st-key-chat_input_slot) {
	flex: 0 0 auto;
}
.st-key-chat_panel > [data-testid="stVerticalBlock"],
.st-key-chat_panel > div > [data-testid="stVerticalBlock"] {
	flex: 1 1 auto;
	min-height: 0;
	height: 100%;
	gap: 0 !important;
}
.st-key-chat_header {
	background: #eef4f1;
	border-bottom: 1px solid #d6e3dc;
	padding: 0.35rem 0.65rem 0.35rem 1rem;
	min-height: 44px;
	flex: 0 0 auto;
}
.st-key-chat_header [data-testid="stHorizontalBlock"] {
	flex-wrap: nowrap !important;
	gap: 0.4rem !important;
	align-items: center !important;
}
.st-key-chat_header [data-testid="stColumn"]:last-child {
	display: flex;
	justify-content: flex-end;
	flex: 0 0 auto !important;
	width: auto !important;
}
.st-key-chat_header button {
	min-height: 30px !important;
	height: 30px !important;
	width: 30px !important;
	padding: 0 !important;
	border-radius: 999px !important;
	border: 1px solid transparent !important;
	background: transparent !important;
	color: #35524b !important;
	font-size: 0.9rem !important;
	line-height: 1 !important;
}
.st-key-chat_header button:hover {
	background: #d6e3dc !important;
	color: #16302a !important;
}
.chat-panel-header {
	padding: 0.25rem 0;
	margin: 0;
	display: flex;
	align-items: center;
	color: #16302a;
	font-size: 0.94rem;
	font-weight: 600;
	line-height: 1.3;
	flex: 0 0 auto;
}
.st-key-chat_messages {
	flex: 1 1 auto;
	min-height: 0;
	height: 100%;
	overflow-y: auto;
	overflow-x: hidden;
	display: flex;
	flex-direction: column-reverse;
	justify-content: flex-start !important;
	padding: 0.85rem 0.8rem 0.8rem;
	background: #fbfcfb;
	scrollbar-width: thin;
	scrollbar-color: #c2d4cb transparent;
}
.st-key-chat_input_slot {
	flex: 0 0 auto;
	padding: 0.5rem 0.7rem 0.65rem;
	background: #ffffff;
	border-top: 1px solid #d6e3dc;
}
.st-key-chat_input_slot [data-testid="stChatInput"] {margin: 0;}

/* Distinct, readable chat bubbles on light theme */
.st-key-chat_messages > [data-testid="stLayoutWrapper"],
.st-key-chat_messages > .st-key-chat_messages_inner {
	flex: 0 0 auto;
	width: 100%;
	margin-top: 0;
	margin-bottom: auto;
}
.st-key-chat_messages_inner {
	display: flex;
	flex-direction: column;
	gap: 0.65rem !important;
	width: 100%;
}
.st-key-chat_messages [data-testid="stChatMessage"] {
	box-sizing: border-box !important;
	width: auto !important;
	max-width: calc(100% - 1.25rem) !important;
	padding: 0.65rem 0.8rem !important;
	margin: 0 0 0.55rem !important;
	border-radius: 14px !important;
	gap: 0.55rem !important;
	align-items: flex-start !important;
}
.st-key-chat_messages [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
	background: #eef4f1 !important;
	border: 1px solid #d6e3dc !important;
	color: #16302a !important;
	margin-right: auto !important;
	border-bottom-left-radius: 4px !important;
}
.st-key-chat_messages [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
	background: #1f6f5c !important;
	border: 1px solid #1f6f5c !important;
	color: #ffffff !important;
	margin-left: auto !important;
	flex-direction: row-reverse !important;
	border-bottom-right-radius: 4px !important;
}
.st-key-chat_messages [data-testid="stChatMessageAvatarAssistant"] {
	background: #1f6f5c !important;
	color: #ffffff !important;
}
.st-key-chat_messages [data-testid="stChatMessageAvatarUser"] {
	background: rgba(255, 255, 255, 0.22) !important;
	color: #ffffff !important;
}
.st-key-chat_messages [data-testid="stChatMessageContent"] {
	padding: 0 !important;
	min-width: 0;
	overflow-wrap: break-word;
}
.st-key-chat_messages [data-testid="stChatMessageContent"] [data-testid="stVerticalBlock"] {
	gap: 0.45rem !important;
}
.st-key-chat_messages [data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"] {
	margin: 0 !important;
	padding: 0 !important;
}
.st-key-chat_messages [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p,
.st-key-chat_messages [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) li,
.st-key-chat_messages [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) span {
	color: #ffffff;
}
.st-key-chat_messages [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) code {
	background: rgba(255, 255, 255, 0.18);
	color: #ffffff;
}
.st-key-chat_messages [data-testid="stChatMessage"] p {
	font-size: 0.88rem;
	line-height: 1.45;
	margin-bottom: 0.35rem;
}
.st-key-chat_messages [data-testid="stChatMessage"] p:last-child {margin-bottom: 0;}
.chat-edit-card {
	background: #ffffff;
	border: 1px solid #c2d4cb;
	border-radius: 10px;
	padding: 0.55rem 0.7rem;
	margin: 0.25rem 0 0.45rem;
	color: #16302a;
}
.chat-edit-item {
	font-size: 0.84rem;
	line-height: 1.45;
	font-weight: 500;
	padding: 0.22rem 0;
	border-bottom: 1px solid #edf2ef;
}
.chat-edit-item:last-child {border-bottom: none;}
.chat-edit-stops {
	margin: 0.15rem 0 0.3rem 1.05rem;
	padding: 0;
	font-size: 0.78rem;
	line-height: 1.4;
	color: #4f6660;
}
.chat-edit-stops li {margin-bottom: 0.1rem;}

/* Pill launcher button at bottom-left on every page and width */
.st-key-chat_toggle {
	position: fixed;
	left: 20px;
	right: auto;
	bottom: 20px;
	z-index: 999996;
	width: auto !important;
	transition: opacity 180ms ease-out, visibility 180ms ease-out;
}
.st-key-chat_toggle .stButton,
.st-key-chat_toggle .stElementContainer {width: auto !important;}
.st-key-chat_toggle button {
	position: relative;
	width: auto !important;
	min-width: 44px !important;
	height: 44px !important;
	min-height: 44px !important;
	padding: 0 18px !important;
	border-radius: 999px !important;
	background: #1f6f5c !important;
	color: #ffffff !important;
	border: 1px solid #185a4a !important;
	box-shadow: 0 6px 20px rgba(22, 48, 42, 0.24) !important;
	font-size: 0.92rem !important;
	font-weight: 600 !important;
	line-height: 1 !important;
	display: inline-flex !important;
	align-items: center;
	justify-content: center;
	white-space: nowrap !important;
	overflow: visible !important;
	transition: background 0.15s ease, transform 0.15s ease, box-shadow 0.15s ease;
}
.st-key-chat_toggle button:hover {
	background: #185a4a !important;
	transform: translateY(-1px);
	box-shadow: 0 8px 24px rgba(22, 48, 42, 0.3) !important;
}
.st-key-chat_toggle button:active {transform: translateY(0);}
.st-key-chat_toggle button p {margin: 0; line-height: 1; font-size: 0.92rem; font-weight: 600; color: #ffffff;}

/* Clear keyboard focus on custom-styled controls */
.st-key-chat_toggle button:focus-visible {
	outline: 3px solid #e3912b !important;
	outline-offset: 3px !important;
}
.st-key-trip_header button:focus-visible,
.st-key-trip_header a:focus-visible,
.st-key-undo_toast button:focus-visible,
.st-key-day_actions button:focus-visible,
.st-key-day_actions a:focus-visible,
.st-key-chat_panel button:focus-visible {
	outline: 2px solid #1f6f5c !important;
	outline-offset: 2px !important;
}

/* Narrow viewport: tighter padding and wrap header buttons */
@media (max-width: 900px) {
	.block-container {padding: 1.75rem 0.9rem 6.5rem;}
	.st-key-trip_header > div > [data-testid="stHorizontalBlock"],
	.st-key-trip_header > [data-testid="stHorizontalBlock"] {
		flex-wrap: wrap;
		gap: 0.5rem;
	}
}

/* Phone viewport: floating chat opens above bottom-left launcher and clears bottom-right 90x90 corner */
@media (max-width: 639px) {
	.st-key-chat_panel {
		left: 8px;
		right: 8px;
		bottom: 92px;
		width: auto;
		max-width: none;
		height: calc(100vh - 112px);
		height: calc(100dvh - 112px);
		border-radius: 16px;
	}
	.st-key-chat_toggle {left: 20px; right: auto; bottom: 20px;}
}

@media (prefers-reduced-motion: reduce) {
	.st-key-chat_panel,
	.st-key-chat_toggle button,
	.st-key-start_shell {
		transition: none !important;
		animation: none !important;
		transform: none !important;
	}
}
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
		st.session_state.selected_day_seq = int(st.session_state.get("selected_day_seq", 0)) + 1


def _clear_board_transient_state() -> None:
	st.session_state.board_search_result = None
	st.session_state.board_place_detail = None
	st.session_state.undo_snapshot = None
	st.session_state.pending_chat_place = None
	st.session_state.chat_edit_errors = {}
	st.session_state.applied_edit_ids = set()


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
	st.session_state.chat_open = True
	st.session_state.chat_unread = False
	_clear_board_transient_state()
	if "trip" in st.query_params:
		del st.query_params["trip"]


def _close_chat() -> None:
	st.session_state.chat_open = False


def _toggle_chat() -> None:
	opening = not st.session_state.get("chat_open", False)
	st.session_state.chat_open = opening
	if opening:
		st.session_state.chat_unread = False


def _mark_unread_if_closed() -> None:
	if not st.session_state.get("chat_open", True):
		st.session_state.chat_unread = True


def _chat_state_css(chat_open: bool, chat_unread: bool, *, has_trip: bool = False) -> str:
	rules: list[str] = []
	if chat_open:
		if has_trip:
			# On desktop trip pages (>= 1100px), dock chat on the right ending 96px above
			# the viewport bottom so right:0-90px, bottom:0-90px stays completely clear.
			rules.append(
				"@media (min-width:1100px){"
				"[data-testid='stHeader']{height:1.9rem;}"
				".block-container{padding-top:0.5rem;padding-bottom:1.5rem;}"
				".hero{margin:0 0 0.45rem;padding-bottom:0.35rem;}"
				".st-key-main_layout{width:calc(100% - 396px) !important;"
				"max-width:calc(100% - 396px) !important;min-width:0 !important;}"
				".st-key-trip_header button,.st-key-trip_header a{padding-inline:0.5rem;font-size:0.84rem;}"
				".st-key-chat_panel{"
				"top:48px;left:auto;right:16px;bottom:96px;width:380px;max-width:380px;"
				"height:auto;max-height:none;border-radius:14px;"
				"box-shadow:0 2px 10px rgba(22,48,42,0.06);z-index:50;}"
				".st-key-chat_toggle{opacity:0;visibility:hidden;pointer-events:none;}"
				"}"
			)
		else:
			rules.append(
				"@media (min-width:1180px){.st-key-start_shell{margin-left:412px;margin-right:auto;}}"
			)
	else:
		rules.append(
			".st-key-chat_panel{"
			"opacity:0;visibility:hidden;pointer-events:none;"
			"transform:translateY(12px);}"
		)
		if has_trip:
			rules.append(
				"@media (min-width:1100px){"
				"[data-testid='stHeader']{height:1.9rem;}"
				".block-container{padding-top:0.5rem;padding-bottom:5rem;}"
				".hero{margin:0 0 0.45rem;padding-bottom:0.35rem;}"
				"}"
			)
	if chat_unread and not chat_open:
		rules.append(
			".st-key-chat_toggle button::after{"
			"content:'';position:absolute;top:-3px;right:-3px;"
			"width:12px;height:12px;border-radius:999px;"
			"background:#e3912b;border:2px solid #fbfcfb;}"
		)
	return f"<style>{''.join(rules)}</style>" if rules else ""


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
			user_notes = "\n".join(
				m.get("content", "")
				for m in st.session_state.get("messages", [])
				if m.get("role") == "user" and m.get("content")
			)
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
				notes=user_notes,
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
	st.session_state.chat_open = False
	st.session_state.chat_unread = False
	_clear_board_transient_state()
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
	resolved_place: Place | None = None,
) -> None:
	user_text = (text or "").strip()
	image_tuple: tuple[bytes, str] | None = None
	if uploaded_file is not None:
		validated = validate_image(uploaded_file.name, uploaded_file.getvalue())
		if isinstance(validated, str):
			warn_msg = {"id": None, "role": "assistant", "content": validated, "payload": None}
			st.session_state.messages.append(warn_msg)
			_persist_message(st.session_state.trip_id, warn_msg)
			_mark_unread_if_closed()
			st.rerun()
			return
		image_tuple = validated

	if not user_text and image_tuple is None:
		return

	display_text = user_text or "(đã gửi ảnh)"
	if user_text and image_tuple is not None:
		display_text = user_text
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
		_mark_unread_if_closed()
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
			if resolved_place is not None:
				result = chat_service.advise_on_place(resolved_place, ctx)
			else:
				result = chat_service.handle(user_text, image_tuple, ctx)
		except Exception as exc:
			logger.warning("chat submission failed: %s", type(exc).__name__)
			message = friendly_llm_error(str(exc)) or "Đã có lỗi khi xử lý tin nhắn."
			result = ChatResult(reply=message)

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
		# Keep chat open when a trip is created/replaced from chat (user is mid-conversation).
		st.session_state.chat_open = True
		st.session_state.chat_unread = False
		_clear_board_transient_state()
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
	_mark_unread_if_closed()
	if result.form_fill is not None:
		prefill_form(result.form_fill)
	st.rerun()


# ---------- Rendering ----------

_CANDIDATE_OPTION_SLOTS = (time(9, 0), time(10, 30), time(14, 0), time(15, 30), time(17, 0))


def pick_option_start_time(day: ItineraryDay) -> time:
	timed_minutes = [
		act.start_time.hour * 60 + act.start_time.minute
		for act in day.activities
		if act.start_time is not None
	]
	if not timed_minutes:
		return time(9, 0)
	for slot in _CANDIDATE_OPTION_SLOTS:
		slot_min = slot.hour * 60 + slot.minute
		if all(abs(slot_min - existing) >= 60 for existing in timed_minutes):
			return slot
	return time(15, 0)


def add_option_to_day(
	itinerary: Itinerary,
	destination: str,
	transport: str,
	option_index: int,
	day_number: int,
	routing_factory,
	trip_id: str | None = None,
	trip_store: TripStore | None = None,
) -> bool:
	if not (0 <= option_index < len(itinerary.options)):
		return False
	target_day = next((d for d in itinerary.days if d.day_number == day_number), None)
	if target_day is None:
		return False

	prev_options = list(itinerary.options)
	prev_activities = deepcopy(target_day.activities)
	prev_legs = deepcopy(target_day.legs)
	prev_suggestion = deepcopy(target_day.suggestion)
	prev_durations = deepcopy(target_day.duration_matrix)
	prev_distances = deepcopy(target_day.distance_matrix)
	prev_warnings = list(target_day.warnings)

	try:
		option = itinerary.options[option_index]
		place = option_to_place(option, destination)
		start = pick_option_start_time(target_day)
		add_place_to_day(itinerary, place, day_number, "insert", start, None)

		routing = routing_factory() if routing_factory is not None else None
		if routing is not None:
			refresh_day_routes(
				target_day,
				destination,
				transport,
				routing,
				geocode_missing=False,
			)
		else:
			target_day.legs = []
			target_day.suggestion = None
			target_day.duration_matrix = None
			target_day.distance_matrix = None
			target_day.warnings = []

		del itinerary.options[option_index]
		if trip_id and trip_store is not None:
			trip_store.update_itinerary(trip_id, itinerary)
	except Exception:
		itinerary.options = prev_options
		target_day.activities = prev_activities
		target_day.legs = prev_legs
		target_day.suggestion = prev_suggestion
		target_day.duration_matrix = prev_durations
		target_day.distance_matrix = prev_distances
		target_day.warnings = prev_warnings
		raise
	return True


def _render_single_day_actions(itinerary: Itinerary, request: TripRequest, day: ItineraryDay) -> None:
	trip_id = st.session_state.trip_id
	with st.container(key="day_actions"):
		for warning in day.warnings:
			st.warning(warning)

		day_locations = [a.location or a.title for a in day.activities]
		day_urls = day_directions_urls(day_locations, request.destination, request.transport)
		for part_idx, url in enumerate(day_urls, start=1):
			label = (
				f"Mở lộ trình ngày {day.day_number} trên Google Maps"
				if len(day_urls) == 1
				else f"Mở lộ trình ngày {day.day_number} trên Google Maps (chặng {part_idx}/{len(day_urls)})"
			)
			st.link_button(label, url)

		if day.suggestion:
			suggested_lines = []
			for new_pos, old_idx in enumerate(day.suggestion.order):
				slot_time = day.activities[new_pos].start_time
				time_str = slot_time.strftime("%H:%M") if slot_time else "—"
				suggested_lines.append(f"- **{time_str}** {day.activities[old_idx].title}")
			st.info(
				f"Đổi thứ tự này tiết kiệm ~{day.suggestion.saved_minutes} phút\n\n"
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
					st.session_state.undo_snapshot = None
					if trip_id:
						try:
							_trip_store().update_itinerary(trip_id, itinerary)
						except Exception:
							st.toast("Chưa lưu được thay đổi")
					st.rerun()
			with col_map:
				for part_idx, url in enumerate(suggested_urls, start=1):
					label = (
						"Xem lộ trình đề xuất trên Google Maps"
						if len(suggested_urls) == 1
						else f"Xem lộ trình đề xuất (chặng {part_idx}/{len(suggested_urls)})"
					)
					st.link_button(label, url)


def add_search_place_to_day(
	itinerary: Itinerary,
	destination: str,
	transport: str,
	place: Place,
	day_number: int,
	routing_factory,
	trip_id: str | None = None,
	trip_store: TripStore | None = None,
) -> ItineraryActivity:
	target_day = next((d for d in itinerary.days if d.day_number == day_number), None)
	if target_day is None:
		raise ValueError(f"Không tìm thấy ngày {day_number}")

	prev_activities = deepcopy(target_day.activities)
	prev_legs = deepcopy(target_day.legs)
	prev_suggestion = deepcopy(target_day.suggestion)
	prev_durations = deepcopy(target_day.duration_matrix)
	prev_distances = deepcopy(target_day.distance_matrix)
	prev_warnings = list(target_day.warnings)

	try:
		existing_times = [
			(act, act.start_time)
			for act in target_day.activities
			if act.start_time is not None
		]
		existing_ids = {id(act) for act in target_day.activities}
		start = pick_insertion_slot(target_day, place.lat, place.lon)
		meal = is_real_meal_slot(start, place.category)
		title = f"Ăn tại {place.name}" if meal else f"Ghé {place.name}"
		add_place_to_day(
			itinerary,
			place,
			day_number,
			"insert",
			start,
			None,
			title=title,
			location=place.name,
			is_meal=meal,
		)
		added = next(
			(a for a in target_day.activities if id(a) not in existing_ids),
			target_day.activities[-1],
		)

		routing = routing_factory() if routing_factory is not None else None
		if routing is not None:
			refresh_day_routes(
				target_day,
				destination,
				transport,
				routing,
				geocode_missing=False,
			)
		else:
			target_day.legs = []
			target_day.suggestion = None
			target_day.duration_matrix = None
			target_day.distance_matrix = None
			target_day.warnings = []

		for act, orig_time in existing_times:
			if act.start_time is not None and act.start_time < orig_time:
				act.start_time = orig_time

		final_meal = is_real_meal_slot(added.start_time, place.category)
		if final_meal != added.is_meal:
			added.is_meal = final_meal
			added.title = f"Ăn tại {place.name}" if final_meal else f"Ghé {place.name}"
			time_prefix = f"{added.start_time.strftime('%H:%M')} " if added.start_time is not None else ""
			added.description = f"{time_prefix}{added.title} | {added.location or place.name}".strip()

		if trip_id and trip_store is not None:
			trip_store.update_itinerary(trip_id, itinerary)
	except Exception:
		target_day.activities = prev_activities
		target_day.legs = prev_legs
		target_day.suggestion = prev_suggestion
		target_day.duration_matrix = prev_durations
		target_day.distance_matrix = prev_distances
		target_day.warnings = prev_warnings
		raise

	return added


def remove_activity_from_day(
	itinerary: Itinerary,
	destination: str,
	transport: str,
	day_number: int,
	activity_index: int,
	routing_factory,
	trip_id: str | None = None,
	trip_store: TripStore | None = None,
) -> str | None:
	target_day = next((d for d in itinerary.days if d.day_number == day_number), None)
	if target_day is None or not (0 <= activity_index < len(target_day.activities)):
		return None

	prev_activities = deepcopy(target_day.activities)
	prev_legs = deepcopy(target_day.legs)
	prev_suggestion = deepcopy(target_day.suggestion)
	prev_durations = deepcopy(target_day.duration_matrix)
	prev_distances = deepcopy(target_day.distance_matrix)
	prev_warnings = list(target_day.warnings)

	try:
		removed = target_day.activities.pop(activity_index)
		routing = routing_factory() if routing_factory is not None else None
		if routing is not None:
			refresh_day_routes(
				target_day,
				destination,
				transport,
				routing,
				geocode_missing=False,
			)
		else:
			target_day.legs = []
			target_day.suggestion = None
			target_day.duration_matrix = None
			target_day.distance_matrix = None
			target_day.warnings = []

		if trip_id and trip_store is not None:
			trip_store.update_itinerary(trip_id, itinerary)
	except Exception:
		target_day.activities = prev_activities
		target_day.legs = prev_legs
		target_day.suggestion = prev_suggestion
		target_day.duration_matrix = prev_durations
		target_day.distance_matrix = prev_distances
		target_day.warnings = prev_warnings
		raise
	return removed.title


def _get_destination_catalog(destination: str, places_store: PlacesStore) -> list[Place]:
	dest_norm = normalize_name(destination or "")
	if not dest_norm:
		return []
	cache: dict[str, list[Place]] = st.session_state.setdefault("board_catalog_cache", {})
	if dest_norm not in cache:
		cache[dest_norm] = load_catalog_places(places_store, destination)
	return cache[dest_norm]


def _merge_into_catalog_cache(destination: str, new_places: list[Place]) -> None:
	if not new_places:
		return
	dest_norm = normalize_name(destination or "")
	if not dest_norm:
		return
	cache: dict[str, list[Place]] = st.session_state.setdefault("board_catalog_cache", {})
	existing = cache.get(dest_norm, [])
	by_id = {p.place_id: p for p in existing}
	for place in new_places:
		by_id[place.place_id] = place
	cache[dest_norm] = list(by_id.values())


def handle_board_event(
	event: dict | None,
	itinerary: Itinerary,
	request: TripRequest,
	*,
	catalog: list[Place],
	search_result: PlaceSearchResult | None,
	run_settings: Settings | None,
	routing_factory,
	trip_id: str | None,
	trip_store: TripStore,
	places_store: PlacesStore,
) -> bool:
	"""Handle one board v2 component event idempotently by event['id']. Return True to rerun."""
	if not isinstance(event, dict):
		return False
	event_id = str(event.get("id") or "").strip()
	if not event_id:
		return False
	handled: list[str] = st.session_state.setdefault("board_handled_event_ids", [])
	if event_id in handled:
		return False
	handled.append(event_id)
	if len(handled) > 200:
		del handled[:-200]

	ev_type = str(event.get("type") or "")

	# Keep Python's selected_day aligned with the client-side day tabs whenever an event fires.
	day_options = ["all", *(d.day_number for d in itinerary.days)]
	ev_selected_day = event.get("selected_day")
	if ev_selected_day in day_options:
		st.session_state.selected_day = ev_selected_day

	if ev_type == "close_place_detail":
		st.session_state.board_place_detail = None
		return True

	if ev_type == "open_place_detail":
		req_key = str(event.get("request_key") or "").strip()
		place_id = str(event.get("place_id") or "").strip()
		name = str(event.get("name") or "").strip()
		category = str(event.get("category") or "").strip()
		is_meal = bool(event.get("is_meal"))
		price_text = str(event.get("price_text") or "").strip()
		food = is_food_place(category, is_meal=is_meal)
		maps = (
			MapsSearchService(run_settings.serpapi_api_key)
			if run_settings is not None and run_settings.serpapi_api_key
			else None
		)
		llm = (
			StructuredLLM(run_settings)
			if (not food and run_settings is not None and run_settings.llm_api_key)
			else None
		)
		try:
			details = fetch_place_details(
				place_id,
				name=name,
				category=category,
				destination=request.destination,
				is_meal=is_meal,
				maps=maps,
				llm=llm,
				llm_timeout=run_settings.llm_extract_timeout if run_settings is not None else 30.0,
			)
			st.session_state.board_place_detail = {
				"request_key": req_key,
				"status": "ready",
				"details": details,
				"is_food": food,
				"price_text": price_text,
			}
		except (PlaceDetailsError, Exception) as exc:
			logger.warning("open_place_detail failed: %s", type(exc).__name__)
			st.session_state.board_place_detail = {
				"request_key": req_key,
				"status": "error",
			}
		return True

	if ev_type == "apply_route_suggestion":
		try:
			day_num = int(event.get("day"))
		except (TypeError, ValueError):
			return False
		target_day = next((d for d in itinerary.days if d.day_number == day_num), None)
		if target_day is None or not target_day.suggestion:
			return False
		apply_order(target_day, target_day.suggestion.order)
		st.session_state.undo_snapshot = None
		st.session_state.board_place_detail = None
		st.session_state.pending_selected_day = day_num
		if trip_id:
			try:
				trip_store.update_itinerary(trip_id, itinerary)
			except Exception:
				st.toast("Chưa lưu được thay đổi")
		return True

	if ev_type == "close_search":
		st.session_state.board_search_result = None
		st.session_state.board_place_detail = None
		return True

	if ev_type == "pick_catalog":
		place_id = str(event.get("place_id") or "")
		query = str(event.get("query") or "").strip()
		matched = next((p for p in catalog if p.place_id == place_id), None)
		if matched is not None:
			st.session_state.board_search_result = PlaceSearchResult(
				query=query or matched.name,
				places=[matched],
			)
			return True
		ev_type = "search"

	if ev_type == "search":
		query = str(event.get("query") or "").strip()
		maps = (
			MapsSearchService(run_settings.serpapi_api_key)
			if run_settings is not None and run_settings.serpapi_api_key
			else None
		)
		search_cache: dict = st.session_state.setdefault("board_search_cache", {})
		center = trip_destination_center(itinerary, catalog)
		res = search_destination_places(
			query,
			request.destination,
			maps,
			places_store,
			center=center,
			cache=search_cache,
		)
		st.session_state.board_search_result = res
		if res.places:
			_merge_into_catalog_cache(request.destination, res.places)
		return True

	if ev_type == "add_search_place":
		place_id = str(event.get("place_id") or "")
		try:
			day_num = int(event.get("day") or 1)
		except (TypeError, ValueError):
			return False
		pool = list(search_result.places) if search_result is not None else []
		place = next((p for p in pool if p.place_id == place_id), None)
		if place is None:
			place = next((p for p in catalog if p.place_id == place_id), None)
		if place is None:
			return False
		prev_itinerary = deepcopy(itinerary)
		prev_day = st.session_state.get("selected_day")
		try:
			add_search_place_to_day(
				itinerary,
				request.destination,
				request.transport,
				place,
				day_num,
				routing_factory,
				trip_id=trip_id,
				trip_store=trip_store,
			)
		except Exception as exc:
			logger.warning("add_search_place_to_day failed: %s", type(exc).__name__)
			st.toast("Chưa thêm được địa điểm lúc này.")
			return False
		st.session_state.undo_snapshot = {
			"trip_id": trip_id,
			"message": f"Đã thêm {place.name} vào ngày {day_num}",
			"itinerary": prev_itinerary,
			"selected_day": prev_day,
		}
		st.session_state.board_search_result = None
		st.session_state.board_place_detail = None
		st.session_state.pending_selected_day = day_num
		return True

	if ev_type == "ask_assistant":
		name = str(event.get("name") or "").strip()
		place_id = str(event.get("place_id") or "").strip()
		pool = list(search_result.places) if search_result is not None else []
		matched_place = next((p for p in pool if p.place_id == place_id), None) if place_id else None
		if matched_place is None and place_id:
			matched_place = next((p for p in catalog if p.place_id == place_id), None)
		if not name and matched_place is not None:
			name = matched_place.name
		if not name:
			return False
		st.session_state.chat_open = True
		st.session_state.chat_unread = False
		st.session_state.pending_chat_text = (
			f"Có nên thêm {name} vào lịch không? Nên đi ngày nào, giờ nào?"
		)
		st.session_state.pending_chat_place = matched_place
		return True

	if ev_type == "add_option":
		try:
			opt_idx = int(event.get("option_index"))
			day_num = int(event.get("day") or 1)
		except (TypeError, ValueError):
			return False
		if not (0 <= opt_idx < len(itinerary.options)):
			return False
		opt_name = itinerary.options[opt_idx].name
		prev_itinerary = deepcopy(itinerary)
		prev_day = st.session_state.get("selected_day")
		try:
			added = add_option_to_day(
				itinerary,
				request.destination,
				request.transport,
				opt_idx,
				day_num,
				routing_factory,
				trip_id=trip_id,
				trip_store=trip_store,
			)
		except Exception as exc:
			logger.warning("add_option_to_day failed: %s", type(exc).__name__)
			st.toast("Chưa lưu được thay đổi.")
			return False
		if added:
			st.session_state.undo_snapshot = {
				"trip_id": trip_id,
				"message": f"Đã thêm {opt_name} vào ngày {day_num}",
				"itinerary": prev_itinerary,
				"selected_day": prev_day,
			}
			st.session_state.board_place_detail = None
			st.session_state.pending_selected_day = day_num
			return True
		return False

	if ev_type == "remove_activity":
		try:
			day_num = int(event.get("day"))
			act_idx = int(event.get("activity_index"))
		except (TypeError, ValueError):
			return False
		prev_itinerary = deepcopy(itinerary)
		prev_day = st.session_state.get("selected_day")
		try:
			removed_title = remove_activity_from_day(
				itinerary,
				request.destination,
				request.transport,
				day_num,
				act_idx,
				routing_factory,
				trip_id=trip_id,
				trip_store=trip_store,
			)
		except Exception as exc:
			logger.warning("remove_activity_from_day failed: %s", type(exc).__name__)
			st.toast("Chưa lưu được thay đổi.")
			return False
		if removed_title is not None:
			st.session_state.undo_snapshot = {
				"trip_id": trip_id,
				"message": f"Đã bỏ {removed_title} khỏi ngày {day_num}",
				"itinerary": prev_itinerary,
				"selected_day": prev_day,
			}
			st.session_state.board_place_detail = None
			return True
		return False

	return False


def _render_undo_banner(trip_id: str | None, trip_store: TripStore) -> None:
	snapshot = st.session_state.get("undo_snapshot")
	if not isinstance(snapshot, dict) or snapshot.get("itinerary") is None:
		return
	if snapshot.get("trip_id") != trip_id:
		st.session_state.undo_snapshot = None
		return
	with st.container(key="undo_toast"):
		msg_col, undo_col, close_col = st.columns([5.2, 1.3, 0.5], vertical_alignment="center")
		with msg_col:
			st.markdown(f"✓ {snapshot.get('message', '')}")
		with undo_col:
			if st.button("Hoàn tác", key="undo_trip_btn", use_container_width=True):
				restored: Itinerary = snapshot["itinerary"]
				if trip_id:
					try:
						trip_store.update_itinerary(trip_id, restored)
					except Exception as exc:
						logger.warning("undo update_itinerary failed: %s", type(exc).__name__)
						st.toast("Chưa lưu được thay đổi hoàn tác.")
						return
				st.session_state.itinerary = restored
				if snapshot.get("selected_day") is not None:
					st.session_state.pending_selected_day = snapshot["selected_day"]
				st.session_state.undo_snapshot = None
				st.toast("Đã hoàn tác.")
				st.rerun()
		with close_col:
			if st.button("✕", key="dismiss_undo_btn", help="Đóng thông báo"):
				st.session_state.undo_snapshot = None
				st.rerun()


def _render_itinerary_header(itinerary: Itinerary, request: TripRequest) -> None:
	with st.container(key="trip_header"):
		head_col, ics_col, btn_col = st.columns([2.0, 1.45, 1.2], vertical_alignment="center")
		with head_col:
			st.markdown(f"#### {request.destination} · {request.num_days} ngày")
		with ics_col:
			st.download_button(
				label="Tải lịch trình (.ics)",
				help="Tải file .ics để thêm vào Google/Apple Calendar",
				data=generate_ics_content(itinerary, destination=request.destination),
				file_name="travel_itinerary.ics",
				mime="text/calendar",
				use_container_width=True,
			)
		with btn_col:
			if st.button("Chuyến mới", key="new_trip_btn", help="Lập một chuyến đi mới", use_container_width=True):
				reset_current_trip()
				st.rerun()
		if _cfg().enable_experimental:
			_render_google_calendar_button(itinerary, request)
	trip_id = st.session_state.trip_id
	if trip_id:
		with st.expander("Link trip (bấm biểu tượng copy để sao chép)", expanded=False):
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
					parts.append(f"★ {h['rating']}")
				if h.get("price_per_night"):
					parts.append(f"{h['price_per_night']}/đêm")
				st.write(" · ".join(parts))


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
	st.session_state.selected_day_seq = int(st.session_state.get("selected_day_seq", 0)) + 1
	st.session_state.generation_error = None
	st.session_state.trip_save_warning = False
	st.session_state.chat_open = False
	st.session_state.chat_unread = False
	_clear_board_transient_state()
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
		"<div class='start-sub'>Chọn nhanh gợi ý, mở trợ lý ở góc trái dưới hoặc điền form bên dưới.</div>",
		unsafe_allow_html=True,
	)
	c1, c2, c3 = st.columns(3)
	if c1.button("Đà Lạt 3 ngày", use_container_width=True):
		st.session_state.pending_chat_text = "Đà Lạt 3 ngày"
		st.session_state.chat_open = True
		st.session_state.chat_unread = False
		st.rerun()
	if c2.button("Hội An 2 ngày", use_container_width=True):
		st.session_state.pending_chat_text = "Hội An 2 ngày"
		st.session_state.chat_open = True
		st.session_state.chat_unread = False
		st.rerun()
	if c3.button("Tải lịch tour", use_container_width=True):
		st.session_state.show_tour_hint = True
		st.session_state.chat_open = True
		st.session_state.chat_unread = False
		st.rerun()

	if st.session_state.get("show_tour_hint"):
		st.info("Bấm biểu tượng đính kèm trong khung chat (nút Trợ lý ở góc trái dưới) để gửi ảnh lịch tour (png/jpg/webp ≤ 5 MB) hoặc dán trực tiếp lịch tour bằng chữ.")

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
		"<div class='hero'><h1>Đi đây đi đó</h1>"
		"<p>Lịch trình từng ngày, bản đồ lộ trình và trợ lý chuyến đi.</p></div>",
		unsafe_allow_html=True,
	)
	initialize_session_state()
	if "chat_unread" not in st.session_state:
		st.session_state.chat_unread = False
	if "selected_day_seq" not in st.session_state:
		st.session_state.selected_day_seq = 0
	if "board_place_detail" not in st.session_state:
		st.session_state.board_place_detail = None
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
	has_trip = bool(itinerary and trip and itinerary.days)
	if "chat_open" not in st.session_state:
		st.session_state.chat_open = not has_trip

	chat_open: bool = bool(st.session_state.chat_open)
	chat_unread: bool = bool(st.session_state.get("chat_unread", False))
	state_css = _chat_state_css(chat_open, chat_unread, has_trip=has_trip)
	if state_css:
		st.markdown(state_css, unsafe_allow_html=True)

	layout = st.container(key="main_layout")
	if has_trip:
		with layout:
			_render_itinerary_header(itinerary, trip)
			day_numbers = [day.day_number for day in itinerary.days]
			day_options = ["all", *day_numbers]
			if st.session_state.get("selected_day") not in day_options:
				st.session_state.selected_day = day_numbers[0]
			selected_day_val = st.session_state.selected_day
			_render_undo_banner(st.session_state.trip_id, _trip_store())
			catalog = _get_destination_catalog(trip.destination, _places_store())
			search_result = st.session_state.get("board_search_result")
			board_event = render_trip_board(
				itinerary,
				trip.destination,
				selected_day_val,
				start_date=trip.start_date,
				catalog=catalog,
				search_result=search_result,
				transport=trip.transport,
				trip_key=str(st.session_state.trip_id or ""),
				selected_day_seq=int(st.session_state.get("selected_day_seq", 0)),
				place_detail=st.session_state.get("board_place_detail"),
			)
			if board_event is not None:
				should_rerun = handle_board_event(
					board_event,
					itinerary,
					trip,
					catalog=catalog,
					search_result=search_result,
					run_settings=run_settings,
					routing_factory=routing_factory,
					trip_id=st.session_state.trip_id,
					trip_store=_trip_store(),
					places_store=_places_store(),
				)
				if should_rerun:
					st.rerun()
	else:
		with layout:
			with st.container(key="start_shell"):
				_render_start_screen(run_settings, trial_email, global_only)

	# Floating chat panel (always mounted so draft input & CSS transitions stay intact).
	with st.container(key="chat_panel"):
		render_chat(
			itinerary if has_trip else None,
			trip if has_trip else None,
			st.session_state.trip_id,
			_trip_store(),
			routing_factory,
			on_close=_close_chat,
		)
		chat_slot = st.container(key="chat_input_slot")

	with st.container(key="chat_toggle"):
		st.button(
			"✕" if chat_open else "Trợ lý",
			key="chat_toggle_btn",
			help="Đóng trợ lý" if chat_open else "Mở trợ lý",
			on_click=_toggle_chat,
		)

	pending_text = st.session_state.pop("pending_chat_text", None)
	pending_place = st.session_state.pop("pending_chat_place", None)
	if pending_text:
		_handle_chat_submission(
			pending_text,
			None,
			run_settings,
			trial_email,
			resolved_place=pending_place,
		)

	# Inside a container the chat box sits at the panel bottom, not pinned to the page.
	chat_value = chat_slot.chat_input(
		"Hỏi quán, gửi ảnh lịch tour, gõ “bỏ Hồ Mây ngày 1” hoặc “Đà Lạt 3 ngày”…",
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
