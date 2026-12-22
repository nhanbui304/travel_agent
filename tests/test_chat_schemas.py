from datetime import date, time

from pydantic import ValidationError
import pytest

from travel_agent.models.chat_schemas import (
	ChatIntent,
	ListedPlace,
	PlaceAdvice,
	PlaceAsk,
	PlanFill,
	TourStop,
)
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
from travel_agent.prompts.chat_prompts import (
	ADVICE_INSTRUCTIONS,
	INTENT_INSTRUCTIONS,
	build_advice_prompt,
	build_intent_prompt,
	MAX_TRIP_SUMMARY_CHARS,
	trip_summary,
)
from travel_agent.models.trip_request import TripRequest


def test_chat_intent_partial_json_validates():
	intent = ChatIntent.model_validate_json('{"kind": "other"}')
	assert intent.kind == "other"
	assert intent.reply == ""
	assert intent.city == ""
	assert intent.plan == PlanFill()
	assert intent.place == PlaceAsk()
	assert intent.stops == []
	assert intent.places == []

	stop = TourStop()
	assert stop.day == 1
	listed = ListedPlace()
	assert listed.category == "food"
	assert listed.meals == []


def test_plan_fill_invalid_pace_rejected():
	with pytest.raises(ValidationError):
		PlanFill(pace="extreme")


def test_place_advice_validates():
	advice = PlaceAdvice(
		fit="good",
		reason="Gần điểm tham quan buổi sáng",
		day=1,
		action="insert",
		time="08:00",
	)
	assert advice.replace_index is None
	assert advice.price_min is None
	assert advice.price_max is None

	with_price = PlaceAdvice(
		fit="good",
		reason="Hợp bữa sáng",
		day=1,
		action="insert",
		time="07:30",
		price_min=40_000,
		price_max=60_000,
	)
	assert with_price.price_min == 40_000
	assert with_price.price_max == 60_000
	assert "loại tiền" in (PlaceAdvice.model_fields["price_min"].description or "")
	assert "miễn phí" in (PlaceAdvice.model_fields["price_max"].description or "").lower()


def test_trip_summary_limits_length():
	req = TripRequest(
		destination="Đà Lạt",
		num_days=5,
		start_date=date(2026, 12, 20),
	)
	days = [
		ItineraryDay(
			day_number=d,
			title=f"Ngày {d}",
			activities=[
				ItineraryActivity(
					day_number=d,
					title=f"Địa điểm rất dài số {i} tại thành phố ngàn hoa Đà Lạt",
					start_time=time(7 + (i % 12), 0),
				)
				for i in range(15)
			],
		)
		for d in range(1, 6)
	]
	itinerary = Itinerary(days=days)
	summary = trip_summary(req, itinerary)

	assert "Đà Lạt" in summary
	assert "0: " in summary or "[0]" in summary
	assert "[14]" in summary.split("Ngày 5:")[1]
	assert len(trip_summary(req, Itinerary(days=days * 5))) <= MAX_TRIP_SUMMARY_CHARS


def test_intent_prompt_includes_history_last_6():
	history = [(f"role-{i % 2}", f"tin nhắn số {i}") for i in range(10)]
	prompt = build_intent_prompt("câu mới", "Trip Đà Lạt", history, has_image=True)

	assert "tin nhắn số 3" not in prompt
	for i in range(4, 10):
		assert f"tin nhắn số {i}" in prompt
	assert "câu mới" in prompt
	assert "Trip Đà Lạt" in prompt
	assert "ảnh" in prompt.lower()

	advice_prompt = build_advice_prompt("Phở X | 4.5", "Trip", ["0.4 km tới #0"])
	assert "Phở X" in advice_prompt
	assert "0.4 km" in advice_prompt
	assert INTENT_INSTRUCTIONS
	assert ADVICE_INSTRUCTIONS
	assert "price_min" in advice_prompt and "miễn phí" in advice_prompt.lower() and "VND/người" in advice_prompt


def test_chat_prices_follow_the_country():
	from travel_agent.prompts.chat_prompts import build_price_estimate_prompt
	from travel_agent.services.countries import get_country

	japan = get_country("JP")
	for prompt in (
		build_advice_prompt("Sushi", "Trip", [], japan),
		build_price_estimate_prompt("Tokyo", [(0, "Sushi", "food")], japan),
	):
		assert "JPY/người" in prompt and "ở Nhật Bản" in prompt and "VND" not in prompt


def test_edit_trip_schema_and_prompt_include_numbered_stops():
	from travel_agent.models.chat_schemas import TripEditOp

	intent = ChatIntent.model_validate_json(
		'{"kind": "edit_trip", "ops": [{"op": "remove", "day": 1, "index": 2, "place_name": "Hồ Mây"}]}'
	)
	assert intent.kind == "edit_trip"
	assert intent.ops == [TripEditOp(op="remove", day=1, index=2, place_name="Hồ Mây")]
	assert "remove" in (TripEditOp.model_fields["op"].description or "")
	assert any("edit_trip" in line for line in INTENT_INSTRUCTIONS)
	for op_name in ("remove", "move", "retime", "replace", "add", "replan_day"):
		assert any(op_name in line for line in INTENT_INSTRUCTIONS)

	req = TripRequest(destination="Vũng Tàu", num_days=1, start_date=date(2026, 12, 20))
	it = Itinerary(
		days=[
			ItineraryDay(
				day_number=1,
				title="Bãi Trước",
				activities=[
					ItineraryActivity(
						1,
						"Ăn tối Lẩu cá đuối",
						start_time=time(18, 30),
						location="Hoàng Minh",
						is_meal=True,
					)
				],
			)
		]
	)
	summary = trip_summary(req, it)
	assert "[0] 18:30 Ăn tối Lẩu cá đuối — Hoàng Minh" in summary

	open_prompt = build_intent_prompt("bỏ Hồ Mây", summary, [], False, has_open_trip=True)
	assert "edit_trip" in open_prompt
	closed_prompt = build_intent_prompt("bỏ Hồ Mây", "Chưa có lịch trình.", [], False, has_open_trip=False)
	assert "KHÔNG dùng edit_trip" in closed_prompt
