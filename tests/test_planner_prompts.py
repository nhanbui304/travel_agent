from datetime import date, time

from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.prompts.planner_prompts import (
	PLANNER_CLEANUP_REQUEST,
	PLANNER_REPAIR_REQUEST,
	PLANNER_REQUEST,
	schedule_rules,
)


def _prefs(**kwargs):
	return TravelPreferences(destination="Hà Nội", num_days=2, start_date=date(2026, 9, 1), **kwargs)


def test_schedule_rules_follow_pace_and_meal_times():
	rules = schedule_rules(_prefs(pace="relaxed", lunch_time=time(11, 15)))

	assert "2-3 điểm" in rules
	assert "ăn trưa 11:15" in rules
	assert "5-6 điểm" in schedule_rules(_prefs(pace="packed"))


def test_all_planner_prompts_accept_schedule_rules():
	rules = schedule_rules(_prefs())
	for template, extra in (
		(PLANNER_REQUEST, {"research_results": "r"}),
		(PLANNER_REPAIR_REQUEST, {"research_results": "r", "missing_days": "2"}),
		(PLANNER_CLEANUP_REQUEST, {"itinerary": "x"}),
	):
		text = template.format(destination="Hà Nội", num_days=2, schedule_rules=rules, **extra)
		assert "3-4 điểm" in text
		assert " | " in text
