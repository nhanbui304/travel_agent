# Lite-first Structured Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> **This repo's execution:** the plan is run through `/delegate`. agy `gemini-helium-xhigh` implements; agy `gemini-4-neon-high` reviews in a new conversation; Claude does the final verification. agy never commits: each task ends at a green test checkpoint, and Claude commits after review.

**Goal:** Plan a trip with 2 structured LLM calls on `gemini-3.5-flash-lite` (research extraction and plan) instead of 4–6 free-text calls. Breakfast slots get breakfast places. Fall back to `gemma-4-31b-it` when lite's quota runs out.

**Architecture:**
- **Research.** Code runs 3 Tavily searches in parallel. One `output_schema` call extracts `ResearchFindings` (places with meal tags and sources).
- **collect_places.** Merges the Google Maps catalog with the extracted places into `Candidate`s with refs `P1…Pn`.
- **Planning.** One `output_schema` call returns a `PlanDraft` that references candidates by ref. Deterministic Python rules fix it (meal times, breakfast, duplicates, pace) and convert it to the existing `Itinerary`.
- **LLM layer.** `StructuredLLM` owns retries, deadlines, the JSON-mode fallback and the Gemma fallback.

**Tech Stack:** Python 3.11+, agno 3.3.2 (`Agent(output_schema=…)`), pydantic v2, openai client (`httpx2`), tavily-python `TavilyClient`, LangGraph, Streamlit, pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-lite-structured-pipeline-design.md`

## Global Constraints
- **No new dependencies.** Tests are offline: fake agents, fake Tavily, fake stores. No test may hit the network.
- **Secrets:** never print, log or write API keys. Do not edit `.env`, `tests/test_web_content_service.py` or `.claude/`. Do not commit, push or deploy.
- **Test command:** `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q`. The baseline before this work is `115 passed, 3 xfailed`.
- **Model defaults:**
  - primary model default `gemini-3.5-flash-lite`;
  - fallback `LLM_FALLBACK_MODEL` default `gemma-4-31b-it`; an empty value disables it;
  - the fallback is used only when the run's `llm_base_url` contains `generativelanguage.googleapis.com`.
- **Fallback triggers:**
  - 429 / `RESOURCE_EXHAUSTED` / quota errors → switch to the fallback for the rest of the run;
  - transient errors with all primary retries used → one fallback attempt for that call;
  - 400/401/403/404/413/422 and auth errors fail fast, with no retry and no fallback;
  - HTTP 400 mentioning `response_format` / `json_schema` / `schema` → retry that call once with agno `use_json_mode=True`.
- **Retries:** fresh runs with backoff 5 s, 10 s, 20 s (4 attempts on the primary model).
- **Deadlines (read timeout per call):**
  - extraction: `LLM_EXTRACT_TIMEOUT` = 45;
  - planning: `LLM_PLAN_TIMEOUT` = 60;
  - fallback model: `LLM_FALLBACK_TIMEOUT` = 180;
  - connect/write/pool: `LLM_TIMEOUT` = 90;
  - `llm_max_tokens` default becomes 8192.
- **Calls per run:** 2 LLM calls normally, plus 1 retry only when the plan is invalid. No LLM tool calls and no streaming anywhere.
- **Breakfast rule:** if an unused candidate tagged `breakfast` exists, a breakfast slot must use one. Rank: mentions desc, then rating desc, then reviews desc.
- **Pace limits:** visits per day are capped at `PACE_STOPS[pace][1]`; extras are dropped from the end of the day.
- **Fallback notice:** the UI shows the exact text `⚠️ Gemini Lite đã hết lượt, đang dùng Gemma (chậm hơn)`.
- **Removals:**
  - the `fetch_sources` graph node goes; `web_content_service.py` stays in the repo;
  - `parse_itinerary_text` stays, because phase D reuses it;
  - meal tags are not persisted to Supabase.

## Review Focus
1. **Tavily fails or returns nothing.** The run continues on catalog places only, with no extraction LLM call (test in Task 3).
2. **No candidates at all** (BYOK without SerpAPI, and Tavily empty). The planner still returns a plan using `place_name`, and activities keep their names for ORS geocoding (test in Task 6).
3. **The model references an unknown ref** such as `P99`, or a ref and a name together. The activity is kept, treated as off-list using its `place_name` or else its title, and nothing crashes (test in Task 5).
4. **Messy times** from the model (`7:30`, `07h30`, empty, `25:00`). Meals always end at the user's meal times; a visit with an unparseable time keeps its position with `start_time=None` (test in Task 5).
5. **Long trips** (7 days) where JSON gets truncated or fails validation. That counts as an invalid result: one retry call, then a clear `ValueError("LLM không trả về lịch trình hợp lệ…")`, never a partial silent plan (tests in Tasks 2 and 6).

---

### Task 1: Schemas and settings

**Files:**
- Create: `src/travel_agent/models/llm_schemas.py`
- Modify: `src/travel_agent/config/settings.py`, `.env.example`, `README.md` (the LLM settings lines)
- Test: `tests/test_llm_schemas.py`, `tests/test_settings.py`

**Interfaces:**
- **Produces:**
  - `MealKind = Literal["breakfast", "lunch", "dinner"]`;
  - `ResearchPlace(BaseModel)`: `name: str`, `kind: Literal["sight","food","cafe"]`, `meals: list[MealKind] = []`, `dish: str = ""`, `why: str = ""`, `source_url: str = ""`;
  - `ResearchFindings(BaseModel)`: `places: list[ResearchPlace] = []`, `tips: list[str] = []`;
  - `PlannedActivity(BaseModel)`: `time: str` ("HH:MM"), `kind: Literal["breakfast","lunch","dinner","visit"]`, `title: str`, `place_ref: str | None = None`, `place_name: str | None = None`, `dish: str | None = None`;
  - `PlannedDay(BaseModel)`: `day: int`, `title: str`, `activities: list[PlannedActivity]`;
  - `PlanDraft(BaseModel)`: `days: list[PlannedDay]`;
  - every field carries a short `Field(description=…)` in Vietnamese or English (shown to the model);
  - `Settings` fields `llm_fallback_model: str = "gemma-4-31b-it"`, `llm_extract_timeout: float = 45`, `llm_plan_timeout: float = 60`, `llm_fallback_timeout: float = 180`, `llm_max_tokens: int = 8192`, loaded from `LLM_FALLBACK_MODEL`, `LLM_EXTRACT_TIMEOUT`, `LLM_PLAN_TIMEOUT`, `LLM_FALLBACK_TIMEOUT`, `LLM_MAX_TOKENS`;
  - the uncommitted `llm_idle_timeout` field and the `LLM_IDLE_TIMEOUT` env line are removed.

- [ ] **Step 1: Write failing tests.**
  - `test_plan_draft_parses_minimal_json`: `PlanDraft.model_validate_json('{"days":[{"day":1,"title":"t","activities":[{"time":"07:30","kind":"breakfast","title":"Ăn sáng","place_ref":"P1"}]}]}')` has `days[0].activities[0].place_ref == "P1"`.
  - `test_research_findings_defaults_empty`: `ResearchFindings()` gives `places == []` and `tips == []`.
  - `test_settings_llm_defaults` in `tests/test_settings.py`: `Settings()` gives `llm_fallback_model == "gemma-4-31b-it"`, `llm_extract_timeout == 45`, `llm_plan_timeout == 60`, `llm_fallback_timeout == 180`, `llm_max_tokens == 8192`.
  - `test_settings_load_reads_fallback_env`: monkeypatch `LLM_FALLBACK_MODEL=""` → `Settings.load().llm_fallback_model == ""`. Note that `_get_setting` treats `""` as missing, so add a way to disable it: read with `os.environ.get` when the variable is present.
- [ ] **Step 2:** Run `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q tests/test_llm_schemas.py tests/test_settings.py`. Expected: FAIL (module or fields missing).
- [ ] **Step 3:** Implement the models and settings above. Update `.env.example` and README with the 4 new variables and a one-line comment each, and remove `LLM_IDLE_TIMEOUT`.
- [ ] **Step 4:** Run the same command. Expected: PASS. Then run the full suite. Tests that still reference `llm_idle_timeout` may fail; Task 2 rewrites them.

### Task 2: StructuredLLM (retries, deadlines, JSON mode, Gemma fallback)

**Files:**
- Modify: `src/travel_agent/agents/llm.py`. Replace `run_agent` and keep `CompatibleOpenAIChat` and `create_chat_model`.
- Test: `tests/test_llm.py` (rewrite).

**Interfaces:**
- **Consumes:** `Settings` (Task 1).
- **Produces:**
  - `create_chat_model(config: Settings, model_id: str | None = None, read_timeout: float | None = None) -> OpenAIChat`:
    - the timeout tuple is `(config.llm_timeout, read_timeout or config.llm_plan_timeout, config.llm_timeout, config.llm_timeout)`;
    - `reasoning_effort="none"` only when the model id starts with `gemini`;
    - `max_retries=0`, `retries=0`.
  - `CompatibleOpenAIChat` overrides `invoke`, so a raised `ModelProviderError` gets its message prefixed `HTTP {status_code}: ` whenever a status code is known.
  - `classify_error(text: str) -> Literal["quota","schema","client","transient"]`, checked in this order:
    - quota = `429` / `RESOURCE_EXHAUSTED` / `quota`;
    - schema = `400` together with `response_format` / `json_schema` / `schema`;
    - client = `\b(400|401|403|404|413|422)\b` / `PERMISSION_DENIED` / `UNAUTHENTICATED` / `INVALID_ARGUMENT` / `api key`;
    - anything else = transient.
  - `class StructuredLLM`:
    - `__init__(self, config: Settings, sleep=time.sleep)`;
    - attributes `used_fallback: bool` (False) and `json_mode: bool` (False);
    - `run(self, prompt: str, schema: type[T], *, step: str, deadline: float, description: str = "", instructions: Sequence[str] = ()) -> T`;
    - `reset(self) -> None` clears `used_fallback` and `json_mode`.
- **Behaviour of `run`:**
  1. Each attempt builds a fresh `agno.agent.Agent(model=create_chat_model(...), description=..., instructions=list(instructions), output_schema=schema, use_json_mode=self.json_mode)` and calls `.run(prompt, stream=False)`.
  2. **Success** = `status != error` and the content is a `schema` instance; a `str` content goes through `schema.model_validate_json`. A validation failure counts as `transient`.
  3. **Error text** = `RunOutput.content`, or the exception text. A captured `RunErrorEvent` message is never overwritten by empty content.
  4. **Primary:** up to 4 attempts with sleeps 5, 10, 20.
     - `schema` → set `json_mode=True` and retry immediately; this does not count as an attempt and happens at most once.
     - `client` → raise.
     - `quota` → if the fallback is available, set `used_fallback=True` and go to the fallback.
     - `transient` with attempts used up → go to the fallback once if available.
  5. **Fallback:** model `config.llm_fallback_model`, deadline `config.llm_fallback_timeout`, 2 attempts with a 5 s sleep. Once `used_fallback` is True, later `run` calls go straight to the fallback.
  6. **Final failure:** `RuntimeError(f"Bước {step} lỗi khi gọi LLM: {last_error}")`.
  - Fallback available = `config.llm_fallback_model` is non-empty and `"generativelanguage.googleapis.com"` is in `config.llm_base_url`.

- [ ] **Step 1: Write failing tests** with a fake agent factory. Monkeypatch `travel_agent.agents.llm.Agent` with a class whose `run` pops scripted outcomes and records `model.id` and `use_json_mode`.
  - `test_run_returns_schema_instance`: the first outcome is a completed `RunOutput(content=PlanDraft(days=[]))`; the result is that instance; 1 call.
  - `test_run_validates_string_content`: the content is a JSON string → a `PlanDraft` is returned.
  - `test_transient_retries_with_backoff`: the outcomes are error `"HTTP 503: overloaded"`, an exception `httpx.ReadTimeout`, then a completed result. Sleeps are `[5, 10]`; 3 calls; every model id is `gemini-3.5-flash-lite`.
  - `test_client_error_not_retried`: `"HTTP 401: invalid key"` → `RuntimeError` matching `401`; 1 call.
  - `test_error_event_message_kept`: an error `RunOutput` with empty content after a `RunErrorEvent("HTTP 403: denied")` → the `RuntimeError` message contains `403`.
  - `test_quota_switches_to_gemma_for_rest_of_run`:
    - the first call returns `"HTTP 429: RESOURCE_EXHAUSTED"`, then completed;
    - result OK, `used_fallback is True`, and the second call's model id is `gemma-4-31b-it` with read timeout 180;
    - a following `run` uses `gemma-4-31b-it` on its first call.
  - `test_transient_exhausted_tries_fallback_once`: 4 × 503, then completed → result OK; the 5th call is on Gemma.
  - `test_no_fallback_for_other_base_url`: with `llm_base_url="https://api.openai.com/v1"` and 4 × 503 → `RuntimeError`; 4 calls.
  - `test_no_fallback_when_disabled`: `llm_fallback_model=""` and a 429 → `RuntimeError`.
  - `test_schema_error_switches_to_json_mode`: `"HTTP 400: Invalid response_format"` then completed → the second call has `use_json_mode=True`; no sleep.
  - `test_invalid_json_counts_as_transient`: the content is the string `'{"days": ['` (truncated), then a valid `PlanDraft` → 2 calls.
  - `test_chat_model_timeout_tuple`: `create_chat_model(Settings(llm_api_key="k"), "gemma-4-31b-it", 180).timeout == (90, 180, 90, 90)`, and `reasoning_effort` is None for Gemma and `"none"` for `gemini-3.5-flash-lite`.
- [ ] **Step 2:** Run `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q tests/test_llm.py`. Expected: FAIL.
- [ ] **Step 3:** Implement as specified. Log only the step name, the attempt number and the error class, never the key.
- [ ] **Step 4:** Run `tests/test_llm.py`. Expected: PASS.

### Task 3: Research service (Tavily in code + one extraction call)

**Files:**
- Create: `src/travel_agent/services/research_service.py`
- Modify: `src/travel_agent/prompts/researcher_prompts.py`
- Delete: `src/travel_agent/agents/researcher.py`, `tests/test_researcher.py`
- Test: `tests/test_research_service.py`

**Interfaces:**
- **Consumes:** `StructuredLLM.run` (Task 2) and `ResearchFindings` (Task 1).
- **Produces:**
  - `TAVILY_QUERIES: tuple[str, ...]` with exactly these 3 templates:
    - `"địa điểm tham quan nổi tiếng nhất {destination}"`
    - `"quán ăn ngon đặc sản {destination} ăn sáng ăn trưa ăn tối"`
    - `"kinh nghiệm du lịch {destination} {num_days} ngày lịch trình"`
  - `EXTRACT_DESCRIPTION: str` and `EXTRACT_INSTRUCTIONS: list[str]`;
  - `build_extract_prompt(destination: str, num_days: int, snippets_text: str) -> str`;
  - `@dataclass SourceSnippet(title: str, url: str, content: str)`;
  - `search_sources(destination: str, num_days: int, api_key: str, client_factory=TavilyClient) -> list[SourceSnippet]`:
    - runs the 3 queries in a `ThreadPoolExecutor` with `search_depth="basic"`, `max_results=5`;
    - trims content to 1200 chars and dedupes by url;
    - a failing query is logged (class name only) and skipped;
    - an empty `api_key` returns `[]`.
  - `extract_findings(llm: StructuredLLM, destination: str, num_days: int, snippets: list[SourceSnippet]) -> ResearchFindings`:
    - returns `ResearchFindings()` without calling the LLM when `snippets` is empty;
    - otherwise one `llm.run(..., ResearchFindings, step="nghiên cứu", deadline=config.llm_extract_timeout)`;
    - drops places with an empty name and caps the result at 30 places and 5 tips.
- **Instructions content (pin these rules):**
  - use only names that appear in the sources, never invent one;
  - Vietnamese text;
  - `meals` lists only the meals a food place is really known for (breakfast spots such as bánh khọt, phở, bánh mì, bún riêu get `breakfast`);
  - `why` is at most 1 sentence;
  - `source_url` is copied from the snippet.

- [ ] **Step 1: Write failing tests.**
  - `test_search_sources_runs_three_queries_and_dedupes`: a fake client records queries and returns the same url twice → 3 queries containing "Vũng Tàu", and the snippets are deduped.
  - `test_search_sources_skips_failing_query`: one query raises → the other results are still returned.
  - `test_search_sources_without_key_returns_empty`.
  - `test_extract_findings_skips_llm_when_no_snippets`: the fake LLM's `run` raises if called → returns empty findings. *(Review Focus 1)*
  - `test_extract_findings_calls_llm_once_with_snippets`: the fake LLM returns 35 places, 2 of them with an empty name → 30 kept, no empty names, step `"nghiên cứu"`, and the prompt contains each snippet url.
- [ ] **Step 2:** Run `tests/test_research_service.py`. Expected: FAIL.
- [ ] **Step 3:** Implement; delete the researcher agent module and its test.
- [ ] **Step 4:** Run `tests/test_research_service.py`. Expected: PASS.

### Task 4: Candidates and plan prompt

**Files:**
- Create: `src/travel_agent/services/plan_builder.py`, the candidate part
- Modify: `src/travel_agent/prompts/planner_prompts.py`:
  - keep `schedule_rules`, `PACE_LABELS`, `CANDIDATE_CATEGORIES`, `MAX_CANDIDATES_PER_CATEGORY`;
  - remove `PLANNER_REQUEST`, `PLANNER_REPAIR_REQUEST`, `PLANNER_CLEANUP_REQUEST`, `format_candidate_places`, `build_planner_prompt`, `build_repair_prompt`.
- Delete: `src/travel_agent/agents/planner.py`
- Test: `tests/test_plan_builder.py`; update `tests/test_planner_prompts.py`

**Interfaces:**
- **Consumes:** `Place` and `normalize_name` (existing), and `ResearchFindings` / `ResearchPlace`.
- **Produces:**
  - `@dataclass Candidate`: `ref: str`, `name: str`, `kind: str`, `place: Place | None`, `meals: list[str]`, `dish: str = ""`, `why: str = ""`, `source_url: str = ""`, `mentions: int = 0`, plus properties `rating` and `reviews` (taken from `place`, or None).
  - `build_candidates(catalog: list[Place], findings: ResearchFindings, resolved: dict[str, Place]) -> list[Candidate]`:
    - `resolved` maps a research place name to its Place, matched or looked up;
    - research places come first, in findings order: `place = resolved.get(name)`, `meals`/`dish`/`why`/`source_url` from the research, `mentions` from the place or 0;
    - then catalog places not already used (deduped by `place_id`), up to `MAX_CANDIDATES_PER_CATEGORY` per category, ranked mentions desc, rating desc, reviews desc, with `meals=[]`;
    - refs are `P1…Pn` in that order.
  - `format_candidates(candidates: list[Candidate]) -> str`: one line per candidate, `P3 | Bánh Khọt Gốc Vú Sữa | food | ⭐3.3 (1800) | nhắc 2 | bữa: sáng | món: bánh khọt | <why>`. Omit the parts that are empty; meal labels are sáng/trưa/tối.
  - `PLANNER_DESCRIPTION: str` and `PLANNER_INSTRUCTIONS: list[str]` in `planner_prompts.py`.
  - `build_plan_prompt(destination: str, num_days: int, schedule_rules_text: str, candidates_text: str, tips: list[str]) -> str`.
- **Rules the prompt must state:**
  - exactly `num_days` days numbered 1..n;
  - three meals per day at the given times;
  - visits within the pace;
  - reference places by `place_ref` from the list;
  - breakfast only at places marked `bữa: sáng` when any exist;
  - at most 1 off-list place per day, via `place_name`;
  - no place repeated in the trip;
  - natural Vietnamese titles, no English, no AM/PM;
  - group nearby places on the same day.
  - When `candidates_text` is empty, the prompt says to use real, well-known place names via `place_name`.

- [ ] **Step 1: Write failing tests.**
  - `test_build_candidates_research_first_then_catalog`:
    - findings with 2 places, one resolved to a catalog Place;
    - a catalog of 3 places including the resolved one;
    - expect 4 candidates with refs P1..P4, the research ones first, the resolved one carrying its `place` and meal tags, and no duplicate `place_id`.
  - `test_build_candidates_caps_catalog_per_category`: 30 catalog food places → 25 food candidates.
  - `test_format_candidates_line`: exact string for one food candidate with meals `["breakfast"]`, dish, rating 3.3, reviews 1800, mentions 2.
  - `test_plan_prompt_contains_rules`: the prompt contains `"3 ngày"` or the day count, `"bữa: sáng"`, `"place_ref"` and the schedule rules text.
  - `test_plan_prompt_without_candidates_uses_place_name`.
- [ ] **Step 2:** Run `tests/test_plan_builder.py tests/test_planner_prompts.py`. Expected: FAIL.
- [ ] **Step 3:** Implement. Replace tests in `test_planner_prompts.py` that target removed functions; keep the `schedule_rules` tests.
- [ ] **Step 4:** Run the same files. Expected: PASS.

### Task 5: Draft rules and conversion to Itinerary

**Files:**
- Modify: `src/travel_agent/services/plan_builder.py` (rules and conversion), `src/travel_agent/models/itinerary.py` (add `notices: list[str] = field(default_factory=list)` to `Itinerary`)
- Test: `tests/test_plan_builder.py`

**Interfaces:**
- **Consumes:** `Candidate` (Task 4), `PlanDraft` (Task 1), `TravelPreferences` (existing: `meal_times`, `pace`, `PACE_STOPS`).
- **Produces:**
  - `draft_problems(draft: PlanDraft, num_days: int) -> str | None`: a Vietnamese description of what is wrong (day numbers not exactly 1..num_days, or a day with no activities), else None.
  - `fix_draft(draft: PlanDraft, candidates: list[Candidate], preferences: TravelPreferences) -> PlanDraft`, returning a new draft. Rules, in order:
    1. An unknown `place_ref` becomes `None`; set `place_name` to the existing `place_name`, otherwise None (the title stays).
    2. Each day gets exactly one breakfast, one lunch and one dinner, with times forced to the user's meal times. A missing meal is inserted with the best unused food candidate for that meal; with none, it gets title `"Ăn sáng"` / `"Ăn trưa"` / `"Ăn tối"` and no place.
    3. **Breakfast:** if a breakfast ref is not tagged `breakfast` and an unused tagged candidate exists, use the best tagged one.
    4. **Duplicate ref across the trip:** keep the first use. A later visit is dropped; a later meal gets the next best unused food candidate for that meal (tagged for the meal first, then untagged; skip ones tagged without that meal); if there is none, the ref is cleared.
    5. **Pace:** visits per day are capped at `PACE_STOPS[pace][1]`, dropping from the end.
    6. **Times:** parse `HH:MM`, `H:MM`, `HHhMM`, `HH:MM:SS`; invalid or out of range gives no time. Sort a day by time, keeping activities without a time after their predecessor.
    - "Best" = mentions desc, rating desc, reviews desc. "Used" = any ref already placed anywhere in the trip.
  - `draft_to_itinerary(draft: PlanDraft, candidates: list[Candidate]) -> Itinerary`. Each activity becomes `ItineraryActivity`:
    - `day_number`, `title`, `start_time`;
    - `location` = candidate name, or `place_name`;
    - `is_meal` = `kind != "visit"`;
    - `lat`/`lon`/`place_id`/`rating`/`reviews` from `candidate.place` when present;
    - `description` = `f"{HH:MM} {title} | {location}"` (no `| location` when there is none).
    - `ItineraryDay.title` comes from the draft, and `raw_text = render_raw_text(itinerary)`.
  - `render_raw_text(itinerary: Itinerary) -> str`: lines `### Ngày N: <title>` then `HH:MM <title> | <location>`, matching what `parse_itinerary_text` accepts. Test the round trip.

- [ ] **Step 1: Write failing tests** with a `prefs` fixture: relaxed pace (2–3 visits), meals 07:30/12:00/18:30.
  - `test_draft_problems_wrong_day_count`: 2 days when 3 are expected → a string containing `"3"`; correct → None.
  - `test_fix_forces_meal_times_and_inserts_missing_meal`: a day with lunch at 11:15 and no dinner → lunch 12:00, and a dinner at 18:30 using the best dinner-capable candidate.
  - `test_breakfast_swapped_to_tagged_candidate`: breakfast ref P2 (lẩu, meals `["dinner"]`) while P1 (bánh khọt, `["breakfast"]`) is unused → breakfast uses P1.
  - `test_breakfast_kept_when_no_tagged_candidate_left`.
  - `test_duplicate_ref_across_days`: a visit P5 on days 1 and 2 → day 2's dropped. A meal P3 repeated → the second is replaced by another food candidate.
  - `test_pace_trims_extra_visits_from_end`: 5 visits with relaxed pace → the first 3 kept.
  - `test_unknown_ref_kept_as_offlist` *(Review Focus 3)*:
    - `place_ref="P99"`, `place_name="Quán X"` → `place_ref is None` and the location becomes `"Quán X"`;
    - `place_ref="P99"` with no name → the activity is kept, with location None.
  - `test_messy_times` *(Review Focus 4)*: a visit at `"07h30"` → 07:30; `"25:00"` and `""` → `start_time is None`, and the order is kept after the previous activity; meal times are forced regardless.
  - `test_draft_to_itinerary_uses_candidate_coordinates`: a ref to a candidate with a Place → `lat`/`lon`/`place_id`/`rating` copied and `is_meal` True for breakfast.
  - `test_render_raw_text_round_trips_through_parser`: `parse_itinerary_text(render_raw_text(it))` has the same day count and activity count.
- [ ] **Step 2:** Run `tests/test_plan_builder.py`. Expected: the new tests FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `tests/test_plan_builder.py`. Expected: PASS.

### Task 6: Wire the graph and UI

**Files:**
- Modify: `src/travel_agent/workflows/travel_graph.py`, `src/travel_agent/models/workflow_state.py`, `src/travel_agent/ui/streamlit_app.py`
- Test: `tests/test_travel_workflow.py`, `tests/test_places_catalog.py` (update), new `tests/test_structured_graph.py`

**Interfaces:**
- **Consumes:** everything above, plus the existing `match_place`, `MapsSearchService.lookup_place`, `_resolve_unmatched_places`, `_safe_store_call` and `places_store`.
- **Produces:**
  - **State:** `TravelWorkflowState` gets `research: ResearchFindings` and `candidates: list[Candidate]`. Remove `research_results`, `fetched_pages` and `candidate_places`. Any other node still reading them must be updated.
  - **`TravelGraph.__init__`:** creates `self.llm = StructuredLLM(config)` and no longer creates researcher/planner agents. `invoke` calls `self.llm.reset()` first.
  - **Graph edges:** `START → research → (route flights/hotels as before) → collect_places → plan_itinerary → optimize_routes → END`, with no `fetch_sources`.
  - **`_research`:** `search_sources` + `extract_findings` → `{"research": findings}`.
  - **`_collect_places`:**
    - catalog loop unchanged (it produces a `catalog: list[Place]`);
    - for each research place: `match_place(name, catalog, destination)`;
    - an unmatched place with a SerpAPI key goes to `lookup_place(name, city, kind, near=<median of catalog coords or None>)`, parallel with `max_workers=5`;
    - found places are upserted, and each research place with a Place and a `source_url` gets an `add_mentions([place_id], "web", source_url=...)`. Store errors go through `_safe_store_call`;
    - returns `{"candidates": build_candidates(catalog, findings, resolved)}`;
    - without a SerpAPI key: no catalog and no lookups, but the research places still become candidates without coordinates;
    - `_record_web_mentions` is removed.
  - **`_plan_itinerary`:**
    1. Build the prompt, then `draft = self.llm.run(prompt, PlanDraft, step="lập lịch", deadline=config.llm_plan_timeout, description=PLANNER_DESCRIPTION, instructions=PLANNER_INSTRUCTIONS)`.
    2. If `draft_problems` returns something, make one more call with the prompt plus `"\n\nLần trước bị lỗi: {problem}. Hãy sửa và trả lại toàn bộ lịch."`. If it is still a problem, raise `ValueError("LLM không trả về lịch trình hợp lệ: {problem}")`.
    3. Then `fix_draft` → `draft_to_itinerary` → `_resolve_unmatched_places(itinerary, destination, [c.place for c in candidates if c.place])` → set start_date, flights and hotels.
    4. If `self.llm.used_fallback`, append the notice text from Global Constraints to `itinerary.notices`.
  - **Removed:** `needs_itinerary_cleanup` usage, `_planner_context`, `_fetch_sources` and `RESEARCH_REQUEST` usage.
  - **UI:** `STEP_LABELS` loses `fetch_sources`; `_render_itinerary` shows each `itinerary.notices` entry with `st.warning` under the subheader.

- [ ] **Step 1: Write failing tests** in `tests/test_structured_graph.py`. Build the graph with `object.__new__(TravelGraph)` plus a fake `llm` with scripted returns, `InMemoryPlacesStore`, and monkeypatched `search_sources` / `MapsSearchService`.
  - `test_full_run_makes_two_llm_calls`:
    - findings with 2 places, a valid 1-day draft referencing P1 for breakfast;
    - `invoke` returns an Itinerary whose breakfast has the candidate's coordinates;
    - the fake LLM saw exactly 2 calls with steps `["nghiên cứu", "lập lịch"]`.
  - `test_invalid_draft_retried_once_then_error` *(Review Focus 5)*:
    - wrong day count twice → `ValueError` matching `"không trả về lịch trình hợp lệ"`, with 2 plan calls;
    - wrong then right → success, 2 plan calls.
  - `test_research_place_looked_up_and_mentioned`: an unmatched research place with a `source_url` → `lookup_place` called once; the store has the place and a `web` mention with that url.
  - `test_no_serpapi_no_tavily_still_plans` *(Review Focus 2)*:
    - `serpapi_api_key=""`, `search_sources` returns `[]`, and the draft uses only `place_name`;
    - 1 LLM call (plan only); activities have a location and no coordinates.
  - `test_fallback_notice_added`: the fake LLM sets `used_fallback=True` → `itinerary.notices` contains the exact notice text.
  - `test_graph_has_no_fetch_sources_node`.
  - Update or delete tests in `test_places_catalog.py` and `test_travel_workflow.py` that assert removed behaviour (`_record_web_mentions`, `format_candidate_places`, the text planner, `candidate_places`). Keep the tests of the catalog loop, the store, the SQL-shaped requests and `_resolve_unmatched_places`, adapted to the new state keys.
- [ ] **Step 2:** Run the full suite. Expected: the new tests FAIL.
- [ ] **Step 3:** Implement the wiring and UI changes.
- [ ] **Step 4:** Run `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q`. Expected: all pass, `3 xfailed`. Then run `.venv/Scripts/python.exe -c "import travel_agent.ui.streamlit_app"` with `PYTHONPATH=src`; it must exit 0.

### Task 7: Real-run verification (Claude, after review)

- [ ] **Step 1:** Run `.agent/tasks/llm-hang/timing_probe.py`, adapted to the new graph, for Vũng Tàu 3 days and Hà Nội 2 days. Expected:
  - 2 LLM calls each;
  - every breakfast at a place tagged breakfast, or a clearly breakfast dish;
  - all or nearly all activities have coordinates;
  - total time reported per step.
- [ ] **Step 2:** Run a fallback check: monkeypatch the primary call to return `HTTP 429: RESOURCE_EXHAUSTED` → the plan completes on `gemma-4-31b-it` and `itinerary.notices` holds the notice.
- [ ] **Step 3:** Restart the Streamlit preview and run one plan in the browser: no errors in the logs, and the plan renders with ratings and legs.
- [ ] **Step 4:** Commit (Claude) with no Claude attribution, after asking the user about pushing.
