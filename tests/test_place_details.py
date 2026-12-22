from travel_agent.services.place_details import (
	PlaceDetailsError,
	SightSummary,
	clear_place_details_cache,
	fetch_place_details,
	parse_place_details_response,
)


FOOD_FIXTURE = {
	"place_results": {
		"place_id": "pid-bk-vs",
		"data_id": "0x3175:0x1111",
		"title": "Bánh Khọt Gốc Vú Sữa",
		"rating": 4.3,
		"reviews": 3240,
		"price": "₫₫",
		"address": "14 Nguyễn Trường Tộ, Phường 2, Vũng Tàu",
		"operating_hours": {
			"monday": "06:30–14:30",
			"tuesday": "06:30–14:30",
		},
		"images": [
			{"thumbnail": "https://img.example.com/bk1.jpg"},
			{"thumbnail": "https://img.example.com/bk2.jpg"},
			{"thumbnail": "https://img.example.com/bk3.jpg"},
			{"thumbnail": "https://img.example.com/bk4.jpg"},
			{"thumbnail": "https://img.example.com/bk5.jpg"},
			{"thumbnail": "javascript:alert(1)"},
		],
		"menu": {
			"link": "https://menu.example.com/banh-khot",
			"highlights": [
				{"title": "Bánh khọt tôm", "price": "50.000đ", "thumbnail": "https://img.example.com/m1.jpg"},
				{"title": "Nước rau má", "price": "15.000đ"},
			],
		},
		"user_reviews": {
			"most_relevant": [
				{
					"username": "Minh Nguyễn",
					"rating": 5,
					"description": "<b>Rất ngon</b> <script>alert(1)</script> " + ("giòn rụm " * 40),
					"date": "2 tuần trước",
				},
				{"username": "Lan Trần", "rating": 4, "description": "Đợi hơi lâu nhưng đáng ăn.", "date": "1 tháng trước"},
				{"username": "An Lê", "rating": 4, "description": "Nước mắm vừa miệng.", "date": "1 tháng trước"},
				{"username": "Hùng Phạm", "rating": 3, "description": "Đông khách cuối tuần.", "date": "2 tháng trước"},
			]
		},
		"link": "https://www.google.com/maps/place/?q=place_id:pid-bk-vs",
	}
}

SIGHT_FIXTURE_MINIMAL = {
	"place_results": {
		"place_id": "pid-bach-dinh",
		"data_id": "0x3175:0x2222",
		"title": "Bạch Dinh",
		"rating": 4.5,
		"reviews": 980,
		"address": "4 Trần Phú, Phường 1, Vũng Tàu",
		"operating_hours": {"monday": "07:00–17:00"},
		"images": [
			{"thumbnail": "https://img.example.com/bd1.jpg"},
			{"thumbnail": "https://img.example.com/bd2.jpg"},
		],
	}
}


class _FakeDetailsMaps:
	def __init__(self, primary=None, reviews=None, photos=None, fail_times=0):
		self.api_key = "fake-serp"
		self.primary = primary
		self.reviews = reviews
		self.photos = photos
		self.fail_times = fail_times
		self.calls = []

	def get_place_details(self, place_id="", *, data_id=""):
		self.calls.append(("details", place_id, data_id))
		if self.fail_times > 0:
			self.fail_times -= 1
			raise RuntimeError("SerpAPI timeout")
		return self.primary

	def get_place_reviews(self, place_id="", *, data_id=""):
		self.calls.append(("reviews", place_id, data_id))
		return self.reviews or {}

	def get_place_photos(self, data_id):
		self.calls.append(("photos", data_id))
		return self.photos or {}


class _ExplodingLLM:
	def run(self, *args, **kwargs):
		raise AssertionError("LLM must not be called for food places")


class _FakeSummaryLLM:
	def __init__(self, text):
		self.text = text
		self.calls = 0

	def run(self, prompt, schema, **kwargs):
		assert schema is SightSummary
		self.calls += 1
		return SightSummary(description=self.text)


def test_parse_food_fixture_without_llm():
	clear_place_details_cache()
	maps = _FakeDetailsMaps(primary=FOOD_FIXTURE)
	details = fetch_place_details(
		"pid-bk-vs",
		category="food",
		destination="Vũng Tàu",
		is_meal=True,
		maps=maps,
		llm=_ExplodingLLM(),
		cache={},
	)

	assert details.name == "Bánh Khọt Gốc Vú Sữa"
	assert details.price_level == "₫₫"
	assert details.description == ""
	assert details.description_auto is False
	assert details.menu_url == "https://menu.example.com/banh-khot"
	assert len(details.menu_highlights) == 2
	assert len(details.reviews) == 3
	assert details.reviews[0].author_first_name == "Minh"
	assert all("javascript:" not in u for u in details.photos)


def test_sight_fallback_engines_auto_summary_and_cache_behavior():
	maps = _FakeDetailsMaps(
		primary=SIGHT_FIXTURE_MINIMAL,
		reviews={
			"reviews": [
				{"user": {"name": "Anh Vũ"}, "rating": 5, "snippet": "Kiến trúc Pháp rất đẹp.", "date": "1 tuần trước"},
				{"user": {"name": "Hoa Đỗ"}, "rating": 4, "snippet": "Gió biển mát.", "date": "3 tuần trước"},
				{"user": {"name": "Nam Bùi"}, "rating": 5, "snippet": "Nên đi sáng sớm.", "date": "1 tháng trước"},
			]
		},
		photos={
			"photos": [
				{"image": "https://img.example.com/bd3.jpg"},
				{"image": "https://img.example.com/bd4.jpg"},
				{"image": "https://img.example.com/bd5.jpg"},
				{"image": "https://img.example.com/bd6.jpg"},
				{"image": "https://img.example.com/bd7.jpg"},
			]
		},
	)
	llm = _FakeSummaryLLM("Bạch Dinh là biệt thự cổ hướng biển nổi tiếng tại Vũng Tàu.")
	cache = {}

	d1 = fetch_place_details(
		"pid-bach-dinh",
		category="sight",
		destination="Vũng Tàu",
		maps=maps,
		llm=llm,
		cache=cache,
	)
	assert d1.description_auto is True
	assert "biệt thự cổ" in d1.description
	assert len(d1.photos) == 6
	assert len(d1.reviews) == 3
	assert [c[0] for c in maps.calls] == ["details", "reviews", "photos"]
	assert llm.calls == 1

	# Second open hits cache immediately without extra Maps or LLM calls.
	d2 = fetch_place_details(
		"pid-bach-dinh",
		category="sight",
		destination="Vũng Tàu",
		maps=maps,
		llm=llm,
		cache=cache,
	)
	assert d2 is d1
	assert len(maps.calls) == 3
	assert llm.calls == 1


def test_place_details_failure_is_not_cached():
	maps = _FakeDetailsMaps(primary=FOOD_FIXTURE, fail_times=1)
	cache = {}

	try:
		fetch_place_details("pid-bk-vs", category="food", destination="Vũng Tàu", maps=maps, cache=cache)
		raise AssertionError("Expected PlaceDetailsError on first failure")
	except PlaceDetailsError:
		pass

	assert "pid-bk-vs" not in cache
	assert len(maps.calls) == 1

	# Retry succeeds and now populates cache.
	ok = fetch_place_details("pid-bk-vs", category="food", destination="Vũng Tàu", maps=maps, cache=cache)
	assert ok.place_id == "pid-bk-vs"
	assert "pid-bk-vs" in cache
	assert len(maps.calls) == 2


def test_parse_place_details_rejects_missing_place_results():
	try:
		parse_place_details_response({"error": "bad"})
		raise AssertionError("Expected PlaceDetailsError")
	except PlaceDetailsError:
		pass


def test_hours_collapsing_and_holiday_note_stripping():
	from travel_agent.services.place_details import format_hours_summary

	all_same = [
		"Thứ Hai: 07:00–20:00 (có thể thay đổi vào ngày lễ)",
		"Thứ Ba: 07:00–20:00",
		"Thứ Tư: 07:00–20:00",
		"Thứ Năm: 07:00–20:00",
		"Thứ Sáu: 07:00–20:00",
		"Thứ Bảy: 07:00–20:00",
		"Chủ Nhật: 07:00–20:00",
	]
	summary, cleaned = format_hours_summary(all_same)
	assert summary == "Mở cửa 07:00–20:00"
	assert len(cleaned) == 7
	assert all("ngày lễ" not in line and "(" not in line for line in cleaned)

	weekend_later = [
		"Thứ Hai: 07:00–20:00",
		"Thứ Ba: 07:00–20:00",
		"Thứ Tư: 07:00–20:00",
		"Thứ Năm: 07:00–20:00",
		"Thứ Sáu: 07:00–20:00",
		"Thứ Bảy: 07:00–21:00 (Lễ có thể thay đổi)",
		"Chủ Nhật: 07:00–21:00",
	]
	summary2, cleaned2 = format_hours_summary(weekend_later)
	assert summary2 == "07:00–20:00, T7–CN đến 21:00"
	assert all("Lễ" not in line for line in cleaned2)


def test_sized_photo_urls_used_for_strip_full_size_for_lightbox():
	from travel_agent.services.place_details import sized_photo_url

	full_google = "https://lh3.googleusercontent.com/p/AF1QipTest=w4032-h3024-k-no"
	no_suffix_google = "https://lh5.googleusercontent.com/p/AF1QipBare"
	other = "https://img.example.com/pic=1.jpg"
	assert sized_photo_url(full_google) == "https://lh3.googleusercontent.com/p/AF1QipTest=w480-h320-k-no"
	assert sized_photo_url(no_suffix_google) == "https://lh5.googleusercontent.com/p/AF1QipBare=w480-h320-k-no"
	assert sized_photo_url(other) == other


def test_menu_parsed_for_non_food_category_and_concurrent_fallback_fetch():
	import threading
	import time as time_mod

	sight_with_menu = {
		"place_results": {
			"place_id": "pid-mixed",
			"data_id": "0x1:0x2",
			"title": "Nhà hàng Bạch Dinh",
			"images": [{"thumbnail": "https://img.example.com/1.jpg"}],
			"menu": {
				"link": "https://menu.example.com/mixed",
				"highlights": [{"title": "Cà phê sữa đá", "price": "35.000đ"}],
			},
		}
	}
	parsed = parse_place_details_response(sight_with_menu, category="sight")
	assert parsed.menu_url == "https://menu.example.com/mixed"
	assert [m.title for m in parsed.menu_highlights] == ["Cà phê sữa đá"]

	# Concurrent execution check: both reviews and photos start before either returns.
	both_started = threading.Barrier(2, timeout=2.0)

	class _ParallelMaps:
		api_key = "k"

		def __init__(self):
			self.calls = []

		def get_place_details(self, place_id="", *, data_id=""):
			self.calls.append("details")
			return sight_with_menu

		def get_place_reviews(self, place_id="", *, data_id=""):
			self.calls.append("reviews")
			both_started.wait()
			time_mod.sleep(0.02)
			return {"reviews": [{"user": {"name": "Minh"}, "rating": 5, "snippet": "Đẹp lắm."}]}

		def get_place_photos(self, data_id):
			self.calls.append("photos")
			both_started.wait()
			time_mod.sleep(0.02)
			return {"photos": [{"image": "https://img.example.com/2.jpg"}]}

	maps = _ParallelMaps()
	details = fetch_place_details("pid-mixed", category="sight", maps=maps, cache={})
	assert len(details.reviews) == 1
	assert len(details.photos) == 2
	assert set(maps.calls) == {"details", "reviews", "photos"}

	# Skips reviews & photos when primary place_results already has enough.
	enough_maps = _FakeDetailsMaps(primary=FOOD_FIXTURE)
	fetch_place_details("pid-bk-vs", category="food", is_meal=True, maps=enough_maps, cache={})
	assert [c[0] for c in enough_maps.calls] == ["details"]
