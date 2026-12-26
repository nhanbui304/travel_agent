from datetime import date, datetime, time

from icalendar import Calendar

from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.services.calendar_service import generate_ics_content, google_calendar, time_zone
from travel_agent.services.itinerary_service import (
	needs_itinerary_cleanup,
	parse_itinerary_text,
)


def test_timed_activities_become_separate_events():
	text = """Day 1: Arrival and Exploration
- 10:00 AM: Visit Ho Chi Minh Mausoleum
- 12:30 PM: Enjoy lunch near the mausoleum
- 2:00 PM: Explore One Pillar Pagoda
"""

	itinerary = parse_itinerary_text(text)
	content = generate_ics_content(itinerary, date(2026, 9, 11))
	calendar = Calendar.from_ical(content)
	events = [component for component in calendar.walk() if component.name == "VEVENT"]

	assert len(events) == 3
	assert events[0].get("summary") == "Visit Ho Chi Minh Mausoleum"
	assert events[0].get("dtstart").dt.hour == 10
	assert events[0].get("dtend").dt.hour == 12


def test_parser_accepts_markdown_headings_and_unbulleted_timed_lines():
	text = """### Day 1: Exploring Hanoi's Old Quarter[](http://localhost:8501/#day-1)

08:00 AM Start with breakfast at Cafe Pho Co ([https://example.com/cafe](https://example.com/cafe))
09:30 AM Visit Dong Xuan Market ([https://example.com/market](https://example.com/market))
12:00 PM Enjoy lunch at a local restaurant
"""

	itinerary = parse_itinerary_text(text)

	assert len(itinerary.days) == 1
	assert len(itinerary.days[0].activities) == 3
	assert itinerary.days[0].activities[0].title.startswith("Start with breakfast")
	assert itinerary.days[0].activities[0].start_time.hour == 8


def test_parser_accepts_day_heading_without_title_separator():
	itinerary = parse_itinerary_text(
		"""### Ngày 1
08:00 SA Tham quan Hồ Gươm
"""
	)

	assert len(itinerary.days) == 1
	assert itinerary.days[0].day_number == 1
	assert itinerary.days[0].activities[0].title == "Tham quan Hồ Gươm"


def test_parser_accepts_vietnamese_day_and_time_markers():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Khám phá Nha Trang
08:00 SA Ăn sáng tại chợ địa phương
02:00 CH Tham quan Tháp Bà Ponagar
"""
	)

	assert len(itinerary.days) == 1
	assert itinerary.days[0].activities[0].start_time.hour == 8
	assert itinerary.days[0].activities[1].start_time.hour == 14


def test_parser_keeps_activity_when_llm_returns_invalid_time():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Khám phá
25:00 CH Hoạt động có giờ không hợp lệ
"""
	)

	assert len(itinerary.days[0].activities) == 1
	assert itinerary.days[0].activities[0].start_time is None


def test_parser_uses_corrected_activity_and_removes_meta_notes():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Khám phá Hà Nội
11:00 AM Tham quan chùa Linh Mụ (đúng là Huế – lỗi!) → Sửa lại: 11:00 SA Tham quan Bảo tàng Hồ Chí Minh (cần kiểm tra giờ mở cửa)
"""
	)

	activity = itinerary.days[0].activities[0]
	assert activity.title == "Tham quan Bảo tàng Hồ Chí Minh"
	assert activity.start_time.hour == 11


def test_parser_ignores_source_and_note_lines():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Khám phá
08:00 SA Tham quan Hồ Gươm
URL:** [Hồ Gươm](https://example.com/ho-guom)
Lưu ý: Kiểm tra giờ mở cửa
10:00 SA Tham quan Phố cổ
"""
	)

	assert [activity.title for activity in itinerary.days[0].activities] == [
		"Tham quan Hồ Gươm",
		"Tham quan Phố cổ",
	]


def test_cleanup_detector_catches_mixed_language_and_malformed_times():
	assert needs_itinerary_cleanup("13:30 SA Đoán仔 Quan Âm Pagoda") is True
	assert needs_itinerary_cleanup("15:00 SA Mua quà souvenirs") is True
	assert needs_itinerary_cleanup("08:00 SA Tham quan Hồ Gươm") is False


def test_parser_reads_24h_times_and_strips_source_links():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Đà Lạt
05:00 Săn mây đồi chè Cầu Đất
13:30 Thăm Quảng trường Lâm Viên [Nguồn](https://vietnam.travel/dalat)
18h00 Ăn lẩu gà lá é
"""
	)
	activities = itinerary.days[0].activities
	assert [a.start_time.strftime("%H:%M") for a in activities] == ["05:00", "13:30", "18:00"]
	assert activities[1].title == "Thăm Quảng trường Lâm Viên"


def test_ch_prefix_inside_a_word_is_not_read_as_afternoon():
	itinerary = parse_itinerary_text("### Ngày 1: Đà Lạt\n07:00 CHĂM THƯỞNG THỨC bánh mì xíu mại\n")
	assert itinerary.days[0].activities[0].start_time.strftime("%H:%M") == "07:00"


def test_ics_includes_location_maps_link_and_geo():
	from urllib.parse import parse_qs, urlparse
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay

	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				day_number=1,
				title="Vũng Tàu",
				activities=[
					ItineraryActivity(
						day_number=1,
						title="Tham quan Bạch Dinh",
						description="08:00 Tham quan Bạch Dinh",
						start_time=itinerary_time(8, 0),
						location="Bạch Dinh",
						lat=10.3481,
						lon=107.0715,
					),
					ItineraryActivity(
						day_number=1,
						title="Ăn trưa Hải sản",
						description="12:00 Ăn trưa",
						start_time=itinerary_time(12, 0),
						location="Quán Gành Hào",
					),
				],
			)
		],
	)
	content = generate_ics_content(it, date(2026, 12, 20), destination="Vũng Tàu")
	cal = Calendar.from_ical(content)
	events = [c for c in cal.walk() if c.name == "VEVENT"]
	assert len(events) == 2

	ev_with_coords = events[0]
	assert str(ev_with_coords.get("location")) == "Bạch Dinh, Vũng Tàu"
	desc_0 = str(ev_with_coords.get("description"))
	assert desc_0.endswith("https://www.google.com/maps/search/?api=1&query=10.3481,107.0715")
	geo = ev_with_coords.get("geo")
	assert geo is not None
	assert abs(geo.latitude - 10.3481) < 1e-6
	assert abs(geo.longitude - 107.0715) < 1e-6

	ev_without_coords = events[1]
	assert str(ev_without_coords.get("location")) == "Quán Gành Hào, Vũng Tàu"
	desc_1 = str(ev_without_coords.get("description"))
	last_line = desc_1.splitlines()[-1]
	parsed = urlparse(last_line)
	assert parsed.netloc == "www.google.com"
	assert parse_qs(parsed.query)["query"] == ["Quán Gành Hào, Vũng Tàu"]
	assert ev_without_coords.get("geo") is None


def itinerary_time(h: int, m: int):
	from datetime import time

	return time(h, m)


def test_ics_includes_estimated_price_line_only_when_known():
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay

	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				day_number=1,
				title="Vũng Tàu",
				activities=[
					ItineraryActivity(
						day_number=1,
						title="Ăn sáng bánh khọt",
						description="07:30 Ăn sáng bánh khọt",
						start_time=itinerary_time(7, 30),
						location="Bánh Khọt Gốc Vú Sữa",
						is_meal=True,
						category="food",
						price_min=40_000,
						price_max=60_000,
					),
					ItineraryActivity(
						day_number=1,
						title="Bạch Dinh",
						description="09:00 Bạch Dinh",
						start_time=itinerary_time(9, 0),
						location="Bạch Dinh",
						category="sight",
						price_min=15_000,
						price_max=15_000,
					),
					ItineraryActivity(
						day_number=1,
						title="Bãi Sau",
						description="15:00 Bãi Sau",
						start_time=itinerary_time(15, 0),
						location="Bãi Sau",
						category="sight",
						price_min=0,
						price_max=0,
					),
					ItineraryActivity(
						day_number=1,
						title="Quán chưa rõ giá",
						description="18:30 Quán chưa rõ giá",
						start_time=itinerary_time(18, 30),
						location="Quán X",
						is_meal=True,
						category="food",
					),
				],
			)
		],
	)
	content = generate_ics_content(it, date(2026, 12, 20), destination="Vũng Tàu")
	cal = Calendar.from_ical(content)
	events = [c for c in cal.walk() if c.name == "VEVENT"]
	descs = [str(ev.get("description")) for ev in events]

	assert "Giá ước tính: ~40–60k/người" in descs[0].splitlines()
	assert "Giá ước tính: Vé ~15k" in descs[1].splitlines()
	assert "Giá ước tính: Miễn phí" in descs[2].splitlines()
	assert "Giá ước tính:" not in descs[3]


def test_ics_uses_the_real_end_note_and_keeps_stops_without_a_time():
	day = ItineraryDay(1, "", [
		ItineraryActivity(1, "Hải đăng", start_time=time(8), end_time=time(9), note="Mang nước", id="a"),
		ItineraryActivity(1, "Bãi Sau", start_time=time(11), id="b"),
		ItineraryActivity(1, "Mua quà", id="c"),
	])
	calendar = Calendar.from_ical(generate_ics_content(Itinerary(days=[day]), date(2027, 1, 1), "Vũng Tàu"))
	events = {str(event["summary"]): event for event in calendar.walk("VEVENT")}
	assert events["Hải đăng"]["dtend"].dt == datetime(2027, 1, 1, 9)
	assert "Mang nước" in events["Hải đăng"]["description"]
	assert events["Ngày 1: Mua quà"]["dtstart"].dt == date(2027, 1, 1)
	assert len({str(event["uid"]) for event in events.values()}) == 3


def test_calendar_shows_prices_in_the_money_of_the_trip():
	day = ItineraryDay(1, activities=[ItineraryActivity(1, "Chicken rice", start_time=time(12, 0), is_meal=True, price_min=5, price_max=8)])
	content = generate_ics_content(Itinerary(days=[day]), date(2027, 1, 1), "Singapore", "SGD")
	event = next(part for part in Calendar.from_ical(content).walk("VEVENT"))
	assert "~5–8 SGD/người" in str(event["description"])


def test_google_gets_the_same_events_with_the_same_marks_each_time():
	day = ItineraryDay(1, "Bãi Sau", [
		ItineraryActivity(1, "Hải đăng", start_time=time(8), end_time=time(9), id="a"),
		ItineraryActivity(1, "Mua quà", id="c"),
	])
	trip = Itinerary(days=[day])
	made = google_calendar(trip, date(2027, 1, 1), "Vũng Tàu", "VND", "VN")
	assert made["name"] == "Vũng Tàu 01/01/2027"
	whole_day, stop = made["events"]
	assert (whole_day["start"], whole_day["end"]) == ({"date": "2027-01-01"}, {"date": "2027-01-02"})
	assert stop["end"] == {"dateTime": "2027-01-01T09:00:00", "timeZone": "Asia/Ho_Chi_Minh"}
	assert made == google_calendar(trip, date(2027, 1, 1), "Vũng Tàu", "VND", "VN")
	file = Calendar.from_ical(generate_ics_content(trip, date(2027, 1, 1), "Vũng Tàu"))
	marks = [event["extendedProperties"]["private"]["didaydido"] for event in made["events"]]
	assert marks == [str(event["uid"]) for event in file.walk("VEVENT")]


def test_the_clock_is_that_of_the_place():
	def zone(country, lat=None, lon=None):
		return time_zone(country, Itinerary(days=[ItineraryDay(1, activities=[ItineraryActivity(1, "A", lat=lat, lon=lon)])]))

	assert zone("JP") == "Asia/Tokyo" and zone("??") == "Asia/Ho_Chi_Minh"
	assert zone("ID", -6.2, 106.8) == "Asia/Jakarta" and zone("ID", -8.7, 115.2) == "Asia/Makassar"
	assert zone("US") == "America/New_York" and zone("US", 34.05, -118.2) == "America/Los_Angeles"
	assert zone("US", 41.9, -87.6) == "America/Chicago" and zone("US", 33.4, -112.1) == "America/Phoenix"
	assert zone("AU", -33.9, 151.2) == "Australia/Sydney" and zone("AU", -27.5, 153.0) == "Australia/Brisbane"


def test_every_country_has_a_zone_that_exists():
	from zoneinfo import ZoneInfo

	from travel_agent.services.calendar_service import _ZONES
	from travel_agent.services.countries import COUNTRIES

	assert set(COUNTRIES) - set(_ZONES) == {"ID", "AU", "US"}
	assert all(ZoneInfo(zone) for zone in _ZONES.values())
