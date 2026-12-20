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


def test_format_price_and_day_total_helpers():
	from travel_agent.models.itinerary import format_day_total, format_price

	assert format_price(0, 0, "food") == "Miễn phí"
	assert format_price(0, 0, "sight") == "Miễn phí"
	assert format_price(50_000, 50_000, "food") == "~50k/người"
	assert format_price(40_000, 60_000, "food") == "~40–60k/người"
	assert format_price(40_000, 60_000, "cafe") == "~40–60k/người"
	assert format_price(40_000, 60_000, "breakfast") == "~40–60k/người"
	assert format_price(150_000, 150_000, "sight") == "Vé ~150k"
	assert format_price(100_000, 150_000, "visit") == "Vé ~100–150k"
	assert format_price(1_200_000, 1_200_000, "sight") == "Vé ~1,2tr"
	assert format_price(1_200_000, 1_500_000, "food") == "~1,2–1,5tr/người"
	assert format_price(800_000, 1_200_000, "food") == "~800k–1,2tr/người"
	assert format_price(1_000_000, 1_000_000, None) == "~1tr"
	assert format_price(50_000, None, "food") == "~50k/người"
	assert format_price(None, 150_000, "sight") == "Vé ~150k"
	assert format_price(None, None, "food") == ""
	assert format_price(-5, -1, "food") == ""
	assert format_price(10_000_001, 20_000_000, "sight") == ""
	assert format_price(60_000, 40_000, "food") == "~40–60k/người"

	# Midpoints: 50k + 200k + 100k + 100k = 450k
	assert (
		format_day_total(
			[
				ItineraryActivity(1, "Sáng", category="food", price_min=40_000, price_max=60_000),
				ItineraryActivity(1, "Trưa", category="food", price_min=150_000, price_max=250_000),
				ItineraryActivity(1, "Vé", category="sight", price_min=100_000, price_max=100_000),
				ItineraryActivity(1, "Tối", category="food", price_min=80_000, price_max=120_000),
				ItineraryActivity(1, "Bãi biển", category="sight", price_min=0, price_max=0),
				ItineraryActivity(1, "Không rõ", category="food"),
			]
		)
		== "~450k/người (ước tính, chưa gồm đi lại, chỗ ở)"
	)
	# Rounds to nearest 10k: 45k + 100k = 145k -> 150k
	assert (
		format_day_total(
			[
				ItineraryActivity(1, "A", price_min=40_000, price_max=50_000),
				ItineraryActivity(1, "B", price_min=100_000, price_max=100_000),
			]
		)
		== "~150k/người (ước tính, chưa gồm đi lại, chỗ ở)"
	)
	# Hidden when no price known
	assert format_day_total([ItineraryActivity(1, "A")]) == ""
	# All free -> Miễn phí
	assert (
		format_day_total([ItineraryActivity(1, "Bãi biển", price_min=0, price_max=0)])
		== "Miễn phí (ước tính, chưa gồm đi lại, chỗ ở)"
	)


def test_trip_board_renders_price_lines_day_totals_and_hides_unknown_and_options():
	it = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Bãi Trước",
				activities=[
					ItineraryActivity(
						1,
						"Ăn sáng Bánh Khọt",
						start_time=time(7, 30),
						is_meal=True,
						category="food",
						price_min=40_000,
						price_max=60_000,
					),
					ItineraryActivity(
						1,
						"Cáp treo",
						start_time=time(9, 0),
						category="sight",
						price_min=300_000,
						price_max=300_000,
					),
					ItineraryActivity(
						1,
						"Bãi Sau",
						start_time=time(15, 0),
						category="sight",
						price_min=0,
						price_max=0,
					),
					ItineraryActivity(
						1,
						"Ăn tối",
						start_time=time(18, 30),
						is_meal=True,
						category="food",
						price_min=80_000,
						price_max=120_000,
					),
				],
			),
			ItineraryDay(
				day_number=2,
				title="Chưa có giá",
				activities=[ItineraryActivity(2, "Dạo phố", category="sight")],
			),
		],
		options=[
			ItineraryOption(name="Hồ Đá Xanh", lat=10.52, lon=107.18, category="sight", distance_km=28.0),
		],
	)
	doc_all = build_trip_board_html(it, "Vũng Tàu", "all")
	assert '<div class="tb-price">~40–60k/người · ước tính</div>' in doc_all
	assert '<div class="tb-price">Vé ~300k · ước tính</div>' in doc_all
	assert '<div class="tb-price">Miễn phí</div>' in doc_all
	assert '<div class="tb-price">~80–120k/người · ước tính</div>' in doc_all
	# Day 1 midpoint sum: 50k + 300k + 0 + 100k = 450k
	assert doc_all.count("~450k/người (ước tính, chưa gồm đi lại, chỗ ở)") == 1
	# Day 2 has no prices: no day total, no price line.
	assert doc_all.count("tb-day-total") == 2  # CSS rule + day 1 element only
	assert doc_all.count('class="tb-day-total"') == 1
	# Options section has no price element.
	opt_section = doc_all.split("tb-section-opt", 1)[1].split("</section>", 1)[0]
	assert "tb-price" not in opt_section

	# Single day view shows day total too (AC5).
	doc_d1 = build_trip_board_html(it, "Vũng Tàu", 1)
	assert "~450k/người (ước tính, chưa gồm đi lại, chỗ ở)" in doc_d1
	assert '<div class="tb-price">~40–60k/người · ước tính</div>' in doc_d1

	# Single day view with no prices hides day total and all price lines.
	doc_d2 = build_trip_board_html(it, "Vũng Tàu", 2)
	assert 'class="tb-day-total"' not in doc_d2
	assert 'class="tb-price"' not in doc_d2


def test_format_day_total_over_10m_not_capped():
	from travel_agent.models.itinerary import format_day_total

	total_text = format_day_total(
		[
			ItineraryActivity(1, "Bữa trưa sang", is_meal=True, category="food", price_min=6_000_000, price_max=6_000_000),
			ItineraryActivity(1, "Bữa tối sang", is_meal=True, category="food", price_min=6_500_000, price_max=6_500_000),
		]
	)
	assert total_text == "~12,5tr/người (ước tính, chưa gồm đi lại, chỗ ở)"


def test_meal_at_sight_venue_shows_per_person_suffix():
	it = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Chợ đêm",
				activities=[
					ItineraryActivity(
						1,
						"Ăn tối chợ đêm",
						start_time=time(19, 0),
						is_meal=True,
						category="sight",
						price_min=80_000,
						price_max=120_000,
					),
				],
			)
		]
	)
	doc = build_trip_board_html(it, "Vũng Tàu", 1)
	assert '<div class="tb-price">~80–120k/người · ước tính</div>' in doc
	assert "Vé ~80–120k" not in doc


def test_format_price_collapses_equal_rounded_bounds_and_promotes_999600():
	from travel_agent.models.itinerary import format_price

	assert format_price(49_800, 50_200, "food") == "~50k/người"
	assert format_price(1_210_000, 1_240_000, "sight") == "Vé ~1,2tr"
	assert format_price(999_600, 999_600, "food") == "~1tr/người"
	assert format_price(999_600, 1_000_000, "sight") == "Vé ~1tr"
	assert format_price(800_000, 999_600, "food") == "~800k–1tr/người"
