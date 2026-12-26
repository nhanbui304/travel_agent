from datetime import date, time

from travel_agent.config.settings import Settings
from travel_agent.models.chat_schemas import (
	ChatIntent,
	ListedPlace,
	PlaceAdvice,
	PlaceAnswer,
	PlaceAsk,
	PlanFill,
	TourStop,
)
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.models.place import Place
from travel_agent.services.chat_service import ChatContext, ChatService, validate_image
from travel_agent.services.places_store import InMemoryPlacesStore
from travel_agent.models.trip_request import TripRequest


class ScriptedLLM:
	def __init__(self, responses):
		self.responses = list(responses)
		self.calls = []
		self.used_fallback = False

	def run(self, prompt, schema, *, step, deadline, description="", instructions=(), images=()):
		self.calls.append(
			{
				"prompt": prompt,
				"schema": schema,
				"step": step,
				"deadline": deadline,
				"images": list(images),
			}
		)
		outcome = self.responses.pop(0)
		if isinstance(outcome, Exception):
			raise outcome
		return outcome


class FakeMaps:
	def __init__(self, found: dict[str, Place | None]):
		self.found = found
		self.calls = []

	def lookup_place(self, name, city, category, near=None, max_km=40.0, google_only=False):
		self.calls.append((name, city, category, near))
		return self.found.get(name)


def _sample_place(name="Phở Bát Đàn", category="food", pid="p1", lat=21.0332, lon=105.8456):
	return Place(
		place_id=pid,
		name=name,
		category=category,
		city="Hà Nội",
		lat=lat,
		lon=lon,
		address="49 Bát Đàn, Hoàn Kiếm",
		rating=4.5,
		reviews=1200,
	)


def _sample_trip():
	req = TripRequest(destination="Hà Nội", num_days=2, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(
				day_number=1,
				title="Ngày 1",
				activities=[
					ItineraryActivity(1, "Hồ Gươm", start_time=time(9, 0), location="Hồ Hoàn Kiếm", lat=21.0287, lon=105.8524),
					ItineraryActivity(1, "Ăn trưa", start_time=time(12, 0), location="Quán cũ", lat=21.02, lon=105.84, is_meal=True),
				],
			),
			ItineraryDay(day_number=2, title="Ngày 2", activities=[]),
		],
	)
	return req, it


def _service(llm, maps=None, store=None, routing_factory=None, serpapi_key="serp-key"):
	return ChatService(
		llm=llm,
		maps=maps or FakeMaps({}),
		places_store=store or InMemoryPlacesStore(),
		routing_factory=routing_factory or (lambda: None),
		config=Settings(serpapi_api_key=serpapi_key, llm_extract_timeout=45, llm_fallback_timeout=180),
	)


def test_plan_request_returns_form_fill():
	fill = PlanFill(destination="Đà Lạt", num_days=3)
	llm = ScriptedLLM([ChatIntent(kind="plan_request", plan=fill)])
	svc = _service(llm)

	res = svc.handle("Đi Đà Lạt 3 ngày", None, ChatContext(None, None, []))
	assert res.form_fill == fill
	assert res.payload is None
	assert res.new_trip is None
	assert res.reply == "Mình đã điền sẵn form bên phải, bạn kiểm tra rồi bấm Lập kế hoạch nhé."
	assert llm.calls[0]["step"] == "chat"
	assert llm.calls[0]["deadline"] == 45


def test_other_returns_reply():
	llm = ScriptedLLM([ChatIntent(kind="other", reply="Xin chào bạn!")])
	res = _service(llm).handle("xin chào", None, ChatContext(None, None, []))
	assert res.reply == "Xin chào bạn!"
	assert res.payload is None
	assert res.form_fill is None
	assert res.new_trip is None


def test_place_question_with_trip_returns_advice_and_payload():
	place = _sample_place("Phở Bát Đàn", "food", "pid-pho")
	store = InMemoryPlacesStore()
	llm = ScriptedLLM(
		[
			ChatIntent(kind="place_question", place=PlaceAsk(name="Phở Bát Đàn", category="food")),
			PlaceAdvice(
				fit="good",
				reason="Rất gần Hồ Hoàn Kiếm và hợp ăn trưa.",
				day=1,
				action="replace",
				time="12:00",
				replace_index=1,
				price_min=70_000,
				price_max=50_000,
			),
		]
	)
	req, it = _sample_trip()
	res = _service(llm, FakeMaps({"Phở Bát Đàn": place}), store).handle(
		"Phở Bát Đàn có ngon không?",
		None,
		ChatContext(req, it, []),
	)

	assert "Phở Bát Đàn" in res.reply
	assert "★ 4.5 (1.2k)" in res.reply
	assert "cách Hồ Hoàn Kiếm" in res.reply
	assert "Hợp: Rất gần Hồ Hoàn Kiếm và hợp ăn trưa." in res.reply
	assert res.payload == {
		"type": "add_place",
		"place": {
			"place_id": "pid-pho",
			"name": "Phở Bát Đàn",
			"category": "food",
			"city": "Hà Nội",
			"lat": 21.0332,
			"lon": 105.8456,
			"address": "49 Bát Đàn, Hoàn Kiếm",
			"rating": 4.5,
			"reviews": 1200,
			"price": None,
			"hours": None,
			"thumbnail": None,
			"mentions": 0,
			"meals": [],
			"source_url": "",
		},
		"day": 1,
		"action": "replace",
		"time": "12:00",
		"replace_index": 1,
		"replace_title": "Ăn trưa",
		"price_min": 50_000,
		"price_max": 70_000,
		"applied": False,
	}
	assert llm.calls[1]["step"] == "tư vấn"
	assert llm.calls[1]["deadline"] == 45
	assert len(store.fresh_places("Hà Nội", "food")) == 1
	assert ("pid-pho", "chat", "") in store._mentions


def test_place_question_without_trip_has_no_payload():
	place = _sample_place("Phở Bát Đàn", "food", "pid-pho")
	llm = ScriptedLLM(
		[ChatIntent(kind="place_question", place=PlaceAsk(name="Phở Bát Đàn", city="Hà Nội", category="food"))]
	)
	res = _service(llm, FakeMaps({"Phở Bát Đàn": place})).handle(
		"Phở Bát Đàn ở Hà Nội",
		None,
		ChatContext(None, None, []),
	)

	assert res.payload is None
	assert res.reply == "Phở Bát Đàn ★ 4.5 (1.2k) · 49 Bát Đàn, Hoàn Kiếm"
	assert len(llm.calls) == 1


def test_place_question_without_trip_and_no_city_asks_city():
	llm = ScriptedLLM(
		[ChatIntent(kind="place_question", place=PlaceAsk(name="Quán ABC", city="", category="food"))]
	)
	maps = FakeMaps({})
	res = _service(llm, maps).handle("Quán ABC", None, ChatContext(None, None, []))
	assert res.payload is None
	assert "thành phố" in res.reply.lower()
	assert maps.calls == []


def test_place_question_not_found():
	llm = ScriptedLLM(
		[ChatIntent(kind="place_question", place=PlaceAsk(name="Quán Ma", city="Hà Nội", category="food"))]
	)
	res = _service(llm, FakeMaps({})).handle("Quán Ma Hà Nội", None, ChatContext(None, None, []))
	assert res.reply == "Mình không tìm thấy “Quán Ma” ở Hà Nội."
	assert res.payload is None


def test_place_list_saves_only_found_places():
	p1 = _sample_place("Bún Bò Huế", "food", "pid-bbh")
	store = InMemoryPlacesStore()
	llm = ScriptedLLM(
		[
			ChatIntent(
				kind="place_list",
				city="Huế",
				places=[
					ListedPlace(name="Bún Bò Huế", category="food", meals=["breakfast"], dish="bún bò"),
					ListedPlace(name="Quán Không Có", category="food", meals=["lunch"]),
				],
			)
		]
	)
	res = _service(llm, FakeMaps({"Bún Bò Huế": p1}), store).handle(
		"Bún Bò Huế, Quán Không Có ở Huế",
		None,
		ChatContext(None, None, []),
	)
	assert res.reply == "Đã lưu 1/2 địa điểm vào kho cho Huế."
	saved = store.fresh_places("Hà Nội", "food")
	assert [p.place_id for p in saved] == ["pid-bbh"]
	assert saved[0].meals == ["breakfast"]
	assert ("pid-bbh", "chat", "") in store._mentions


def test_tour_schedule_all_stops_missing_creates_trip_without_routing():
	routing_called = False

	def routing_factory():
		nonlocal routing_called
		routing_called = True
		return object()

	llm = ScriptedLLM(
		[
			ChatIntent(
				kind="tour_schedule",
				city="Đà Lạt",
				stops=[
					TourStop(day=1, time="08:00", name="Điểm A"),
					TourStop(day=2, time="09:00", name="Điểm B"),
				],
			)
		]
	)
	res = _service(llm, FakeMaps({}), routing_factory=routing_factory).handle(
		"Lịch tour Đà Lạt",
		None,
		ChatContext(None, None, []),
	)

	assert res.new_trip is not None
	req, it = res.new_trip
	assert req.destination == "Đà Lạt"
	assert req.num_days == 2
	assert len(it.days) == 2
	assert it.days[0].activities[0].lat is None
	assert routing_called is False
	assert res.reply == "Đã tạo trip từ lịch tour: 2 ngày, 2 điểm (2 điểm chưa tìm thấy trên Google Maps)."


def test_tour_schedule_all_found_omits_missing_parenthesis():
	p1 = _sample_place("A", "sight", "p-a", 11.94, 108.44)
	p2 = _sample_place("B", "sight", "p-b", 11.95, 108.45)
	store = InMemoryPlacesStore()
	llm = ScriptedLLM(
		[
			ChatIntent(
				kind="tour_schedule",
				city="Đà Lạt",
				stops=[
					TourStop(day=1, time="08:00", name="A"),
					TourStop(day=1, time="10:00", name="B"),
				],
			)
		]
	)
	res = _service(llm, FakeMaps({"A": p1, "B": p2}), store).handle(
		"Tour",
		None,
		ChatContext(None, None, []),
	)
	assert res.reply == "Đã tạo trip từ lịch tour: 1 ngày, 2 điểm."
	assert ("p-a", "tour_upload", "") in store._mentions
	assert ("p-b", "tour_upload", "") in store._mentions


def test_image_passed_and_uses_fallback_deadline():
	llm = ScriptedLLM([ChatIntent(kind="other", reply="Mình đã đọc ảnh.")])
	img = (b"pngbytes", "png")
	res = _service(llm).handle("xem ảnh này", img, ChatContext(None, None, []))
	assert res.reply == "Mình đã đọc ảnh."
	assert llm.calls[0]["images"] == [img]
	assert llm.calls[0]["deadline"] == 180


def test_llm_error_returns_friendly_reply():
	llm = ScriptedLLM([RuntimeError("HTTP 503: UNAVAILABLE overloaded")])
	res = _service(llm).handle("xin chào", None, ChatContext(None, None, []))
	assert not res.reply.startswith("⚠️ ")
	assert "quá tải" in res.reply


def test_missing_serpapi_key_replies_maps_unavailable():
	llm = ScriptedLLM(
		[ChatIntent(kind="place_question", place=PlaceAsk(name="Phở", city="Hà Nội"))]
	)
	res = _service(llm, serpapi_key="").handle("Phở", None, ChatContext(None, None, []))
	assert res.reply == "Chưa tra được Google Maps lúc này."


def test_validate_image():
	png_bytes = b"\x89PNG\r\n\x1a\n" + b"payload"
	jpg_bytes = b"\xff\xd8\xff\xe0" + b"payload"
	webp_bytes = b"RIFF\x10\x00\x00\x00WEBP" + b"payload"
	assert validate_image("tour.png", png_bytes) == (png_bytes, "png")
	assert validate_image("TOUR.JPG", jpg_bytes) == (jpg_bytes, "jpeg")
	assert validate_image("a.webp", webp_bytes) == (webp_bytes, "webp")
	err_msg = "Chỉ nhận ảnh png, jpg, webp tối đa 5 MB."
	assert validate_image("anim.gif", b"GIF89a" + b"payload") == err_msg
	assert validate_image("fake.png", b"not-a-real-png") == err_msg
	assert validate_image("mismatch.jpg", png_bytes) == err_msg
	assert validate_image("big.png", png_bytes + b"x" * (6 * 1024 * 1024)) == err_msg
	assert validate_image("empty.png", b"") == err_msg


def test_plan_request_when_trip_open_replies_new_trip_button():
	fill = PlanFill(destination="Huế", num_days=2)
	llm = ScriptedLLM([ChatIntent(kind="plan_request", plan=fill)])
	req, it = _sample_trip()
	res = _service(llm).handle("Đi Huế 2 ngày", None, ChatContext(req, it, []))
	assert res.form_fill == fill
	assert res.reply == "Mình đã điền sẵn form, bấm “Chuyến mới” để xem và lập lịch nhé."


def test_tour_schedule_without_city_asks_city():
	llm = ScriptedLLM(
		[
			ChatIntent(
				kind="tour_schedule",
				city="",
				stops=[TourStop(day=1, time="08:00", name="Điểm A")],
			)
		]
	)
	maps = FakeMaps({})
	res = _service(llm, maps).handle("Lịch tour", None, ChatContext(None, None, []))
	assert res.new_trip is None
	assert res.reply == "Lịch tour này ở thành phố nào?"
	assert maps.calls == []


def test_handle_catches_unexpected_internal_error(monkeypatch):
	from travel_agent.services import chat_service

	def boom(*args, **kwargs):
		raise TypeError("unexpected internal bug")

	monkeypatch.setattr(chat_service, "trip_summary", boom)
	res = _service(ScriptedLLM([])).handle("xin chào", None, ChatContext(None, None, []))
	assert not res.reply.startswith("⚠️ ")
	assert "unexpected internal bug" in res.reply


def test_place_question_with_none_coords_does_not_crash():
	place = _sample_place("Phở Không Tọa Độ", "food", "pid-none", lat=None, lon=None)
	llm = ScriptedLLM(
		[
			ChatIntent(kind="place_question", place=PlaceAsk(name="Phở Không Tọa Độ", category="food")),
			PlaceAdvice(fit="ok", reason="Chưa rõ khoảng cách.", day=1, action="insert", time="08:00"),
		]
	)
	req, it = _sample_trip()
	res = _service(llm, FakeMaps({"Phở Không Tọa Độ": place})).handle(
		"Phở Không Tọa Độ", None, ChatContext(req, it, [])
	)
	assert res.payload is not None
	assert "cách " not in res.reply
	assert "Tạm được: Chưa rõ khoảng cách." in res.reply


def test_tour_in_other_city_is_not_anchored_on_open_trip():
	# Regression: a Huế tour uploaded while a Hà Nội trip is open must not be filtered
	# by distance from Hà Nội.
	req, it = _sample_trip()
	maps = FakeMaps({"Đại Nội": _sample_place("Đại Nội", "sight", "p-dn", 16.47, 107.58)})
	llm = ScriptedLLM([ChatIntent(kind="tour_schedule", city="Huế", stops=[TourStop(day=1, time="08:00", name="Đại Nội")])])

	res = _service(llm, maps).handle("lịch tour Huế", None, ChatContext(req, it, []))

	assert maps.calls[0][3] is None
	assert "chưa tìm thấy" not in res.reply


def test_place_question_same_city_is_anchored_and_other_city_has_no_button():
	req, it = _sample_trip()
	maps = FakeMaps({"Bún bò": _sample_place("Bún bò", "food", "p-bb", 16.46, 107.59)})
	llm = ScriptedLLM([ChatIntent(kind="place_question", place=PlaceAsk(name="Bún bò", city="Huế"))])

	res = _service(llm, maps).handle("Bún bò ở Huế?", None, ChatContext(req, it, []))

	assert maps.calls[0][3] is None
	assert res.payload is None
	assert len(llm.calls) == 1


def test_edit_trip_routes_to_preview_payload_without_mutating():
	from travel_agent.models.chat_schemas import StopPriceEstimate, StopPriceEstimates, TripEditOp

	req, it = _sample_trip()
	alt = _sample_place("Hải Sản Bờ Biển", "food", "pid-hs", 21.021, 105.841)
	store = InMemoryPlacesStore()
	store.upsert([alt])
	llm = ScriptedLLM([
		ChatIntent(
			kind="edit_trip",
			reply="Mình đã cập nhật ngày 1 và thay quán rồi nhé!",
			ops=[
				TripEditOp(op="remove", day=1, index=0, place_name="Hồ Gươm"),
				TripEditOp(op="replace", day=1, index=1, place_name="Ăn trưa", query="hải sản", category="food"),
			],
		),
		StopPriceEstimates(items=[StopPriceEstimate(op_index=1, price_min=150_000, price_max=220_000)]),
	])
	res = _service(llm, FakeMaps({}), store).handle(
		"bỏ Hồ Gươm ngày 1 và thay quán trưa bằng quán hải sản",
		None,
		ChatContext(req, it, []),
	)
	assert res.reply == "Mình đề xuất thay đổi sau, bấm Áp dụng để cập nhật lịch:"
	assert "đã cập nhật" not in res.reply.lower()
	assert res.payload is not None
	assert res.payload["type"] == "edit_trip"
	assert res.payload["status"] == "pending"
	assert res.payload["applied"] is False
	assert res.payload["labels"] == [
		"Bỏ Hồ Gươm (ngày 1)",
		"Thay Ăn trưa bằng Hải Sản Bờ Biển (ngày 1, 12:00)",
	]
	assert (res.payload["ops"][1]["price_min"], res.payload["ops"][1]["price_max"]) == (150_000, 220_000)
	# Trip is NOT modified until user clicks Áp dụng.
	assert len(it.days[0].activities) == 2


def test_edit_trip_ignored_when_no_trip_open_and_empty_ops_clarifies():
	from travel_agent.models.chat_schemas import TripEditOp

	llm_closed = ScriptedLLM([
		ChatIntent(kind="edit_trip", ops=[TripEditOp(op="remove", day=1, place_name="Hồ Mây")])
	])
	res_closed = _service(llm_closed).handle("bỏ Hồ Mây ngày 1", None, ChatContext(None, None, []))
	assert res_closed.payload is None
	assert "chưa có lịch trình" in res_closed.reply.lower()

	req, it = _sample_trip()
	llm_empty = ScriptedLLM([ChatIntent(kind="edit_trip", ops=[], reply="Bạn muốn bỏ điểm nào?")])
	res_empty = _service(llm_empty).handle("sửa giùm", None, ChatContext(req, it, []))
	assert res_empty.payload is None
	assert res_empty.reply == "Bạn muốn bỏ điểm nào?"


def test_advise_on_place_skips_maps_lookup_and_returns_add_place_payload():
	from datetime import date, time
	from travel_agent.config.settings import Settings
	from travel_agent.models.chat_schemas import PlaceAdvice
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.models.place import Place
	from travel_agent.models.trip_request import TripRequest
	from travel_agent.services.chat_service import ChatContext, ChatService
	from travel_agent.services.places_store import InMemoryPlacesStore

	class FakeLLM:
		used_fallback = False

		def run(self, prompt, schema, **kwargs):
			assert schema is PlaceAdvice
			return PlaceAdvice(
				fit="good",
				reason="Gần Bãi Dứa, hợp ăn tối ngày 2.",
				day=2,
				action="insert",
				time="18:30",
				replace_index=None,
			)

	class ExplodingMaps:
		api_key = "k"

		def lookup_place(self, *a, **k):
			raise AssertionError("Should not call Google Maps when place is already resolved")

	req = TripRequest(destination="Vũng Tàu", num_days=2, start_date=date(2026, 12, 20))
	it = Itinerary(
		start_date=date(2026, 12, 20),
		days=[
			ItineraryDay(1, activities=[ItineraryActivity(1, "Bãi Trước", start_time=time(8, 0), lat=10.345, lon=107.072)]),
			ItineraryDay(2, activities=[ItineraryActivity(2, "Bãi Dứa", start_time=time(16, 0), lat=10.330, lon=107.070)]),
		],
	)
	place = Place(
		place_id="pid-bb",
		name="Hải Sản Bờ Biển",
		category="food",
		city="Vũng Tàu",
		lat=10.331,
		lon=107.071,
		rating=4.6,
		reviews=1200,
	)
	svc = ChatService(
		llm=FakeLLM(),
		maps=ExplodingMaps(),
		places_store=InMemoryPlacesStore(),
		routing_factory=lambda: None,
		config=Settings(),
	)
	res = svc.advise_on_place(place, ChatContext(request=req, itinerary=it, history=[]))
	assert res.payload is not None
	assert res.payload["type"] == "add_place"
	assert res.payload["day"] == 2
	assert res.payload["time"] == "18:30"
	assert res.payload["place"]["place_id"] == "pid-bb"
	assert "Hải Sản Bờ Biển" in res.reply
	assert "Hợp" in res.reply


def _da_lat_trip(name="Thác Datanla Đà Lạt", place_id=None):
	req = TripRequest(destination="Đà Lạt", num_days=1, start_date=date(2027, 1, 1))
	fall = ItineraryActivity(
		1, "Tham quan và chơi máng trượt", start_time=time(15, 30), location=name, lat=11.90118, lon=108.44884, place_id=place_id
	)
	return req, Itinerary(start_date=date(2027, 1, 1), days=[ItineraryDay(day_number=1, title="Ngày 1", activities=[fall])])


def _da_lat_place(name, pid="p-new", lat=11.9035, lon=108.4500, category="sight"):
	return Place(place_id=pid, name=name, category=category, city="Đà Lạt", lat=lat, lon=lon, rating=4.4, reviews=25800)


def _ask_in_da_lat(asked, place, answer, trip=None):
	store = InMemoryPlacesStore()
	store.upsert([place])
	llm = ScriptedLLM([ChatIntent(kind="place_question", place=PlaceAsk(name=asked, category=place.category)), answer])
	maps = FakeMaps({asked: place})
	req, it = trip or _da_lat_trip()
	return _service(llm, maps, store).handle(f"{asked} có gì chơi vậy?", None, ChatContext(req, it, [])), llm, maps


_SWAP = PlaceAdvice(fit="good", reason="Gần đó.", day=1, action="replace", time="15:30", replace_index=0)


def test_a_place_in_the_plan_is_answered_and_not_offered_again():
	# Regression: the fall was offered in place of itself, because the saved place has a longer name.
	res, llm, maps = _ask_in_da_lat(
		"thác Datanla", _da_lat_place("Khu du lịch Thác Datanla"), PlaceAnswer(answer="Có máng trượt xuyên rừng.")
	)

	assert res.payload is None
	assert "đã có trong lịch" in res.reply and "ngày 1" in res.reply and "15:30" in res.reply
	assert "★ 4.4 (25.8k)" in res.reply
	assert res.reply.endswith("Có máng trượt xuyên rừng.")
	assert "có gì chơi vậy?" in llm.calls[1]["prompt"]
	assert maps.calls == []


def test_a_place_in_the_plan_is_known_by_its_id_or_by_its_name_nearby():
	trip = _da_lat_trip("Máng trượt Datanla", place_id="p-new")
	res, _, _ = _ask_in_da_lat("thác Datanla", _da_lat_place("Thác Datanla"), PlaceAnswer(answer="Có."), trip)
	assert res.payload is None

	# What was asked for is another name of the place that is found.
	res, _, _ = _ask_in_da_lat("Khu du lịch Thác Datanla mới", _da_lat_place("KDL Thác Datanla"), PlaceAnswer(answer="Có."))
	assert res.payload is None


def test_the_answer_still_says_it_is_in_the_plan_when_the_ai_fails():
	res, _, _ = _ask_in_da_lat("thác Datanla", _da_lat_place("Thác Datanla"), RuntimeError("quota"))
	assert res.payload is None
	assert "đã có trong lịch" in res.reply


def test_another_place_with_a_like_name_is_still_offered():
	for place in (
		_da_lat_place("Cầu kính Thác Datanla"),
		_da_lat_place("Ga Đà Lạt"),
		# The same name far away is another branch.
		_da_lat_place("Thác Datanla", lat=11.99, lon=108.44),
	):
		asked = "chỗ đó" if place.name == "Thác Datanla" else place.name
		store = InMemoryPlacesStore()
		llm = ScriptedLLM([ChatIntent(kind="place_question", place=PlaceAsk(name=asked, category="sight")), _SWAP])
		req, it = _da_lat_trip()
		res = _service(llm, FakeMaps({asked: place}), store).handle(asked, None, ChatContext(req, it, []))
		assert res.payload["type"] == "add_place", place.name
