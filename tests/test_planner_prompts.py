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
