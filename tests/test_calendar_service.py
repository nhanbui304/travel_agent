from datetime import date

from icalendar import Calendar

from travel_agent.services.calendar_service import generate_ics_content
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
