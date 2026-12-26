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
		== "P3 | Bánh Khọt Gốc Vú Sữa | food | ★ 3.3 (1.8k) | nhắc 2 | bữa: sáng | món: bánh khọt | Ngon nổi tiếng"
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


def test_assign_zones_is_deterministic_and_formats_zone_and_distance():
	from travel_agent.services.plan_builder import (
		assign_zones,
		format_candidates,
		format_zones,
	)

	cands = [
		Candidate(ref="P1", name="Bãi Trước", kind="sight", place=_place("p1", "Bãi Trước", "sight", lat=10.345, lon=107.078, reviews=1000)),
		Candidate(ref="P2", name="Bạch Dinh", kind="sight", place=_place("p2", "Bạch Dinh", "sight", lat=10.348, lon=107.072, reviews=900)),
		Candidate(ref="P3", name="Bãi Sau", kind="sight", place=_place("p3", "Bãi Sau", "sight", lat=10.338, lon=107.092, reviews=800)),
		Candidate(ref="P4", name="Hồ Đá Xanh", kind="sight", place=_place("p4", "Hồ Đá Xanh", "sight", lat=10.525, lon=107.185, reviews=2000)),
		Candidate(ref="P5", name="Đồi Cừu", kind="sight", place=_place("p5", "Đồi Cừu", "sight", lat=10.530, lon=107.190, reviews=1500)),
	]
	first = assign_zones(cands, num_days=2)
	second = assign_zones(cands, num_days=2)
	assert [(c.ref, c.zone, c.distance_km) for c in first] == [
		(c.ref, c.zone, c.distance_km) for c in second
	]
	by_name = {c.name: c for c in first}
	assert by_name["Bãi Trước"].zone == by_name["Bạch Dinh"].zone
	assert by_name["Hồ Đá Xanh"].zone == by_name["Đồi Cừu"].zone
	assert by_name["Hồ Đá Xanh"].zone != by_name["Bãi Trước"].zone

	formatted = format_candidates(first)
	assert "khu A" in formatted
	assert "cách trung tâm " in formatted
	zones_text = format_zones(first)
	assert "Hồ Đá Xanh" in zones_text and "Đồi Cừu" in zones_text
	assert "cách trung tâm ~" in zones_text


def test_split_far_candidates_excludes_far_unless_named_and_build_options():
	from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay
	from travel_agent.services.plan_builder import (
		FAR_KM,
		assign_zones,
		build_options,
		split_candidates_by_distance,
	)

	assert FAR_KM == 15
	cands = [
		Candidate(ref="P1", name="Bãi Trước", kind="sight", place=_place("p1", "Bãi Trước", "sight", lat=10.345, lon=107.078, rating=4.5, reviews=500)),
		Candidate(ref="P2", name="Bạch Dinh", kind="sight", place=_place("p2", "Bạch Dinh", "sight", lat=10.348, lon=107.072, rating=4.6, reviews=900)),
		Candidate(ref="P3", name="Cà phê Biển", kind="cafe", place=_place("p3", "Cà phê Biển", "cafe", lat=10.342, lon=107.081, rating=4.8, reviews=400)),
		Candidate(ref="P4", name="Bánh Khọt", kind="food", place=_place("p4", "Bánh Khọt", "food", lat=10.344, lon=107.082, rating=4.9, reviews=3000)),
		Candidate(ref="P5", name="Hồ Đá Xanh", kind="sight", place=_place("p5", "Hồ Đá Xanh", "sight", lat=10.585, lon=107.250, rating=4.2, reviews=2000)),
	]
	zoned = assign_zones(cands, num_days=2)

	sched, far = split_candidates_by_distance(zoned, request_text="Vũng Tàu")
	assert [c.name for c in far] == ["Hồ Đá Xanh"]
	assert "Hồ Đá Xanh" not in [c.name for c in sched]

	sched_named, far_named = split_candidates_by_distance(zoned, request_text="Vũng Tàu, Hồ Đá Xanh")
	assert far_named == []
	assert "Hồ Đá Xanh" in [c.name for c in sched_named]

	it = Itinerary(
		days=[
			ItineraryDay(
				1,
				activities=[
					ItineraryActivity(1, "Tham quan Bãi Trước", location="Bãi Trước", place_id="p1"),
				],
			)
		]
	)
	options = build_options(it, zoned)
	opt_names = [o.name for o in options]
	# Far place comes first, scheduled p1 excluded, food p4 excluded, best unused sight/cafe included.
	assert opt_names[0] == "Hồ Đá Xanh"
	assert "Bãi Trước" not in opt_names
	assert "Bánh Khọt" not in opt_names
	assert "Cà phê Biển" in opt_names
	assert "Bạch Dinh" in opt_names
	assert options[0].distance_km is not None and options[0].distance_km > FAR_KM


def test_draft_to_itinerary_copies_thumbnail_and_category():
	place = _place("pid-bk", "Bánh Khọt Gốc Vú Sữa", "food", rating=4.2, reviews=1800, lat=10.34, lon=107.08)
	place.thumbnail = "https://example.com/bk.jpg"
	cands = [Candidate(ref="P1", name="Bánh Khọt Gốc Vú Sữa", kind="food", place=place, meals=["breakfast"])]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Bãi Trước",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng bánh khọt", place_ref="P1"),
				],
			)
		]
	)
	itinerary = draft_to_itinerary(draft, cands)
	act = itinerary.days[0].activities[0]
	assert act.thumbnail == "https://example.com/bk.jpg"
	assert act.category == "food"


def test_clean_day_title_and_draft_to_itinerary_strip_zone_prefix():
	from travel_agent.services.plan_builder import clean_day_title

	assert clean_day_title("Khu A - Bãi Trước và Bạch Dinh") == "Bãi Trước và Bạch Dinh"
	assert clean_day_title("Khu B–Núi Nhỏ") == "Núi Nhỏ"
	assert clean_day_title("khu C: Hồ Đá Xanh") == "Hồ Đá Xanh"
	assert clean_day_title("Bãi Sau + Hải Đăng") == "Bãi Sau + Hải Đăng"

	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Khu A - Bãi Trước và Bạch Dinh",
				activities=[PlannedActivity(time="08:00", kind="visit", title="Dạo biển")],
			)
		]
	)
	it = draft_to_itinerary(draft, [])
	assert it.days[0].title == "Bãi Trước và Bạch Dinh"


def test_max_option_km_drops_other_province_places_and_keeps_15_to_60():
	from travel_agent.models.itinerary import Itinerary
	from travel_agent.services.plan_builder import (
		MAX_OPTION_KM,
		build_options,
		split_candidates_by_distance,
	)

	assert MAX_OPTION_KM == 60
	cands = [
		Candidate(ref="P1", name="Bãi Trước", kind="sight", place=_place("p1", "Bãi Trước", "sight", lat=10.345, lon=107.078), distance_km=1.2),
		Candidate(ref="P2", name="Hồ Đá Xanh", kind="sight", place=_place("p2", "Hồ Đá Xanh", "sight", lat=10.520, lon=107.180), distance_km=28.0),
		Candidate(ref="P3", name="Hồ Đá Đồi Tà Pạ", kind="sight", place=_place("p3", "Hồ Đá Đồi Tà Pạ", "sight", lat=10.41, lon=105.00), distance_km=229.0),
	]
	sched, far = split_candidates_by_distance(cands, request_text="Vũng Tàu")
	assert [c.name for c in sched] == ["Bãi Trước"]
	assert [c.name for c in far] == ["Hồ Đá Xanh"]

	options = build_options(Itinerary(), cands)
	# Far 15-60 km option comes first, unscheduled nearby sight stays, 229 km place is dropped.
	assert [o.name for o in options] == ["Hồ Đá Xanh", "Bãi Trước"]
	assert "Hồ Đá Đồi Tà Pạ" not in [o.name for o in options]


def test_famous_sights_out_of_town_are_planned_only_where_little_is_near():
	from travel_agent.services.plan_builder import famous_far_sights

	def sight(name, km, rating=None):
		return Candidate(name, name, "sight", place=_place(name, name, "sight", rating=rating), distance_km=km)

	near = [sight("Chợ Đông Hà", 1), sight("Công viên", 2)]
	far = [sight("Địa đạo Vịnh Mốc", 26), sight("Đảo Cồn Cỏ", 46), sight("Hồ Lạ", 20)]
	famous = {"cho dong ha", "dia dao vinh moc", "dao con co"}
	assert [cand.name for cand in famous_far_sights(near, far, famous, enough=6)] == ["Địa đạo Vịnh Mốc"]
	# A rating also says that a sight is a good one; "Công viên" has neither.
	assert famous_far_sights([*near, sight("Thành cổ", 3, rating=4.6)], far, famous, enough=2) == []
	assert famous_far_sights(near, far, set(), enough=6) == []


def test_draft_to_itinerary_copies_sanitized_prices_and_ignores_catalog_price():
	place = _place("pid-bk", "Bánh Khọt Gốc Vú Sữa", "food", lat=10.34, lon=107.08)
	place.price = "PKR 99999"
	cands = [Candidate(ref="P1", name="Bánh Khọt Gốc Vú Sữa", kind="food", place=place, meals=["breakfast"])]
	formatted = format_candidates(cands)
	assert "PKR" not in formatted
	assert "99999" not in formatted

	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="Bãi Trước",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng", place_ref="P1", price_min=60_000, price_max=40_000),
					PlannedActivity(time="09:00", kind="visit", title="Bãi Sau", price_min=0, price_max=0),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa", price_min=-500, price_max=15_000_000),
				],
			)
		]
	)
	it = draft_to_itinerary(draft, cands)
	acts = it.days[0].activities
	assert (acts[0].price_min, acts[0].price_max) == (40_000, 60_000)
	assert (acts[1].price_min, acts[1].price_max) == (0, 0)
	assert (acts[2].price_min, acts[2].price_max) == (None, None)


def test_fix_draft_clears_price_when_replacing_breakfast_or_duplicate_meal(prefs):
	cands = [
		Candidate(ref="P1", name="Phở Bình", kind="food", meals=["breakfast"]),
		Candidate(ref="P2", name="Lẩu Cá Đuối", kind="food", meals=["dinner"]),
		Candidate(ref="P3", name="Hải Sản A", kind="food", meals=["lunch"]),
		Candidate(ref="P4", name="Hải Sản B", kind="food", meals=["lunch"]),
		Candidate(ref="P5", name="Bánh Mì Chảo", kind="food", meals=["breakfast"]),
	]
	draft = PlanDraft(
		days=[
			PlannedDay(
				day=1,
				title="D1",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng lẩu", place_ref="P2", price_min=200_000, price_max=300_000),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa", place_ref="P3", price_min=100_000, price_max=150_000),
				],
			),
			PlannedDay(
				day=2,
				title="D2",
				activities=[
					PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng bánh mì", place_ref="P5", price_min=30_000, price_max=40_000),
					PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa", place_ref="P3", price_min=100_000, price_max=150_000),
				],
			),
		]
	)
	fixed = fix_draft(draft, cands, prefs)
	d1_bf = next(a for a in fixed.days[0].activities if a.kind == "breakfast")
	d1_lu = next(a for a in fixed.days[0].activities if a.kind == "lunch")
	d2_lu = next(a for a in fixed.days[1].activities if a.kind == "lunch")

	assert d1_bf.place_ref == "P1"
	assert (d1_bf.price_min, d1_bf.price_max) == (None, None)
	assert d1_lu.place_ref == "P3"
	assert (d1_lu.price_min, d1_lu.price_max) == (100_000, 150_000)
	assert d2_lu.place_ref == "P4"
	assert (d2_lu.price_min, d2_lu.price_max) == (None, None)


# ---------- flight times ----------


def _flying(**kwargs):
	return TravelPreferences("Singapore", kwargs.pop("num_days", 3), date(2027, 1, 1), **kwargs)


def _full_day(day):
	return PlannedDay(
		day=day,
		title="",
		activities=[
			PlannedActivity(time="07:30", kind="breakfast", title="Ăn sáng"),
			PlannedActivity(time="09:00", kind="visit", title=f"Sáng {day}"),
			PlannedActivity(time="12:00", kind="lunch", title="Ăn trưa"),
			PlannedActivity(time="14:00", kind="visit", title=f"Chiều {day}"),
			PlannedActivity(time="18:30", kind="dinner", title="Ăn tối"),
		],
	)


def _times(fixed):
	return [[act.time for act in day.activities] for day in fixed.days]


def test_day_window():
	prefs = _flying(arrive_time=time(10, 30), leave_time=time(15, 0))
	assert [prefs.day_window(day) for day in (1, 2, 3)] == [(750, 1440), (0, 1440), (0, 720)]
	assert _flying(num_days=1, arrive_time=time(6, 0), leave_time=time(22, 0)).day_window(1) == (480, 1140)
	assert _flying().day_window(1) == (0, 1440)


def test_arrival_and_departure_days_are_lighter():
	draft = PlanDraft(days=[_full_day(day) for day in (1, 2, 3)])
	fixed = fix_draft(draft, [], _flying(arrive_time=time(10, 30), leave_time=time(15, 0)))
	assert _times(fixed) == [["14:00", "18:30"], ["07:30", "09:00", "12:00", "14:00", "18:30"], ["07:30", "09:00"]]


def test_a_missing_meal_is_only_added_when_there_is_time_for_it():
	draft = PlanDraft(days=[PlannedDay(day=1, title="", activities=[PlannedActivity(time="14:00", kind="visit", title="A")])])
	assert _times(fix_draft(draft, [], _flying(num_days=1, arrive_time=time(10, 30)))) == [["14:00", "18:30"]]


def test_a_day_without_any_time_left_is_empty():
	prefs = _flying(num_days=2, arrive_time=time(23, 30), leave_time=time(1, 0))
	assert _times(fix_draft(PlanDraft(days=[_full_day(1), _full_day(2)]), [], prefs)) == [[], []]


def test_an_empty_day_is_only_a_problem_when_there_was_time():
	draft = PlanDraft(days=[PlannedDay(day=1, title="", activities=[]), _full_day(2)])
	assert draft_problems(draft, 2)
	assert draft_problems(draft, 2, _flying(num_days=2, leave_time=time(9, 0)))
	assert draft_problems(draft, 2, _flying(num_days=2, arrive_time=time(23, 30))) is None
