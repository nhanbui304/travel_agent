"""Pydeck day map rendering for the right column."""

import math

import pydeck as pdk
import streamlit as st

from travel_agent.models.itinerary import ItineraryDay
from travel_agent.services.routing_service import RoutingService

_PRIMARY_RGBA = [31, 111, 92, 235]     # #1f6f5c
_ACCENT_RGBA = [227, 145, 43, 235]     # #e3912b
_WHITE_RGBA = [255, 255, 255, 255]


def day_map_data(day: ItineraryDay) -> tuple[list[dict], list[list[float]], int]:
	points: list[dict] = []
	path: list[list[float]] = []
	missing = 0
	for idx, activity in enumerate(day.activities):
		if activity.lat is None or activity.lon is None:
			missing += 1
			continue
		lon = float(activity.lon)
		lat = float(activity.lat)
		points.append({"n": idx + 1, "name": activity.title, "lon": lon, "lat": lat})
		path.append([lon, lat])
	return points, path, missing


def fit_zoom(
	lats: list[float],
	lons: list[float],
	width_px: int = 420,
	height_px: int = 460,
	padding: float = 1.9,
) -> float:
	"""Web-mercator zoom that keeps every pin inside a width x height map, with margin."""
	lat_span = (max(lats) - min(lats)) * padding
	lon_span = (max(lons) - min(lons)) * padding
	if lat_span <= 0 and lon_span <= 0:
		return 14.0
	mid_lat = math.radians((max(lats) + min(lats)) / 2)
	# Latitude degrees are stretched by 1/cos(lat) in web mercator.
	lat_span_merc = lat_span / max(math.cos(mid_lat), 0.2)
	zooms = []
	if lon_span > 0:
		zooms.append(math.log2(width_px * 360 / (256 * lon_span)))
	if lat_span_merc > 0:
		zooms.append(math.log2(height_px * 360 / (256 * lat_span_merc)))
	return round(max(3.0, min(15.0, min(zooms))), 2)


def build_day_deck(day: ItineraryDay, road_path: list[list[float]] | None = None) -> pdk.Deck | None:
	points, path, _ = day_map_data(day)
	if road_path and len(road_path) >= 2:
		# Draw the real road route; the straight pin-to-pin path is only a fallback.
		path = road_path
	if not points:
		return None

	lats = [p["lat"] for p in points]
	lons = [p["lon"] for p in points]
	# Center on the bounding box (not the mean) so outlying pins stay in view.
	center_lat = (min(lats) + max(lats)) / 2
	center_lon = (min(lons) + max(lons)) / 2
	zoom = fit_zoom(lats, lons)

	path_data = [{"path": path}] if len(path) >= 2 else []
	text_data = [{**p, "label": str(p["n"])} for p in points]

	layers = [
		pdk.Layer(
			"PathLayer",
			data=path_data,
			get_path="path",
			get_color=_ACCENT_RGBA,
			width_min_pixels=4,
			get_width=24,
			joint_rounded=True,
			cap_rounded=True,
		),
		pdk.Layer(
			"ScatterplotLayer",
			data=points,
			get_position="[lon, lat]",
			get_fill_color=_PRIMARY_RGBA,
			get_line_color=_WHITE_RGBA,
			stroked=True,
			line_width_min_pixels=2,
			get_radius=120,
			radius_min_pixels=13,
			radius_max_pixels=22,
			pickable=True,
		),
		pdk.Layer(
			"TextLayer",
			data=text_data,
			get_position="[lon, lat]",
			get_text="label",
			get_color=_WHITE_RGBA,
			get_size=13,
			size_units="'pixels'",
			get_alignment_baseline="'center'",
			get_text_anchor="'middle'",
		),
	]

	view_state = pdk.ViewState(
		latitude=center_lat,
		longitude=center_lon,
		zoom=zoom,
		pitch=0,
	)
	return pdk.Deck(
		layers=layers,
		initial_view_state=view_state,
		map_style="light",
		tooltip={"text": "{n}. {name}"},
	)


class _RoadPathUnavailable(RuntimeError):
	"""Raised so st.cache_data skips caching transient ORS failures."""


@st.cache_data(ttl=24 * 3600, show_spinner=False, max_entries=500)
def _road_path(
	coords: tuple[tuple[float, float], ...], transport: str, _api_key: str
) -> list[list[float]]:
	# Cached per pin sequence + transport, so reruns and day switches cost no ORS call.
	# Raise on failure so None is never cached for 24h; render_day_map catches and falls back.
	path = RoutingService(_api_key).directions(list(coords), transport)
	if not path or len(path) < 2:
		raise _RoadPathUnavailable("No road path returned")
	return path


def render_day_map(
	day: ItineraryDay,
	transport: str = "motorbike",
	ors_api_key: str = "",
	show_title: bool = True,
) -> None:
	points, _, missing = day_map_data(day)
	road_path = None
	if ors_api_key and len(points) >= 2:
		try:
			road_path = _road_path(
				tuple((p["lat"], p["lon"]) for p in points), transport, ors_api_key
			)
		except Exception:
			road_path = None
	deck = build_day_deck(day, road_path)
	if show_title:
		st.markdown(f"#### 🗺️ Bản đồ ngày {day.day_number}")
	if deck is None:
		st.info("Chưa có tọa độ để vẽ bản đồ cho ngày này.")
	else:
		with st.container(key="map_frame"):
			st.pydeck_chart(deck, width="stretch", height=540)
	if missing > 0:
		st.caption(f"{missing} điểm chưa có tọa độ")
