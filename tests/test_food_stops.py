"""Nobody eats twice in two hours."""

from datetime import date, time

from travel_agent.models.llm_schemas import PlanDraft, PlannedActivity, PlannedDay
from travel_agent.models.place import Place
from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.prompts.planner_prompts import build_plan_prompt
from travel_agent.services.plan_builder import Candidate, fix_draft
from travel_agent.services.plan_edit import apply_edit

from test_plan_edit import context, stop, times, trip


def _cand(ref, name, kind="sight", lat=13.0):
	return Candidate(ref=ref, name=name, kind=kind, place=Place(ref, name, kind, "Phú Yên", lat, 109.3, ""))


MEALS = [_cand("B", "Bánh canh", "food"), _cand("L", "Bún cá", "food"), _cand("D", "Hải sản", "food")]


def _plan(visits, extra):
	"""The day of the report: lunch at 12:00, with these (clock, ref) visits around it."""
	acts = [("07:30", "breakfast", "B"), ("12:00", "lunch", "L"), ("18:30", "dinner", "D"), *((clock, "visit", ref) for clock, ref in visits)]
	draft = PlanDraft(days=[PlannedDay(day=1, title="Phú Yên", activities=[
		PlannedActivity(time=clock, kind=kind, title=f"Ghé {ref}", place_ref=ref, price_min=50, price_max=90) for clock, kind, ref in acts
	])])
	prefs = TravelPreferences(destination="Phú Yên", num_days=1, start_date=date(2026, 12, 21), dinner_time=time(18, 30))
	return fix_draft(draft, [*MEALS, *extra], prefs).days[0].activities


def _refs(acts):
	return [(act.time, act.place_ref) for act in acts]


def test_a_restaurant_just_before_lunch_becomes_a_sight_nearby():
	extra = [_cand("X", "Cơm Thảo", "food"), _cand("FAR", "Đầm xa", lat=13.4), _cand("S", "Tháp Nhạn", lat=13.01)]
	acts = _plan([("11:00", "X")], extra)
	assert _refs(acts) == [("07:30", "B"), ("11:00", "S"), ("12:00", "L"), ("18:30", "D")]
	new = acts[1]
	assert (new.title, new.price_min, new.price_max) == ("Tham quan Tháp Nhạn", None, None)


def test_without_a_sight_nearby_it_is_left_out():
	extra = [_cand("X", "Cơm Thảo", "food"), _cand("FAR", "Đầm xa", lat=13.4), _cand("N", "Chợ đêm Tuy Hòa"), _cand("S", "Tháp Nhạn")]
	acts = _plan([("09:00", "S"), ("11:00", "X")], extra)
	assert _refs(acts) == [("07:30", "B"), ("09:00", "S"), ("12:00", "L"), ("18:30", "D")]


def test_two_snacks_in_a_row_are_one_too_many():
	extra = [_cand("X", "Chè", "food"), _cand("Y", "Kem", "food")]
	assert _refs(_plan([("14:30", "X"), ("15:30", "Y")], extra))[2:] == [("14:30", "X"), ("18:30", "D")]


def test_a_snack_in_the_afternoon_and_a_cafe_after_lunch_stay():
	extra = [_cand("X", "Chè", "food"), _cand("C", "Cà phê", "cafe"), _cand("S", "Tháp Nhạn")]
	assert _refs(_plan([("13:00", "C"), ("15:30", "X")], extra))[2:4] == [("13:00", "C"), ("15:30", "X")]


def test_a_food_market_at_night_stays():
	extra = [_cand("N", "Chợ đêm Tuy Hòa", "food"), _cand("S", "Tháp Nhạn")]
	assert _refs(_plan([("20:00", "N")], extra))[-1] == ("20:00", "N")


def test_the_planner_is_told():
	assert "2 tiếng" in build_plan_prompt("Phú Yên", 1, "", "", [])


def test_an_added_restaurant_goes_where_nobody_just_ate():
	it = trip([
		stop("a", "09:00", 10), stop("trưa", "12:00", is_meal=True, category="food"),
		stop("b", "14:30", 10), stop("c", "16:00", 10),
	])
	place = Place("m", "Cơm Thảo", "food", "Phú Yên", 10.0, 100.0, "")
	added = dict(times(apply_edit(it, {"type": "add", "day": 1, "place": place}, context())))
	assert added["trưa"] == "12:00"
	new = next(clock for name, clock in added.items() if name not in {"a", "trưa", "b", "c"})
	assert not "10:00" < new < "14:00"
