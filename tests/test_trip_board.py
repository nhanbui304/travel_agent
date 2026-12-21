from datetime import time

from travel_agent.models.itinerary import (
	Itinerary,
	ItineraryActivity,
	ItineraryDay,
	ItineraryOption,
	Leg,
)
from travel_agent.models.place import Place
from travel_agent.services.place_search import PlaceSearchResult
from travel_agent.ui.trip_board import (
	DAY_COLORS,
	MAP_STYLE_URL,
	MAPLIBRE_CSS_SRI,
	MAPLIBRE_CSS_URL,
	MAPLIBRE_JS_SRI,
	MAPLIBRE_JS_URL,
	SEARCH_PIN_COLOR,
	SINGLE_DAY_COLOR,
	TRIP_BOARD_CSS,
	TRIP_BOARD_HTML,
	TRIP_BOARD_JS,
	WEBGL_FALLBACK_TEXT,
	build_trip_board_payload,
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
						place_id="pid-bk",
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
						place_id="pid-bd",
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


def test_trip_board_uses_v2_maplibre_sri_openfreemap_and_search_box():
	payload = build_trip_board_payload(_sample_itinerary(), "Vũng Tàu", "all")

	assert MAPLIBRE_CSS_URL in TRIP_BOARD_HTML
	assert MAPLIBRE_CSS_SRI in TRIP_BOARD_HTML
	assert payload["maplibre_js_url"] == MAPLIBRE_JS_URL
	assert payload["maplibre_js_sri"] == MAPLIBRE_JS_SRI
	assert payload["style_url"] == MAP_STYLE_URL
	assert payload["webgl_fallback_text"] == WEBGL_FALLBACK_TEXT
	assert "basemaps.cartocdn.com" not in TRIP_BOARD_JS
	assert "leaflet" not in TRIP_BOARD_JS.lower()
	assert "AttributionControl" in TRIP_BOARD_JS
	assert "addLayer" not in TRIP_BOARD_JS
	assert "Tìm quán, điểm tham quan…" in TRIP_BOARD_HTML
	assert "max-width: 860px" in TRIP_BOARD_CSS
	assert "height: 640px" in TRIP_BOARD_CSS
	assert "flex-direction: column-reverse;" in TRIP_BOARD_CSS
	assert "height: 45vh;" in TRIP_BOARD_CSS
	assert "overflow-y: visible;" in TRIP_BOARD_CSS
	assert "max-height: none;" in TRIP_BOARD_CSS


def test_trip_board_cards_bidirectional_hooks_and_actions():
	payload = build_trip_board_payload(_sample_itinerary(), "Vũng Tàu", 1)
	list_html = payload["list_html"]

	assert 'loading="lazy"' in list_html
	assert 'referrerpolicy="no-referrer"' in list_html
	assert "https://lh5.googleusercontent.com/p/bk.jpg" in list_html
	assert "tb-placeholder" in list_html
	assert "07:30" in list_html
	assert "Ăn sáng" in list_html
	assert "Quán ăn" in list_html
	assert "Cà phê" in list_html
	assert "★ 4.3 (1.8k)" in list_html
	assert "↓ 10 phút · 4,4 km" in list_html
	assert "chưa có vị trí" in list_html
	assert 'target="_blank" rel="noopener noreferrer"' in list_html
	assert f"background:{SINGLE_DAY_COLOR}" in list_html
	# Activity remove button + option in-card add control (AC7)
	assert 'data-action="remove-activity"' in list_html
	assert "✕ Bỏ" in list_html
	assert 'data-action="add-option"' in list_html
	assert "＋ Thêm vào ngày" in list_html
	# Hover/focus/click linking hooks + search hooks in JS
	for hook in (
		"mouseover",
		"focusin",
		"click",
		"scrollIntoView",
		"panTo",
		"fitBounds",
		"isComfortablyInView",
		"hasWebGL",
		"setTriggerValue",
		"normVi",
	):
		assert hook in TRIP_BOARD_JS
	# Single day view shows only day 1 plus options + legend
	assert "Bạch Dinh" not in list_html
	assert "Gợi ý thêm" in list_html
	assert "Hồ Đá Xanh" in list_html
	assert "cách trung tâm ~35 km" in list_html
	assert "tb-badge-opt" in list_html
	assert "tb-legend" in TRIP_BOARD_HTML


def test_trip_board_all_days_headers_colors_and_warnings():
	payload = build_trip_board_payload(_sample_itinerary(), "Vũng Tàu", "all")
	list_html = payload["list_html"]

	assert "Ngày 1 · Bãi Trước" in list_html
	assert "Ngày 2 · Núi Lớn + Bãi Dứa" in list_html
	assert "Buổi sáng chạy xe khoảng 1 giờ 30 phút" in list_html
	assert DAY_COLORS[0] in list_html
	assert DAY_COLORS[1] in list_html
	assert "Hồ Đá Xanh" in list_html
	assert "Gợi ý thêm" in list_html


def test_trip_board_search_results_panel_and_catalog_payload():
	it = _sample_itinerary()
	catalog = [
		Place(
			place_id="pid-bk",
			name="Bánh Khọt Gốc Vú Sữa",
			category="food",
			city="Vũng Tàu",
			lat=10.345,
			lon=107.079,
			rating=4.3,
			reviews=1800,
		),
		Place(
			place_id="pid-gh",
			name="Hải Sản Gành Hào",
			category="food",
			city="Vũng Tàu",
			lat=10.355,
			lon=107.064,
			rating=4.6,
			reviews=3200,
			thumbnail="https://example.com/gh.jpg",
		),
	]
	search_res = PlaceSearchResult(query="hải sản", places=catalog)
	payload = build_trip_board_payload(
		it,
		"Vũng Tàu",
		1,
		catalog=catalog,
		search_result=search_res,
	)

	assert len(payload["catalog"]) == 2
	assert payload["catalog"][0]["norm_name"] == "banh khot goc vu sua"
	assert payload["search"] is not None
	sr_html = payload["search"]["results_html"]
	assert "← Lịch trình" in sr_html
	assert "Kết quả tìm" in sr_html
	assert "✓ Đã có trong lịch" in sr_html  # pid-bk is already scheduled
	assert "cách điểm gần nhất ~" in sr_html
	assert "(Ngày 2)" in sr_html or "(Ngày 1)" in sr_html
	assert "＋ Thêm" in sr_html
	assert "Hỏi trợ lý" in sr_html
	assert 'data-action="add-search"' in sr_html
	assert 'data-action="ask-assistant"' in sr_html
	# Search pins are blue numbered dots
	sr_markers = payload["search"]["markers"]
	assert [m["kind"] for m in sr_markers] == ["search", "search"]
	assert [m["label"] for m in sr_markers] == ["1", "2"]
	assert all(m["color"] == SEARCH_PIN_COLOR for m in sr_markers)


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
	search_res = PlaceSearchResult(
		query="<script>q</script>",
		places=[
			Place(
				place_id="p-xss",
				name='<img src=x onerror="alert(2)">',
				category="food",
				city="Vũng Tàu",
				lat=10.34,
				lon=107.08,
				thumbnail="javascript:alert(2)",
			)
		],
	)
	payload = build_trip_board_payload(it, "Vũng Tàu", "all", search_result=search_res)
	list_html = payload["list_html"]
	sr_html = payload["search"]["results_html"]

	assert "</script><script>alert(1)</script>" not in list_html
	assert "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in list_html
	assert "javascript:alert(1)" not in list_html
	assert "data:image/svg+xml" not in list_html
	assert "<img src=x onerror=alert(1)>" not in list_html
	assert "<script>bad</script>" not in list_html
	assert "&lt;script&gt;bad&lt;/script&gt;" in list_html
	assert '<img src=x onerror="alert(2)">' not in sr_html
	assert "javascript:alert(2)" not in sr_html
	assert "<script>q</script>" not in sr_html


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
	payload = build_trip_board_payload(it, "Vũng Tàu", 1)
	list_html = payload["list_html"]

	assert "07:30 Ăn sáng bánh khọt | Bánh Khọt Gốc Vú Sữa" not in list_html
	assert '<div class="tb-place">Bánh Khọt Gốc Vú Sữa</div>' in list_html
	assert '<p class="tb-desc">Gọi tôm hùm nướng</p>' in list_html
	assert '<div class="tb-place">Bạch Dinh</div>' not in list_html
	assert [m["name"] for m in payload["markers"]] == ["Bánh Khọt Gốc Vú Sữa", "Gành Hào"]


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
	payload = build_trip_board_payload(it, "Vũng Tàu", "all")

	assert "Ngày 1 · Bãi Trước và Bạch Dinh" in payload["list_html"]
	assert "Khu A - " not in payload["list_html"]
	assert 'state.getMarkersForDay(state.selectedDay, data).filter(function(m) { return m.kind !== "option"; })' in TRIP_BOARD_JS
	assert "activeMarkers.length > 0 ? activeMarkers : (fallbackFit.length > 0 ? fallbackFit : mountedMarkers)" in TRIP_BOARD_JS
	assert "resizeAndFit();" in TRIP_BOARD_JS
	assert "scheduleResizeAndFit();" in TRIP_BOARD_JS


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
	assert (
		format_day_total(
			[
				ItineraryActivity(1, "A", price_min=40_000, price_max=50_000),
				ItineraryActivity(1, "B", price_min=100_000, price_max=100_000),
			]
		)
		== "~150k/người (ước tính, chưa gồm đi lại, chỗ ở)"
	)
	assert format_day_total([ItineraryActivity(1, "A")]) == ""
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
	list_all = build_trip_board_payload(it, "Vũng Tàu", "all")["list_html"]
	assert '<div class="tb-price">~40–60k/người · ước tính</div>' in list_all
	assert '<div class="tb-price">Vé ~300k · ước tính</div>' in list_all
	assert '<div class="tb-price">Miễn phí</div>' in list_all
	assert '<div class="tb-price">~80–120k/người · ước tính</div>' in list_all
	assert list_all.count("~450k/người (ước tính, chưa gồm đi lại, chỗ ở)") == 1
	assert list_all.count('class="tb-day-total"') == 1
	opt_section = list_all.split("tb-section-opt", 1)[1].split("</section>", 1)[0]
	assert "tb-price" not in opt_section

	list_d1 = build_trip_board_payload(it, "Vũng Tàu", 1)["list_html"]
	assert "~450k/người (ước tính, chưa gồm đi lại, chỗ ở)" in list_d1
	assert '<div class="tb-price">~40–60k/người · ước tính</div>' in list_d1

	list_d2 = build_trip_board_payload(it, "Vũng Tàu", 2)["list_html"]
	assert 'class="tb-day-total"' not in list_d2
	assert 'class="tb-price"' not in list_d2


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
	list_html = build_trip_board_payload(it, "Vũng Tàu", 1)["list_html"]
	assert '<div class="tb-price">~80–120k/người · ước tính</div>' in list_html
	assert "Vé ~80–120k" not in list_html


def test_format_price_collapses_equal_rounded_bounds_and_promotes_999600():
	from travel_agent.models.itinerary import format_price

	assert format_price(49_800, 50_200, "food") == "~50k/người"
	assert format_price(1_210_000, 1_240_000, "sight") == "Vé ~1,2tr"
	assert format_price(999_600, 999_600, "food") == "~1tr/người"
	assert format_price(999_600, 1_000_000, "sight") == "Vé ~1tr"
	assert format_price(800_000, 999_600, "food") == "~800k–1tr/người"


def test_trip_board_tabs_motion_svg_and_no_decorative_emojis():
	from travel_agent.models.chat_schemas import TripEditOp
	from travel_agent.models.itinerary import RouteSuggestion
	from travel_agent.services.trip_edits import format_op_label
	from travel_agent.ui.forms import PACE_OPTIONS, TRANSPORT_OPTIONS
	from travel_agent.ui.streamlit_app import STEP_LABELS

	it = _sample_itinerary()
	it.days[0].suggestion = RouteSuggestion(order=[1, 0], saved_minutes=15)
	payload = build_trip_board_payload(
		it,
		"Vũng Tàu",
		1,
		transport="motorbike",
		trip_key="trip-123",
		selected_day_seq=3,
	)

	# AC2: day tabs payload with per-day all/single HTML and single-day actions inside single_html.
	assert payload["day_options"] == ["all", 1, 2]
	assert payload["trip_key"] == "trip-123"
	assert payload["selected_day_seq"] == 3
	assert len(payload["days"]) == 2
	d1_single = payload["days"][0]["single_html"]
	assert "Ngày 1 · Bãi Trước" in d1_single
	assert "Mở lộ trình ngày 1 trên Google Maps" in d1_single
	assert "Đổi thứ tự này tiết kiệm ~15 phút" in d1_single
	assert 'data-action="apply-route-suggestion"' in d1_single
	assert "Buổi sáng chạy xe khoảng 1 giờ 30 phút" in payload["days"][1]["all_html"]
	assert "Buổi sáng chạy xe khoảng 1 giờ 30 phút" in payload["days"][1]["single_html"]
	assert "Ngày 2 · Núi Lớn + Bãi Dứa" in payload["days"][1]["single_html"]

	# Lead check + review-1 assertions: no all-caps detail labels, list bottom padding,
	# dynamic reduced motion, client-side accordion close on day switch, day: listSig prefix,
	# cancel/visibility before empty-day early return, identity check, map.resize before animate.
	assert "text-transform: uppercase" not in TRIP_BOARD_CSS
	assert "padding-bottom: 72px;" in TRIP_BOARD_CSS
	assert "prefersReducedMotion()" in TRIP_BOARD_JS
	assert "collapseAccordion(false)" in TRIP_BOARD_JS
	assert 'state.lastListSig = "day:" + String(target) + ":" + shortHash(nextHtml);' in TRIP_BOARD_JS
	assert "matchesOpenIdentity" in TRIP_BOARD_JS
	assert "updateReviewClampButtons" in TRIP_BOARD_JS
	assert "maxTileCacheSize: 200" in TRIP_BOARD_JS
	assert "state.map.resize();" in TRIP_BOARD_JS
	cancel_pos = TRIP_BOARD_JS.index("state.cancelMapAnim();", TRIP_BOARD_JS.index("state.runGtaDayTransition"))
	early_ret_pos = TRIP_BOARD_JS.index("if (!state.map || !targetList.length) return;", TRIP_BOARD_JS.index("state.runGtaDayTransition"))
	assert cancel_pos < early_ret_pos

	# AC1: map zoom control moved top-right so bottom-left launcher doesn't overlap it on mobile.
	assert 'NavigationControl({ showCompass: false }), "top-right"' in TRIP_BOARD_JS

	# AC3 + AC4: GTA switch transition, cancellation, reduced motion, tab indicator, list cross-fade.
	for marker in (
		"runGtaDayTransition",
		"easeInOutCubic",
		"650",
		"800",
		"900",
		"1700",
		"400",
		"flyTo",
		"pitch: 0",
		"cancelMapAnim",
		"animGen",
		"prefers-reduced-motion: reduce",
		"fitListInstant",
		"is-leaving",
		"is-entering",
		"is-entered",
		"tb-tab-indicator",
		"scrollTop = 0",
		"tb-accordion",
		"grid-template-rows: 0fr",
		"grid-template-rows: 1fr",
		"openAccordionLoading",
		"collapseAccordion",
		"ensureCardInView",
		"tb-lightbox",
	):
		assert marker in TRIP_BOARD_JS or marker in TRIP_BOARD_CSS or marker in TRIP_BOARD_HTML
	# AC7: inline accordion only, no overlay/drawer.
	for old_drawer in ("tb-detail-drawer", "tb-list-shell", "openDetailLoading"):
		assert old_drawer not in TRIP_BOARD_HTML
		assert old_drawer not in TRIP_BOARD_CSS
		assert old_drawer not in TRIP_BOARD_JS

	# AC5: inline SVG magnifier, no removed decorative emojis anywhere in rendered UI or strings.
	assert "<svg" in TRIP_BOARD_HTML
	removed_emojis = (
		"💬", "🌿", "🚶", "⚡", "🛵", "🚗", "✈️", "🔎", "🛫", "🏨", "📍",
		"🗓️", "🧭", "📷", "🗺️", "💡", "🧳", "📅", "🔗", "🔍", "⚠️", "⭐",
		"↪", "↻", "⇄", "⟳", "🆕", "📎",
	)
	haystacks = [
		TRIP_BOARD_HTML,
		TRIP_BOARD_JS,
		payload["list_html"],
		payload["days"][0]["all_html"],
		payload["days"][0]["single_html"],
		payload["days"][1]["all_html"],
		payload["days"][1]["single_html"],
		*PACE_OPTIONS.values(),
		*TRANSPORT_OPTIONS.values(),
		*STEP_LABELS.values(),
		format_op_label(TripEditOp(op="remove", day=1, place_name="A")),
		format_op_label(TripEditOp(op="move", day=1, place_name="A", to_day=2, time="09:00")),
		format_op_label(TripEditOp(op="retime", day=1, place_name="A", time="09:30")),
		format_op_label(TripEditOp(op="replace", day=1, place_name="A", query="B")),
		format_op_label(TripEditOp(op="add", day=1, query="C", time="10:00")),
		format_op_label(TripEditOp(op="replan_day", day=2, instruction="nhẹ nhàng")),
	]
	for text in haystacks:
		for emoji in removed_emojis:
			assert emoji not in text, f"Unexpected decorative icon {emoji!r} in {text!r}"

	# Word-led preview lines (also no leading − or ＋).
	assert format_op_label(TripEditOp(op="remove", day=1, place_name="Hồ Mây")) == "Bỏ Hồ Mây (ngày 1)"
	assert format_op_label(TripEditOp(op="move", day=1, place_name="Hồ Mây", to_day=2)) == "Dời Hồ Mây (ngày 1) sang ngày 2"
	assert format_op_label(TripEditOp(op="retime", day=1, place_name="Hồ Mây", time="09:30")).startswith("Đổi giờ Hồ Mây ngày 1:")
	assert format_op_label(TripEditOp(op="add", day=2, query="Quán C")) == "Thêm Quán C (ngày 2)"
	assert format_op_label(TripEditOp(op="replan_day", day=2)) == "Làm lại ngày 2"

