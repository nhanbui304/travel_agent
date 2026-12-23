"""Night markets are for the evening."""

from datetime import date, time

import pytest

from travel_agent.models.itinerary import ItineraryActivity
from travel_agent.models.llm_schemas import PlanDraft, PlannedActivity, PlannedDay
from travel_agent.models.place import Place
from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.prompts.planner_prompts import build_plan_prompt
from travel_agent.services.opening_hours import night_start
from travel_agent.services.plan_builder import Candidate, fix_draft
from travel_agent.services.plan_edit import apply_edit, arrange_day, check_days
from travel_agent.services.route_optimizer import suggest_order

from test_plan_edit import WEEK, context, move, stop, times, trip

SIX = 18 * 60


@pytest.mark.parametrize("name", [
	"Chợ đêm Tuy Hòa", "CHỢ ĐÊM ĐÀ LẠT", "Khu chợ đêm Phú Quốc", "Phố đêm Hội An", "Đà Lạt (chợ đêm)",
	"Son Tra Night Market", "Chợ Đêm - Phố Cổ", "Night Safari", "Shilin Night Market 士林夜市",
])
def test_a_night_market_is_known_by_its_name(name):
	assert night_start(name) == SIX


@pytest.mark.parametrize("name", [
	"Chợ Tuy Hòa", "Khách sạn Chợ Đêm", "Bún bò Chợ Đêm", "Night Market Hotel", "Tháp Nhạn", "", None,
])
def test_other_places_are_not(name):
	assert night_start(name) is None


def _draft(*acts):
	return PlanDraft(days=[PlannedDay(day=1, title="Tuy Hòa", activities=[
		PlannedActivity(time=clock, kind=kind, title=name, place_name=None if ref else name, place_ref=ref)
		for clock, kind, name, ref in acts
	])])


def _cand(ref, name, kind="sight"):
	return Candidate(ref=ref, name=name, kind=kind, place=Place(ref, name, kind, "Phú Yên", 13.0, 109.3, ""))


def _prefs(**extra):
	return TravelPreferences(destination="Phú Yên", num_days=1, start_date=date(2026, 12, 21), dinner_time=time(18, 30), **extra)


def _plan(draft, cands=(), prefs=None):
	return [(act.time, act.title) for act in fix_draft(draft, list(cands), prefs or _prefs()).days[0].activities]


def test_a_new_plan_goes_to_the_night_market_after_dinner():
	plan = _plan(
		_draft(
			("07:30", "breakfast", "Ăn sáng", None), ("12:00", "lunch", "Ăn trưa", None),
			("14:30", "visit", "Kè Xóm Rớ", None), ("16:30", "visit", "Dạo chợ", "P1"),
			("18:30", "dinner", "Ăn tối", None),
		),
		[_cand("P1", "Chợ đêm Tuy Hòa")],
	)
	assert plan[-3:] == [("14:30", "Kè Xóm Rớ"), ("18:30", "Ăn tối"), ("20:00", "Dạo chợ")]


def test_a_night_market_that_is_late_enough_stays():
	plan = _plan(_draft(("18:30", "dinner", "Ăn tối", None), ("19:45", "visit", "Chợ đêm Tuy Hòa", None)))
	assert plan[-1] == ("19:45", "Chợ đêm Tuy Hòa")


def test_two_of_them_do_not_start_together():
	plan = _plan(_draft(("15:00", "visit", "Chợ đêm A", None), ("16:00", "visit", "Phố đêm B", None)))
	assert plan[-2:] == [("20:00", "Chợ đêm A"), ("21:30", "Phố đêm B")]


def test_without_an_evening_there_is_no_night_market():
	prefs = _prefs(leave_time=time(19, 0))
	plan = _plan(_draft(("09:00", "visit", "Tháp Nhạn", None), ("15:00", "visit", "Chợ đêm Tuy Hòa", None)), prefs=prefs)
	assert "Chợ đêm Tuy Hòa" not in [title for _, title in plan]


def test_lunch_is_not_at_a_night_market():
	cands = [_cand("P1", "Chợ đêm Tuy Hòa", "food"), _cand("P2", "Cơm gà", "food"), _cand("P3", "Bún cá", "food"), _cand("P4", "Hải sản", "food")]
	fixed = fix_draft(_draft(("12:00", "lunch", "Ăn trưa", "P1")), cands, _prefs())
	refs = {act.kind: act.place_ref for act in fixed.days[0].activities}
	assert refs["lunch"] in {"P2", "P3", "P4"} and refs["breakfast"] != "P1"


def test_the_planner_is_told():
	assert "chợ đêm" in build_plan_prompt("Phú Yên", 1, "", "", []).lower()


# --- edits by hand


def _market(start, x=0, **extra):
	return stop("Chợ đêm Tuy Hòa", start, x, category="sight", **extra)


def test_a_new_trip_warns_about_a_night_market_by_day():
	it = trip([_market("16:30")])
	it.start_date = None
	check_days(it, {})
	assert it.days[0].warnings == ["Chợ đêm Tuy Hòa lúc 16:30 còn sớm, chợ đêm thường từ 18:00 mới đông"]


def test_known_opening_hours_count_more():
	it = trip([_market("16:30", place_id="m")])
	check_days(it, {"m": {day: "16:00–22:00" for day in WEEK}})
	assert it.days[0].warnings == []


def test_added_by_itself_it_goes_to_the_evening():
	it = trip([stop("a", "09:00"), stop("b", "15:00", 5), stop("tối", "18:30", 5, is_meal=True)])
	place = Place("m", "Chợ đêm Tuy Hòa", "sight", "Phú Yên", 10.0, 100.0, "")
	result = apply_edit(it, {"type": "add", "day": 1, "place": place}, context())
	assert [title for title, _ in times(result)][:3] == ["a", "b", "tối"]
	assert times(result)[-1][1] >= "19:15"


def test_without_dinner_it_still_waits_for_the_evening():
	it = trip([stop("a", "09:00"), _market("08:00")])
	assert times(apply_edit(it, move("Chợ đêm Tuy Hòa", 1, 1), context()))[-1] == ("Chợ đêm Tuy Hòa", "18:00")


def test_a_shorter_way_does_not_take_it_back_to_the_afternoon():
	it = trip([stop("a", "14:00"), stop("b", "16:00", 60), _market("18:30", 1)])
	found = arrange_day(it, 1, context())
	assert found is None or found.order[-1] == "Chợ đêm Tuy Hòa"


def test_the_first_order_of_a_new_plan_keeps_it_last_too():
	def act(name, hour, x):
		return ItineraryActivity(day_number=1, title=name, location=name, start_time=time(hour), lat=10.0, lon=x)

	stops = [act("A", 14, 0), act("B", 16, 60), act("Chợ đêm", 20, 1)]
	size = [[abs(a.lon - b.lon) * 60 for b in stops] for a in stops]
	found = suggest_order(stops, size)
	assert found is None or found.order[-1] == 2
