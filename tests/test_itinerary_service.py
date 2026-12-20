from datetime import date

from icalendar import Calendar

from travel_agent.services.calendar_service import generate_ics_content
from travel_agent.services.itinerary_service import parse_itinerary_text


def test_parse_splits_location_and_strips_source_link():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Hà Nội
08:00 Tham quan Văn Miếu | Văn Miếu - Quốc Tử Giám [Nguồn](https://vietnam.travel/hn)
10:00 Dạo quanh Hồ Gươm
"""
	)
	activities = itinerary.days[0].activities

	assert activities[0].title == "Tham quan Văn Miếu"
	assert activities[0].location == "Văn Miếu - Quốc Tử Giám"
	assert activities[1].title == "Dạo quanh Hồ Gươm"
	assert activities[1].location == "Dạo quanh Hồ Gươm"


def test_parse_detects_meals_and_excludes_coffee():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Đà Lạt
07:30 Ăn sáng bánh căn | Bánh căn Lệ
09:00 Cà phê sáng ngắm đồi | Tiệm cà phê Túi Mơ To
12:00 ăn trưa cơm niêu | Cơm niêu Như Ngọc
18:30 ĂN TỐI lẩu gà lá é | Lẩu gà lá é Tao Ngộ
21:30 Ăn khuya sữa đậu nành | Chợ đêm Đà Lạt
"""
	)
	flags = [a.is_meal for a in itinerary.days[0].activities]
	assert flags == [True, False, True, True, True]


def test_ics_includes_parsed_location():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Hà Nội
08:00 Tham quan Văn Miếu | Văn Miếu - Quốc Tử Giám
"""
	)
	calendar = Calendar.from_ical(generate_ics_content(itinerary, date(2026, 9, 1)))
	events = [c for c in calendar.walk() if c.name == "VEVENT"]

	assert str(events[0].get("location")) == "Văn Miếu - Quốc Tử Giám"


def test_parse_handles_tight_pipe_and_trailing_pipe():
	itinerary = parse_itinerary_text(
		"""### Ngày 1: Hà Nội
08:00 A|B
09:00 Title |
"""
	)
	activities = itinerary.days[0].activities

	assert activities[0].title == "A"
	assert activities[0].location == "B"
	assert activities[1].title == "Title"
	assert activities[1].location == "Title"
	assert "|" not in activities[1].title
