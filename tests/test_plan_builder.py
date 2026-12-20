from datetime import date, time

import pytest

from travel_agent.models.llm_schemas import (
	PlanDraft,
	PlannedActivity,
	PlannedDay,
	ResearchFindings,
	ResearchPlace,
)
from travel_agent.models.place import Place
from travel_agent.models.travel_preferences import TravelPreferences
from travel_agent.services.itinerary_service import parse_itinerary_text
from travel_agent.services.plan_builder import (
	Candidate,
	build_candidates,
	draft_problems,
	draft_to_itinerary,
	fix_draft,
	format_candidates,
	render_raw_text,
)


def _place(
	pid: str,
	name: str,
	category: str = "food",
	*,
	rating: float | None = 4.5,
	reviews: int | None = 100,
	mentions: int = 0,
	lat: float = 10.346,
	lon: float = 107.084,
) -> Place:
	return Place(
		place_id=pid,
		name=name,
		category=category,
		city="Vũng Tàu",
		lat=lat,
		lon=lon,
		rating=rating,
		reviews=reviews,
		mentions=mentions,
	)


def test_build_candidates_research_first_then_catalog():
	resolved_place = _place("pid-bk", "Bánh Khọt Gốc Vú Sữa", "food", rating=3.3, reviews=1800, mentions=2)
	catalog = [
		resolved_place,
		_place("pid-bd", "Bạch Dinh", "sight", rating=4.5, reviews=900, mentions=1),
		_place("pid-cf", "Cà phê Biển", "cafe", rating=4.6, reviews=500, mentions=3),
	]
	findings = ResearchFindings(
		places=[
			ResearchPlace(
				name="Bánh Khọt Gốc Vú Sữa",
				kind="food",
				meals=["breakfast"],
				dish="bánh khọt",
				why="Nổi tiếng",
				source_url="https://example.com/bk",
			),
			ResearchPlace(name="Quán Chưa Có Maps", kind="food", meals=["lunch"]),
		]
	)

	candidates = build_candidates(catalog, findings, {"Bánh Khọt Gốc Vú Sữa": resolved_place})

	assert [c.ref for c in candidates] == ["P1", "P2", "P3", "P4"]
	assert candidates[0].name == "Bánh Khọt Gốc Vú Sữa"
	assert candidates[0].place is resolved_place
	assert candidates[0].meals == ["breakfast"]
	assert candidates[0].dish == "bánh khọt"
	assert candidates[0].mentions == 2
	assert candidates[1].name == "Quán Chưa Có Maps"
	assert candidates[1].place is None
	assert candidates[1].mentions == 0
	pids = [c.place.place_id for c in candidates if c.place is not None]
	assert len(pids) == len(set(pids))
	assert set(pids) == {"pid-bk", "pid-bd", "pid-cf"}


def test_build_candidates_caps_catalog_per_category():
	catalog = [
		_place(f"pid-{i}", f"Quán {i}", "food", rating=4.0 + (i % 5) * 0.1, reviews=i * 10, mentions=i)
		for i in range(30)
	]

	candidates = build_candidates(catalog, ResearchFindings(), {})

	assert len(candidates) == 25
	assert candidates[0].name == "Quán 29"
	assert candidates[-1].name == "Quán 5"


def test_format_candidates_line():
	cand = Candidate(
		ref="P3",
		name="Bánh Khọt Gốc Vú Sữa",
		kind="food",
		place=_place("pid-bk", "Bánh Khọt Gốc Vú Sữa", rating=3.3, reviews=1800, mentions=2),
		meals=["breakfast"],
		dish="bánh khọt",
		why="Ngon nổi tiếng",
		mentions=2,
	)
	assert (
		format_candidates([cand])
		== "P3 | Bánh Khọt Gốc Vú Sữa | food | ⭐3.3 (1800) | nhắc 2 | bữa: sáng | món: bánh khọt | Ngon nổi tiếng"
	)


@pytest.fixture
def prefs():
	return TravelPreferences(
		destination="Vũng Tàu",
		num_days=2,
		start_date=date(2026, 9, 1),
		pace="relaxed",
		breakfast_time=time(7, 30),
		lunch_time=time(12, 0),
		dinner_time=time(18, 30),
	)


def test_draft_problems_wrong_day_count():
	two_days = PlanDraft(
		days=[
			PlannedDay(day=1, title="D1", activities=[PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng")]),
			PlannedDay(day=2, title="D2", activities=[PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng")]),
		]
	)
	problem = draft_problems(two_days, 3)
	assert problem is not None
	assert "3" in problem
	assert draft_problems(two_days, 2) is None


def test_fix_forces_meal_times_and_inserts_missing_meal(prefs):
	cands = [
		Candidate(ref="P1", name="Quán Sáng", kind="food", meals=["breakfast"], dish="phở", mentions=2),
		Candidate(ref="P2", name="Quán Trưa", kind="food", meals=["lunch"], mentions=1),
		Candidate(ref="P3", name="Quán Tối Ngon", kind="food", meals=["dinner"], dish="lẩu", mentions=3),
		Candidate(ref="P4", name="Quán Tối Khác", kind="food", meals=["dinner"], mentions=1),
	]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Ngày 1",
				activities=[
					PlannedActivity(time="08:15", kind="breakfast", title="Ăn sáng", place_ref="P1"),
					PlannedActivity(time="11:15", kind="lunch", title="Ăn trưa", place_ref="P2"),
				],
			)
		]
	)

	fixed = fix_draft(draft, cands, prefs)
	by_kind = {a.kind: a for a in fixed.days[0].activities}

	assert by_kind["breakfast"].time == "07:30"
	assert by_kind["lunch"].time == "12:00"
	assert by_kind["dinner"].time == "18:30"
	assert by_kind["dinner"].place_ref == "P3"


def test_breakfast_swapped_to_tagged_candidate(prefs):
	cands = [
		Candidate(ref="P1", name="Bánh Khọt Gốc Vú Sữa", kind="food", meals=["breakfast"], dish="bánh khọt", mentions=1),
		Candidate(ref="P2", name="Lẩu Cá Đuối", kind="food", meals=["dinner"], dish="lẩu", mentions=5),
	]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Ngày 1",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng lẩu", place_ref="P2"),
				],
			)
		]
	)

	fixed = fix_draft(draft, cands, prefs)
	breakfast = next(a for a in fixed.days[0].activities if a.kind == "breakfast")
	assert breakfast.place_ref == "P1"


def test_breakfast_kept_when_no_tagged_candidate_left(prefs):
	cands = [
		Candidate(ref="P2", name="Lẩu Cá Đuối", kind="food", meals=["dinner"], dish="lẩu", mentions=5),
	]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Ngày 1",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng", place_ref="P2"),
				],
			)
		]
	)

	fixed = fix_draft(draft, cands, prefs)
	breakfast = next(a for a in fixed.days[0].activities if a.kind == "breakfast")
	assert breakfast.place_ref == "P2"


def test_duplicate_ref_across_days(prefs):
	cands = [
		Candidate(ref="P3", name="Quán Hải Sản A", kind="food", meals=["lunch"], mentions=3),
		Candidate(ref="P4", name="Quán Hải Sản B", kind="food", meals=["lunch"], mentions=2),
		Candidate(ref="P5", name="Bạch Dinh", kind="sight"),
	]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[
					PlannedActivity(time="09:00", kind="visit", title="Thăm Bạch Dinh", place_ref="P5"),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa", place_ref="P3"),
				],
			),
			PlannedDay(
				day=2,
				title="D2",
				activities=[
					PlannedActivity(time="09:00", kind="visit", title="Lại thăm Bạch Dinh", place_ref="P5"),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa", place_ref="P3"),
				],
			),
		]
	)

	fixed = fix_draft(draft, cands, prefs)
	day2_visits = [a for a in fixed.days[1].activities if a.kind == "visit"]
	day2_lunch = next(a for a in fixed.days[1].activities if a.kind == "lunch")

	assert day2_visits == []
	assert day2_lunch.place_ref == "P4"


def test_pace_trims_extra_visits_from_end(prefs):
	cands = [Candidate(ref=f"P{i}", name=f"Điểm {i}", kind="sight") for i in range(1, 6)]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[
					PlannedActivity(time=f"{8 + i:02d}:00", kind="visit", title=f"Thăm {i}", place_ref=f"P{i}")
					for i in range(1, 6)
				],
			)
		]
	)

	fixed = fix_draft(draft, cands, prefs)
	visits = [a for a in fixed.days[0].activities if a.kind == "visit"]
	assert [a.place_ref for a in visits] == ["P1", "P2", "P3"]


def test_unknown_ref_kept_as_offlist(prefs):
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[
					PlannedActivity(time="09:00", kind="visit", title="Ghé quán X", place_ref="P99", place_name="Quán X"),
					PlannedActivity(time="10:00", kind="visit", title="Đi dạo", place_ref="P99"),
				],
			)
		]
	)

	fixed = fix_draft(draft, [], prefs)
	visits = [a for a in fixed.days[0].activities if a.kind == "visit"]
	assert visits[0].place_ref is None
	assert visits[0].place_name == "Quán X"
	assert visits[1].place_ref is None
	assert visits[1].place_name is None

	itinerary = draft_to_itinerary(fixed, [])
	it_visits = [a for a in itinerary.days[0].activities if not a.is_meal]
	assert it_visits[0].location == "Quán X"
	assert it_visits[1].location is None
	assert it_visits[1].title == "Đi dạo"


def test_messy_times(prefs):
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[
					PlannedActivity(time="09:45", kind="breakfast", title="Ăn sáng"),
					PlannedActivity(time="07h30", kind="visit", title="Sớm"),
					PlannedActivity(time="25:00", kind="visit", title="Sai giờ"),
					PlannedActivity(time="", kind="visit", title="Trống giờ"),
				],
			)
		]
	)

	fixed = fix_draft(draft, [], prefs)
	itinerary = draft_to_itinerary(fixed, [])
	acts = itinerary.days[0].activities

	breakfast = next(a for a in acts if a.title == "Ăn sáng")
	assert breakfast.start_time == time(7, 30)
	visits = [a for a in acts if not a.is_meal]
	assert [v.title for v in visits] == ["Sớm", "Sai giờ", "Trống giờ"]
	assert visits[0].start_time == time(7, 30)
	assert visits[1].start_time is None
	assert visits[2].start_time is None


def test_draft_to_itinerary_uses_candidate_coordinates():
	place = _place("pid-bk", "Bánh Khọt Gốc Vú Sữa", "food", rating=3.3, reviews=1800, lat=10.34, lon=107.08)
	cands = [Candidate(ref="P1", name="Bánh Khọt Gốc Vú Sữa", kind="food", place=place, meals=["breakfast"])]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Vũng Tàu",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng bánh khọt", place_ref="P1"),
				],
			)
		]
	)

	itinerary = draft_to_itinerary(draft, cands)
	act = itinerary.days[0].activities[0]
	assert act.lat == 10.34
	assert act.lon == 107.08
	assert act.place_id == "pid-bk"
	assert act.rating == 3.3
	assert act.reviews == 1800
	assert act.is_meal is True
	assert act.location == "Bánh Khọt Gốc Vú Sữa"


def test_render_raw_text_round_trips_through_parser():
	cands = [Candidate(ref="P1", name="Bánh Khọt Gốc Vú Sữa", kind="food", meals=["breakfast"])]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Khám phá biển",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng bánh khọt", place_ref="P1"),
					PlannedActivity(time="09:00", kind="visit", title="Dạo bãi Trước", place_name="Bãi Trước"),
					PlannedActivity(time="", kind="visit", title="Ngắm hoàng hôn"),
				],
			),
			PlannedDay(
				day=2,
				title="Về lại",
				activities=[
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa hải sản", place_name="Chợ Xóm Lưới"),
				],
			),
		]
	)

	itinerary = draft_to_itinerary(draft, cands)
	reparsed = parse_itinerary_text(render_raw_text(itinerary))

	assert len(reparsed.days) == len(itinerary.days)
	assert [len(d.activities) for d in reparsed.days] == [len(d.activities) for d in itinerary.days]


def test_fix_sorts_out_of_order_days_before_dedup(prefs):
	cands = [Candidate(ref="P5", name="Bạch Dinh", kind="sight")]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=2,
				title="D2",
				activities=[PlannedActivity(time="09:00", kind="visit", title="Thăm Bạch Dinh", place_ref="P5")],
			),
			PlannedDay(
				day=1,
				title="D1",
				activities=[PlannedActivity(time="09:00", kind="visit", title="Thăm Bạch Dinh", place_ref="P5")],
			),
		]
	)

	fixed = fix_draft(draft, cands, prefs)

	assert [d.day for d in fixed.days] == [1, 2]
	assert [a.place_ref for a in fixed.days[0].activities if a.kind == "visit"] == ["P5"]
	assert [a.place_ref for a in fixed.days[1].activities if a.kind == "visit"] == []


def test_duplicate_meal_without_replacement_clears_place_name_dish_and_title(prefs):
	cands = [Candidate(ref="P3", name="Cơm Tấm A", kind="food", meals=["lunch"], dish="cơm tấm")]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[
					PlannedActivity(
						time="12:00",
						kind="lunch",
						title="Ăn trưa cơm tấm",
						place_ref="P3",
						place_name="Cơm Tấm A",
						dish="cơm tấm",
					)
				],
			),
			PlannedDay(
				day=2,
				title="D2",
				activities=[
					PlannedActivity(
						time="12:00",
						kind="lunch",
						title="Ăn trưa cơm tấm",
						place_ref="P3",
						place_name="Cơm Tấm A",
						dish="cơm tấm",
					)
				],
			),
		]
	)

	fixed = fix_draft(draft, cands, prefs)
	day2_lunch = next(a for a in fixed.days[1].activities if a.kind == "lunch")

	assert day2_lunch.place_ref is None
	assert day2_lunch.place_name is None
	assert day2_lunch.dish is None
	assert day2_lunch.title == "Ăn trưa"


def test_breakfast_swap_clears_stale_dish_when_replacement_has_no_dish(prefs):
	cands = [
		Candidate(ref="P1", name="Phở Bình", kind="food", meals=["breakfast"], dish=""),
		Candidate(ref="P2", name="Lẩu Cá Đuối", kind="food", meals=["dinner"], dish="lẩu cá đuối"),
	]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[
					PlannedActivity(
						time="07:30",
						kind="breakfast",
						title="Ăn sáng lẩu cá đuối",
						place_ref="P2",
						dish="lẩu cá đuối",
					)
				],
			)
		]
	)

	fixed = fix_draft(draft, cands, prefs)
	breakfast = next(a for a in fixed.days[0].activities if a.kind == "breakfast")

	assert breakfast.place_ref == "P1"
	assert breakfast.dish is None
	assert breakfast.title == "Ăn sáng tại Phở Bình"


def test_candidates_merge_catalog_meals():
	resolved_place = _place("pid-1", "Phở Ngon", "food", mentions=2)
	resolved_place.meals = ["breakfast"]
	catalog_only = _place("pid-2", "Bún Đậu", "food", mentions=1)
	catalog_only.meals = ["lunch", "dinner"]
	findings = ResearchFindings(
		places=[
			ResearchPlace(name="Phở Ngon", kind="food", meals=["lunch"]),
		]
	)

	candidates = build_candidates(
		[resolved_place, catalog_only],
		findings,
		{"Phở Ngon": resolved_place},
	)

	assert candidates[0].meals == ["breakfast", "lunch"]
	assert candidates[1].meals == ["lunch", "dinner"]
