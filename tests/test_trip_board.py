from datetime import time

from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	ItineraryOption,
	Leg,
)
from travel_agent.ui.trip_board import (
	DAY_COLORS,
	MAP_STYLE_URL,
	MAPLIBRE_CSS_SRI,
	MAPLIBRE_CSS_URL,
	MAPLIBRE_JS_SRI,
	MAPLIBRE_JS_URL,
	SINGLE_DAY_COLOR,
	WEBGL_FALLBACK_TEXT,
	build_trip_board_html,
)


def _sample_itinerary() -> Itinerary:
	return Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Bãi Trước",
				activities=[
					ItineraryActivity(
						day_number=1,
						title="Ăn sáng Bánh Khọt",
						description="07:30 Ăn sáng bánh khọt giòn",
						start_time=time(7, 30),
						location="Bánh Khọt Gốc Vú Sữa",
						is_meal=True,
						lat=10.345,
						lon=107.079,
						rating=4.3,
						reviews=1800,
						thumbnail="https://lh5.googleusercontent.com/p/bk.jpg",
						category="food",
					),
					ItineraryActivity(
						day_number=1,
						title="Chưa có tọa độ",
						description="Ghé quán nhỏ ven đường",
						start_time=time(9, 30),
						category="cafe",
					),
				],
				legs=[Leg(minutes=10, km=4.4)],
			),
			ItineraryDay(
				day_number=2,
				title="Núi Lớn + Bãi Dứa",
				activities=[
					ItineraryActivity(
						day_number=2,
						title="Bạch Dinh",
						description="08:30 Ngắm cảnh biển",
						start_time=time(8, 30),
						lat=10.348,
						lon=107.071,
						rating=4.5,
						reviews=950,
						category="sight",
					),
				],
				warnings=["Buổi sáng chạy xe khoảng 1 giờ 30 phút"],
			),
		],
		options=[
			ItineraryOption(
				name="Hồ Đá Xanh",
				place_id="pid-hdx",
				lat=10.52,
				lon=107.18,
				rating=4.4,
				reviews=2100,
				thumbnail="https://lh5.googleusercontent.com/p/hdx.jpg",
				category="sight",
				distance_km=35.2,
			),
		],
	)


def test_trip_board_uses_maplibre_sri_openfreemap_and_no_lines():
	doc = build_trip_board_html(_sample_itinerary(), "Vũng Tàu", "all")

	assert MAPLIBRE_CSS_URL in doc
	assert MAPLIBRE_CSS_SRI in doc
	assert MAPLIBRE_JS_URL in doc
	assert MAPLIBRE_JS_SRI in doc
	assert MAP_STYLE_URL in doc
	assert "basemaps.cartocdn.com" not in doc
	assert "leaflet" not in doc.lower()
	assert "AttributionControl" in doc
	assert "addLayer" not in doc
	assert WEBGL_FALLBACK_TEXT in doc
	assert "max-width: 860px" in doc
	assert "height: 640px" in doc
	assert "height: 360px" in doc


def test_trip_board_cards_and_bidirectional_hooks():
	doc = build_trip_board_html(_sample_itinerary(), "Vũng Tàu", 1)

	assert 'loading="lazy"' in doc
	assert 'referrerpolicy="no-referrer"' in doc
	assert "https://lh5.googleusercontent.com/p/bk.jpg" in doc
	assert "tb-placeholder" in doc
	assert "07:30" in doc
	assert "Ăn sáng" in doc
	assert "Quán ăn" in doc
	assert "Cà phê" in doc
	assert "★ 4.3 (1.8k)" in doc
	assert "↓ 10 phút · 4,4 km" in doc
	assert "chưa có vị trí" in doc
	assert 'target="_blank" rel="noopener noreferrer"' in doc
	assert f"background:{SINGLE_DAY_COLOR}" in doc
	# Hover/focus/click linking hooks
	for hook in ("mouseenter", "focusin", "click", "scrollIntoView", "panTo", "fitBoundsOptions", "isComfortablyInView", "hasWebGL"):
		assert hook in doc
	# Single day view shows only day 1 plus options + legend
	assert "Bạch Dinh" not in doc
	assert "Gợi ý thêm" in doc
	assert "Hồ Đá Xanh" in doc
	assert "cách trung tâm ~35 km" in doc
	assert "tb-badge-opt" in doc
	assert "tb-legend" in doc


def test_trip_board_all_days_headers_colors_and_warnings():
	doc = build_trip_board_html(_sample_itinerary(), "Vũng Tàu", "all")

	assert "Ngày 1 · Bãi Trước" in doc
	assert "Ngày 2 · Núi Lớn + Bãi Dứa" in doc
	assert "Buổi sáng chạy xe khoảng 1 giờ 30 phút" in doc
	assert DAY_COLORS[0] in doc
	assert DAY_COLORS[1] in doc
	assert "Hồ Đá Xanh" in doc
	assert "Gợi ý thêm" in doc


def test_trip_board_escapes_html_script_and_blocks_unsafe_urls():
	it = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="<img src=x onerror=alert(1)>",
				activities=[
					ItineraryActivity(
						day_number=1,
						title="</script><script>alert(1)</script>",
						description='<b>desc "quoted"</b>',
						start_time=time(8, 0),
						lat=10.34,
						lon=107.08,
						thumbnail="javascript:alert(1)",
						category="<svg>",
					),
				],
				warnings=["<script>bad</script>"],
			)
		],
		options=[
			ItineraryOption(
				name="Data URL Opt",
				lat=10.4,
				lon=107.1,
				thumbnail="data:image/svg+xml;base64,PHN2Zz4=",
			)
		],
	)
	doc = build_trip_board_html(it, "Vũng Tàu", "all")

	assert "</script><script>alert(1)</script>" not in doc
	assert "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in doc
	assert "<\\/script><script>alert(1)<\\/script>" in doc
	assert "javascript:alert(1)" not in doc
	assert "data:image/svg+xml" not in doc
	assert "<img src=x onerror=alert(1)>" not in doc
	assert "<script>bad</script>" not in doc
	assert "&lt;script&gt;bad&lt;/script&gt;" in doc


def test_safe_http_url_filters_unsafe_and_relative_urls():
	from travel_agent.ui.trip_board import _safe_http_url

	assert _safe_http_url("https://example.com/a.jpg") == "https://example.com/a.jpg"
	assert _safe_http_url("http://example.com/a.jpg") == "http://example.com/a.jpg"
	for bad in (
		None,
		"",
		"javascript:alert(1)",
		"JAVASCRIPT:alert(1)",
		"data:image/png;base64,abc",
		"vbscript:msgbox(1)",
		"/relative/path.jpg",
		"images/pic.jpg",
		"//evil.example/x.jpg",
		"https://example.com/a\r\nb",
	):
		assert _safe_http_url(bad) is None


def test_card_strips_echoed_time_title_place_and_marker_uses_location():
	import json
	import re

	it = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Bãi Trước",
				activities=[
					ItineraryActivity(
						day_number=1,
						title="Ăn sáng bánh khọt",
						description="07:30 Ăn sáng bánh khọt | Bánh Khọt Gốc Vú Sữa",
						start_time=time(7, 30),
						location="Bánh Khọt Gốc Vú Sữa",
						is_meal=True,
						lat=10.345,
						lon=107.079,
					),
					ItineraryActivity(
						day_number=1,
						title="Ăn trưa hải sản",
						description="12:00 Ăn trưa hải sản | Gành Hào | Gọi tôm hùm nướng",
						start_time=time(12, 0),
						location="Gành Hào",
						is_meal=True,
						lat=10.355,
						lon=107.064,
					),
					ItineraryActivity(
						day_number=1,
						title="Bạch Dinh",
						description="09:00 Bạch Dinh",
						start_time=time(9, 0),
						location="Bạch Dinh",
					),
				],
			)
		]
	)
	doc = build_trip_board_html(it, "Vũng Tàu", 1)

	# Old echoed description stripped cleanly; place shown as subtitle once.
	assert "07:30 Ăn sáng bánh khọt | Bánh Khọt Gốc Vú Sữa" not in doc
	assert '<div class="tb-place">Bánh Khọt Gốc Vú Sữa</div>' in doc
	# Extra note after "|" is preserved without echoing time/title/place.
	assert '<p class="tb-desc">Gọi tôm hùm nướng</p>' in doc
	# When location equals title, subtitle is not repeated.
	assert '<div class="tb-place">Bạch Dinh</div>' not in doc
	# Map hover tooltips use short place name (activity.location), not the long activity title.
	match = re.search(r"var markersData = (\[.*?\]);", doc, re.DOTALL)
	assert match is not None
	markers = json.loads(match.group(1))
	assert [m["name"] for m in markers] == ["Bánh Khọt Gốc Vú Sữa", "Gành Hào"]


def test_trip_board_strips_zone_prefix_for_old_trips_and_fits_day_markers():
	it = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Khu A - Bãi Trước và Bạch Dinh",
				activities=[
					ItineraryActivity(1, "Bạch Dinh", lat=10.348, lon=107.071),
				],
			)
		],
		options=[
			ItineraryOption(name="Hồ Đá Xanh", lat=10.52, lon=107.18, distance_km=28.0),
		],
	)
	doc = build_trip_board_html(it, "Vũng Tàu", "all")

	assert "Ngày 1 · Bãi Trước và Bạch Dinh" in doc
	assert "Khu A - " not in doc
	# Map initial fit prefers day markers over option markers.
	assert 'var dayMarkers = markersData.filter(function(m) { return m.kind !== "option"; });' in doc
	assert "var fitMarkers = dayMarkers.length > 0 ? dayMarkers : markersData;" in doc
