from datetime import date, time

from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.prompts.planner_prompts import build_plan_prompt, schedule_rules


def _prefs(**kwargs):
	return TravelPreferences(destination="Hà Nội", num_days=3, start_date=date(2026, 9, 1), **kwargs)


def test_schedule_rules_follow_pace_and_meal_times():
	rules = schedule_rules(_prefs(pace="relaxed", lunch_time=time(11, 15)))

	assert "2-3 điểm" in rules
	assert "ăn trưa 11:15" in rules
	assert "5-6 điểm" in schedule_rules(_prefs(pace="packed"))


def test_plan_prompt_contains_rules():
	rules = schedule_rules(_prefs())
	prompt = build_plan_prompt(
		"Vũng Tàu",
		3,
		rules,
		"P1 | Bánh Khọt Gốc Vú Sữa | food | bữa: sáng",
		["Đi sớm tránh đông."],
	)

	assert "3 ngày" in prompt
	assert "bữa: sáng" in prompt
	assert "place_ref" in prompt
	assert rules in prompt
	assert "Đi sớm tránh đông." in prompt


def test_plan_prompt_without_candidates_uses_place_name():
	rules = schedule_rules(_prefs())
	prompt = build_plan_prompt("Vũng Tàu", 3, rules, "", [])

	assert "place_name" in prompt
	assert "3 ngày" in prompt
	assert rules in prompt


def test_the_plan_may_go_far_only_where_the_sights_are_far():
	near, spread_out = (build_plan_prompt("Quảng Trị", 2, "", "P1 | A | sight", [], spread_out=far) for far in (False, True))
	assert "Không tự ý đưa điểm xa" in near and "mỗi ngày chỉ đi một hướng" not in near
	assert "Không tự ý đưa điểm xa" not in spread_out and "mỗi ngày chỉ đi một hướng" in spread_out


def test_plan_prompt_includes_zones_and_area_rules():
	rules = schedule_rules(_prefs())
	zones_text = "khu A: Bãi Trước, Bạch Dinh — cách trung tâm ~2 km"
	prompt = build_plan_prompt(
		"Vũng Tàu",
		2,
		rules,
		"P1 | Bãi Trước | sight | khu A | cách trung tâm 1,2 km",
		[],
		zones_text=zones_text,
	)
	assert zones_text in prompt
	assert "một khu hoặc hai khu liền kề" in prompt
	assert "title" in prompt
	assert "> 15 km" in prompt
	assert "cùng khu hoặc khu gần nhất" in prompt
	assert "KHÔNG ghi nhãn nội bộ như \"Khu A\", \"Khu B\"" in prompt
	assert "price_min" in prompt
	assert "price_max" in prompt
	assert "miễn phí" in prompt.lower()
	assert "null" in prompt.lower()


def test_prices_follow_the_country():
	from travel_agent.services.countries import get_country

	home = build_plan_prompt("Huế", 3, "", "", [])
	assert "VND/người" in home and "ở Việt Nam" in home
	abroad = build_plan_prompt("Singapore", 3, "", "", [], country=get_country("SG"))
	assert "SGD/người" in abroad and "ở Singapore" in abroad
	assert "VND" not in abroad and "Việt Nam" not in abroad


def test_fixed_instructions_name_no_currency_or_country():
	from travel_agent.prompts.chat_prompts import ADVICE_INSTRUCTIONS, PRICE_ESTIMATE_INSTRUCTIONS
	from travel_agent.prompts.planner_prompts import PLANNER_INSTRUCTIONS
	from travel_agent.prompts.researcher_prompts import EXTRACT_DESCRIPTION, EXTRACT_INSTRUCTIONS

	fixed = " ".join([*PLANNER_INSTRUCTIONS, *ADVICE_INSTRUCTIONS, *PRICE_ESTIMATE_INSTRUCTIONS, EXTRACT_DESCRIPTION, *EXTRACT_INSTRUCTIONS])
	assert "VND" not in fixed and "Việt Nam" not in fixed


def test_no_answer_format_asks_for_dong():
	import json

	from travel_agent.models.chat_schemas import PlaceAdvice, StopPriceEstimates
	from travel_agent.models.llm_schemas import PlanDraft

	for schema in (PlanDraft, PlaceAdvice, StopPriceEstimates):
		assert "VND" not in json.dumps(schema.model_json_schema(), ensure_ascii=False)


def test_schedule_rules_mention_the_flights():
	assert "sân bay" not in schedule_rules(_prefs())
	rules = schedule_rules(_prefs(arrive_time=time(10, 30), leave_time=time(15, 0)))
	assert "Ngày 1 chỉ xếp từ 12:30" in rules and "Ngày 3 chỉ xếp trước 12:00" in rules
	none_left = schedule_rules(_prefs(arrive_time=time(23, 30), leave_time=time(1, 0)))
	assert "Ngày 1 để trống" in none_left and "Ngày 3 để trống" in none_left
