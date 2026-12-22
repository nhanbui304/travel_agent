from travel_agent.models.llm_schemas import PlanDraft, ResearchFindings


def test_plan_draft_parses_minimal_json():
	draft = PlanDraft.model_validate_json(
		'{"days":[{"day":1,"title":"t","activities":[{"time":"07:30","kind":"breakfast","title":"Ăn sáng","place_ref":"P1"}]}]}'
	)
	act = draft.days[0].activities[0]
	assert act.place_ref == "P1"
	assert act.price_min is None
	assert act.price_max is None


def test_planned_activity_price_fields_and_vietnamese_descriptions():
	from travel_agent.models.llm_schemas import PlannedActivity

	act = PlannedActivity(
		time="07:30",
		kind="breakfast",
		title="Ăn sáng phở",
		price_min=40_000,
		price_max=60_000,
	)
	assert act.price_min == 40_000
	assert act.price_max == 60_000
	assert "loại tiền" in (PlannedActivity.model_fields["price_min"].description or "")
	assert "miễn phí" in (PlannedActivity.model_fields["price_max"].description or "").lower()


def test_research_findings_defaults_empty():
	findings = ResearchFindings()
	assert findings.places == []
	assert findings.tips == []
