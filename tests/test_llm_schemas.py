from travel_agent.models.llm_schemas import PlanDraft, ResearchFindings


def test_plan_draft_parses_minimal_json():
	draft = PlanDraft.model_validate_json(
		'{"days":[{"day":1,"title":"t","activities":[{"time":"07:30","kind":"breakfast","title":"Ăn sáng","place_ref":"P1"}]}]}'
	)
	assert draft.days[0].activities[0].place_ref == "P1"


def test_research_findings_defaults_empty():
	findings = ResearchFindings()
	assert findings.places == []
	assert findings.tips == []
