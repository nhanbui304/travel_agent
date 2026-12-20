# Lite-first structured pipeline (Gemini 3.5 Flash-Lite + Gemma fallback)

Date: 2026-12-20 · Status: approach B + Gemma fallback chosen by the user; design awaiting approval

## Intent and why

The app runs on a Google AI Studio **free-tier** key. `gemini-3.5-flash` allows only 20 requests per day, which gives 3–4 trip plans per day, and the model often hangs. The user switched to `gemini-3.5-flash-lite` for good: it has its own, larger quota and answers in 1–3 s. Goal: get the most trip plans per day out of lite **without plans getting worse** than now. Each run should also be fast, and keep working when lite's quota runs out.

Today one run costs **4–6 LLM calls**:
- The Researcher is an agno agent that picks its own queries and calls Tavily 3–4 times.
- The planner makes 1 call, plus a "repair" call when days are missing and a "cleanup" call when the text has English or AM/PM.
- The planner writes free text `HH:MM activity | place`, parsed back by regex. Places are matched by name against the Google candidate list, so a slightly different spelling misses.
- Lite also put non-breakfast dishes at breakfast (lẩu cá đuối, cơm niêu). The user's only quality complaint: **breakfast must be a breakfast dish**. Everything else in lite's plans is fine.

## Goals
- **2 LLM calls per run** in the normal case: one research extraction, one plan. A third call only when the plan is invalid.
- Both calls use **structured output** (Pydantic schema via agno `output_schema`). No regex parsing of generated plans, and no repair or cleanup calls.
- Breakfast slots get breakfast dishes.
- Activities reference candidate places **by id**, so coordinates, rating and place_id are exact.
- When lite's quota is exhausted, the run continues on **Gemma 4 31B** (`gemma-4-31b-it`, same key and base URL), and the UI says so.
- Fix the three issues the cross-review found in the current `run_agent` (`.agent/tasks/llm-hang/review.md`).

## Non-goals
- No UI redesign. Only a status line for the fallback model is added. That belongs to phase C.
- No change to flights/hotels, quota/trial logic, routing/ORS, or route suggestions.
- No Supabase schema change.

## Anti-goals (failure even if it "works")
- Plans visibly worse than today's lite output: wrong days, missing meals, places outside the city, repeated places.
- A run that succeeds today fails after the change. That includes BYOK users on other OpenAI-compatible endpoints.
- More LLM calls per run than today.

## Constraints
- Stack: Python 3.11+, agno 3.3.2, openai (uses `httpx2`), LangGraph, Streamlit. No new dependencies; `tavily-python` is already installed.
- Verified on 2026-12-20 with the user's key:
  - agno `Agent(output_schema=PydanticModel)` returns a parsed object on both `gemini-3.5-flash-lite` (2.3 s) and `gemma-4-31b-it` (41 s), with a system prompt.
  - Raw `response_format: json_schema` and tool calls also work on both.
  - Gemma is slow (33–41 s for a tiny answer) and sometimes returns 503.
  - Streaming combined with tool calls fails on Gemini via agno (HTTP 400, missing `thought_signature`). The new design uses no LLM tools.
- Never print or log keys. Do not edit `.env`, `tests/test_web_content_service.py` or `.claude/`.

## Approaches considered
- **A. Structured plan only.** The planner returns JSON and code validates it; the Researcher stays an agent. 4–5 calls per run. Rejected: the research loop is most of the calls, and it is where the tool/stream bug lives.
- **B. Code-driven research + structured extraction + structured plan (chosen).**
  - Code runs the Tavily searches itself.
  - Lite makes one call to extract a structured list of places and dishes, including which meals they suit.
  - Lite makes one structured planning call.
  - 2 calls per run, faster, no tool calls, and the meal tags fix breakfast.
- **C. One call.** Raw Tavily snippets go straight into the planner. Rejected: it puts extraction and planning on one small-model call, which risks quality, and it loses the reusable extracted list.

The user picked **B plus the Gemma fallback**.

## Design

### Flow (LangGraph)
`research → (flights / hotels as today) → collect_places → plan_itinerary → optimize_routes`

The `fetch_sources` node is removed from the graph. Tavily already returns page content, and the planner no longer reads free-text research with URLs. *(Claude's call; `web_content_service.py` stays in the repo, unused by the graph.)*

### 1. Research (1 LLM call)
1. **Searches.** Code runs 3 Tavily searches in parallel, with basic depth and about 5 results each:
   - famous sights in {destination};
   - famous local dishes / restaurants in {destination}, including breakfast;
   - an itinerary-style query such as "kinh nghiệm du lịch {destination} {n} ngày".

   It keeps title, url and a trimmed content snippet. Exact query wording and limits are left to the builder.
2. **Extraction.** One structured call turns the snippets into `ResearchFindings`:
   - `places`: a list of {`name`, `kind`: sight | food | cafe, `meals`: subset of [breakfast, lunch, dinner] (food only, empty if unknown), `dish` (signature dish, food only), `why` (≤ 1 short sentence), `source_url`};
   - `tips`: a few short strings (best time, transport notes).

   Names must be real names from the sources, not invented. Rough sizes: 15–30 places, ≤ 5 tips.
3. **State.** `research_results` becomes this object (or its dict); state shape is the builder's call.

### 2. collect_places
- **Catalog.** Same as today: reuse at least 15 fresh catalog places per category, otherwise use SerpAPI Google Maps.
- **Extracted places:**
  1. Match each extracted place to the candidates by normalized name (existing `match_place`).
  2. If unmatched, run `MapsSearchService.lookup_place`, in parallel, rejecting results more than 40 km away (existing code).
  3. Upsert found places and add a `web` mention with `source_url`. This replaces today's substring scan of research text.
- **Meal tags.** Each extracted food place carries its `meals` and `dish` onto the matched candidate for this run only. Nothing is stored. *(Claude's call: a later phase can persist it.)*

### 3. plan_itinerary (1 LLM call, +1 only if invalid)
- **Prompt input.** Candidates are listed compactly with short ids (`P1…Pn`), one line each: name, kind, rating, review count, mention count, meal tags and dish for food, and the `why` line when present. The usual 25-per-category cap still applies. Tips and pace/meal rules are included.
- **Output schema `PlanDraft`:**
  - `days`: list of {`day`: int, `title`: str, `activities`: list of …};
  - each activity: {`time`: "HH:MM", `kind`: breakfast | lunch | dinner | visit, `title` (natural Vietnamese activity line), `place_id` (a candidate id like "P7", or null), `place_name` (only when `place_id` is null), `dish` (meals only, optional)}.
- **Code converts `PlanDraft` to the existing `Itinerary` model:**
  - activities with a `place_id` get the candidate's lat/lon/place_id/rating/reviews directly;
  - activities with only a `place_name` go through the existing off-list Google lookup;
  - `is_meal` comes from `kind`;
  - `raw_text` is generated from the structure in the current `### Ngày N` / `HH:MM … | place` format, so `.ics` export and anything reading `raw_text` keep working.
- **Deterministic validation and fixes (no LLM):**
  - Exactly `num_days` days, numbered 1..n. If wrong, or the schema fails to parse, make **one** retry call that names the problem. If that also fails, raise the usual error.
  - Meal times are forced to the user's breakfast/lunch/dinner times, adding a meal if one is missing.
  - **Breakfast rule.** If a breakfast activity references a candidate whose known meal tags exclude breakfast, swap in the best unused candidate tagged breakfast (highest mentions, then rating). If there is none, keep the model's choice. The prompt also states the rule.
  - The same candidate is not used twice in a trip. On a duplicate, keep the first and drop the later one if it is a visit; if it is a meal, swap in the next best unused place for that meal.
  - Visits per day stay within the pace range (`PACE_STOPS`). Extras are dropped from the end of the day.
  - Activities are sorted by time.
- **Removed.** `PLANNER_REPAIR_REQUEST`, `PLANNER_CLEANUP_REQUEST`, `needs_itinerary_cleanup` and the text parse are no longer used for generated plans. `parse_itinerary_text` stays: phase D (tour image upload) will reuse it.

### 4. LLM calling layer (`agents/llm.py`)
- **No streaming**, since there are no tool calls; each call is plain with `output_schema`.
- **Deadlines.** Each call has a deadline sized to normal latency:
  - lite: about 3× the observed time, roughly 45 s for extraction and 60 s for the plan;
  - Gemma fallback: a longer deadline, roughly 180 s.

  A hung call fails at its deadline and is retried as a **fresh run**, with backoff 5/10/20 s. Exact values are the builder's call; keep them in `Settings`.
- **Review fixes:**
  1. Include the HTTP status code in the error text, e.g. wrap `CompatibleOpenAIChat` invoke so `ModelProviderError` carries `HTTP {status}`, so that 400/401/403/404/413/422 and auth errors are not retried.
  2. Never overwrite a captured `RunErrorEvent` message with empty `RunOutput.content`.
  3. The cleanup call is gone, so the cleanup-attempts issue goes away.
- **Gemma fallback.** Settings get `LLM_FALLBACK_MODEL`, default `gemma-4-31b-it`; empty disables it. It uses the same key and base URL as the run's LLM.
  - If the primary model returns **429 / RESOURCE_EXHAUSTED** (quota), switch to the fallback immediately for the rest of the run.
  - If the primary fails all retries on transient errors (503, timeouts), try the fallback once for that call.
  - The UI status shows "⚠️ Gemini Lite đã hết lượt, đang dùng Gemma (chậm hơn)" when the fallback is in use.
  - For BYOK runs (user's own key and base URL), use the fallback only if the user's base URL is the Gemini endpoint. *(Claude's call: other providers do not have Gemma under that name.)*

### 5. Tests (offline)
- Fake agents and Tavily return canned objects.
- Cover:
  - conversion of `PlanDraft` into `Itinerary`, including the coordinates from `place_id`;
  - each validation rule: day count, forced meal times, the breakfast swap, duplicates, the pace trim;
  - the one-retry path;
  - research extraction turning into mentions and lookups;
  - the fallback switch on 429 and on retries exhausted;
  - no retry on 401;
  - the error message preserved.
- Existing tests updated where behaviour changed.

## Verification
- `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q` passes. Baseline: `115 passed, 3 xfailed`.
- **Real runs:**
  - Vũng Tàu, 3 days and Hà Nội, 2 days: 2 LLM calls each, breakfast slots hold breakfast dishes, all or nearly all activities geocoded, per-step timing reported.
  - One run with the primary model forced to an invalid name, to show the Gemma fallback finishing a plan.

## Left to the builder
- Exact Tavily queries, snippet trimming, schema field names and descriptions, prompt wording, timeout values, and the ranking for swaps.
- Where helper code lives, keeping to the existing module layout.

## Settled after the builder check (Claude's calls)
- **Candidate pool always includes extracted places.** The planner's `P1…Pn` list is catalog places ∪ extracted research places. Extracted places not matched to the catalog carry their meal tags and dish but no coordinates yet; if picked, they are geocoded after planning: Google lookup when a SerpAPI key exists, otherwise ORS as today. This covers BYOK runs without SerpAPI, where the catalog is empty.
- **Unmatched extracted places** are looked up on Google Maps in `collect_places` with no extra cap, per the user's dev-phase rule of not optimizing API usage. Warm cities mostly match the catalog, so few lookups happen.
- **Breakfast rule is strict when possible.** A breakfast slot must use a candidate tagged `breakfast` whenever an unused one exists; untagged and non-breakfast places are swapped out. With no tagged candidate left, keep the model's choice. The Tavily food query explicitly asks for breakfast spots so tags exist.
- **Fallback triggers:** 429/RESOURCE_EXHAUSTED → switch immediately; transient errors with all retries exhausted → try the fallback once. 404 and other client errors fail fast, with no fallback. The fallback is verified with a simulated quota error (monkeypatched primary), not an invalid model name.
- **Endpoints without `json_schema`:** if a call fails with HTTP 400 mentioning response_format/schema, retry that call once with agno `use_json_mode=True` (prompt-guided JSON, then parse). Otherwise BYOK on other OpenAI-compatible endpoints keeps working.

## Claude's calls (for the user to check)
- `fetch_sources` is removed from the flow.
- Meal tags live only for the run and are not stored in Supabase.
- The Gemma fallback is only used with the Gemini endpoint.
- Visits beyond the pace limit are dropped from the end of the day.
