"""Pydeck day map rendering for the right column."""

import pydeck as pdk
import streamlit as st

from travel_agent.models.itinerary import ItineraryDay
from travel_agent.services.maps_search_service import haversine_km

_PRIMARY_RGBA = [31, 111, 92, 235]     # #1f6f5c
_ACCENT_RGBA = [244, 168, 58, 220]     # #f4a83a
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


def build_day_deck(day: ItineraryDay) -> pdk.Deck | None:
	points, path, _ = day_map_data(day)
	if not points:
		return None

	lats = [p["lat"] for p in points]
	lons = [p["lon"] for p in points]
	center_lat = sum(lats) / len(lats)
	center_lon = sum(lons) / len(lons)
	span_km = (
		haversine_km((min(lats), min(lons)), (max(lats), max(lons)))
		if len(points) >= 2
		else 0.0
	)
	zoom = 13 if span_km < 3.0 else 12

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


def render_day_map(day: ItineraryDay) -> None:
	_, _, missing = day_map_data(day)
	deck = build_day_deck(day)
	st.markdown(f"#### 🗺️ Bản đồ ngày {day.day_number}")
	if deck is None:
		st.info("Chưa có tọa độ để vẽ bản đồ cho ngày này.")
	else:
		st.pydeck_chart(deck, width="stretch", height=540)
	if missing > 0:
		st.caption(f"{missing} điểm chưa có tọa độ")
