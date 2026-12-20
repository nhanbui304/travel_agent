# Trip Links (Phase B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Save every generated itinerary to Supabase and reopen it with `?trip=<uuid>` without calling the LLM.

**Architecture:** A `TripStore` (in-memory + PostgREST, same pattern as `services/places_store.py`) persists a compact JSON of `TripRequest` + `Itinerary`. The Streamlit app creates a trip after generation, loads one when the URL has `?trip=`, and updates it when the user applies a suggested order.

**Tech Stack:** Python 3.11, Streamlit 1.68 (`st.query_params`, `st.context.url`), httpx, Supabase PostgREST, pytest.

**Spec:** docs/superpowers/specs/2026-12-20-trip-links-design.md

## Global Constraints
- Tabs for indentation (repo style). No new dependencies.
- User-facing text is Vietnamese; exact strings below are fixed.
- A save/load failure must never break generation or crash the page.
- Opening a trip link must not consume trial quota or call the LLM.
- Never log keys; do not commit; do not touch `tests/test_web_content_service.py` or `.claude/`.
- Test command: `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q` (baseline: `155 passed, 3 xfailed`).

## Review Focus
- `?trip=` with a malformed id (not a UUID) → "not found" message, no HTTP request with the raw string.
- Supabase down during save → itinerary still shown + warning `Chưa lưu được trip, link chưa sẵn sàng`.
- Reopened trip then "Áp dụng" → order applied and saved (matrices survive the JSON round trip, incl. `None` cells).
- New generation while `?trip=A` is in the URL → URL becomes the new trip id; reloading never re-shows trip A over the new one.
- Old JSON missing newer optional fields → loads with defaults (forward-compatible decode).

---

### Task 1: Serialization (`services/trip_codec.py`)

**Files:**
- Create: `src/travel_agent/services/trip_codec.py`
- Test: `tests/test_trip_codec.py`

**Interfaces:**
- Produces:
  - `request_to_dict(req: TripRequest) -> dict`, `request_from_dict(d: dict) -> TripRequest`
  - `itinerary_to_dict(it: Itinerary) -> dict`, `itinerary_from_dict(d: dict) -> Itinerary`
- Rules: dates/times as ISO strings (`"2026-12-20"`, `"07:30"`); `meal_times` as list of 3 strings; drop activity fields that are `None`/`""`/`False`; matrix minutes rounded to int, km to 1 decimal, `None` kept; `legs` as `[minutes, km]` or `None`; `suggestion` as `{"order", "saved_minutes"}` or omitted; `raw_text` is NOT stored (empty on load); `flight_results`/`hotel_results`/`notices` stored as-is. Decoder ignores unknown keys and defaults missing ones.

- [ ] **Step 1: Write failing tests**
  - `test_request_round_trip`: TripRequest with pace="packed", meal_times (6:45, 11:30, 19:00), transport="car" → `request_from_dict(request_to_dict(r)) == r`.
  - `test_itinerary_round_trip`: 1 day, 3 activities (one meal with lat/lon/place_id/rating/reviews, one with only title), legs `[Leg(5, 1.2), None]`, suggestion `RouteSuggestion([0,2,1], 7)`, duration_matrix with a `None` cell → decoded equals original except matrices rounded.
  - `test_compact_drops_empty_fields`: encoded activity with only title has keys `{"title"}` plus required `day_number` only.
  - `test_decode_ignores_unknown_and_missing`: `itinerary_from_dict({"days":[{"day_number":1,"activities":[{"day_number":1,"title":"A","future":1}]}]})` works; `start_date is None`.
  - `test_size_three_days_under_20kb`: 3 days × 8 activities with full fields + 8×8 matrices → `len(json.dumps(d, ensure_ascii=False).encode()) < 20_000`.
- [ ] **Step 2:** run, expect FAIL (module missing).
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run tests, expect PASS.

### Task 2: Store (`services/trip_store.py`) + SQL + setting

**Files:**
- Create: `src/travel_agent/services/trip_store.py`, `docs/supabase_trips.sql`
- Modify: `src/travel_agent/config/settings.py` (`trip_retention_days: int = 90`, env `TRIP_RETENTION_DAYS`), `.env.example` (add `TRIP_RETENTION_DAYS=90` commented doc line)
- Test: `tests/test_trip_store.py`, `tests/test_settings.py`

**Interfaces:**
- Consumes: Task 1 codec.
- Produces:
  - `class TripStore(Protocol)`: `create(request: TripRequest, itinerary: Itinerary, source: str = "generated", owner_email: str | None = None) -> str`; `get(trip_id: str) -> tuple[TripRequest, Itinerary] | None`; `update_itinerary(trip_id: str, itinerary: Itinerary) -> None`; `purge_stale(days: int) -> None`.
  - `InMemoryTripStore(clock=None)`, `SupabaseTripStore(url, key, timeout=10.0, transport=None)` (headers exactly like `SupabasePlacesStore`).
  - `is_valid_trip_id(value: str) -> bool` (uuid.UUID parse); `get` returns `None` for invalid ids without any request.
  - `get` also sets `last_opened_at = now()` (Supabase: PATCH `/trips?id=eq.<id>` after GET; failure of that PATCH is swallowed).
  - `maybe_purge(store, days, now=None)`: module-level, calls `store.purge_stale(days)` at most once per UTC day per process (module global + lock); exceptions swallowed and logged by type name only.
- SQL (idempotent, like `docs/supabase_places.sql`): tables `trips(id uuid pk default gen_random_uuid(), created_at timestamptz default now(), updated_at timestamptz default now(), last_opened_at timestamptz default now(), source text not null default 'generated' check (source in ('generated','uploaded')), owner_email text, request jsonb not null, itinerary jsonb not null)`, index on `last_opened_at`; `trip_messages(id bigint generated always as identity pk, trip_id uuid not null references trips(id) on delete cascade, role text not null check (role in ('user','assistant')), content text not null, created_at timestamptz default now())`, index on `trip_id`; RLS enabled on both; `purge_stale_trips(p_days int) returns int` security definer, `set search_path = public, pg_temp`, deletes where `last_opened_at < now() - make_interval(days => p_days)`; grants to `service_role` only; revoke execute from public/anon/authenticated.
- Supabase calls: create = POST `/trips` with `Prefer: return=representation`, `select=id`; get = GET `/trips?id=eq.<id>&select=request,itinerary`; update = PATCH with `itinerary` + `updated_at`; purge = POST `/rpc/purge_stale_trips` `{"p_days": days}`.

- [ ] **Step 1: Write failing tests**
  - `test_in_memory_create_get_round_trip`; `test_get_invalid_id_returns_none` (`"abc"`, `"../x"`); `test_update_itinerary_persists`; `test_purge_removes_only_stale` (fake clock: trip opened 100 days ago removed, 10 days kept, `get` refreshes last_opened).
  - `test_supabase_requests_shape` with `httpx.MockTransport`: create posts JSON with `request`/`itinerary`/`source`, returns id from response; get hits `/rest/v1/trips` with `id=eq.<uuid>`; invalid id → zero requests; update sends PATCH; purge posts `/rest/v1/rpc/purge_stale_trips`.
  - `test_supabase_get_404_or_empty_returns_none`.
  - `test_maybe_purge_once_per_day`: two calls same day → 1 purge; next day → 2; raising store doesn't propagate.
  - settings: `TRIP_RETENTION_DAYS` default 90 and override.
- [ ] **Step 2:** run, expect FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run, expect PASS.

### Task 3: Streamlit wiring

**Files:**
- Modify: `src/travel_agent/ui/streamlit_app.py`, `src/travel_agent/ui/session_state.py`
- Test: `tests/test_trip_ui.py` (pure helpers only)

**Interfaces:**
- Consumes: Task 2 store, `maybe_purge`, `is_valid_trip_id`.
- Produces in `streamlit_app.py`:
  - `_trip_store() -> TripStore` cached like `_places_store` (`SupabaseTripStore` when url+key, else `InMemoryTripStore` — cache_resource so in-memory survives reruns).
  - `trip_link(base_url: str, trip_id: str) -> str`: strip any query string/fragment from `base_url`, return `f"{base}?trip={trip_id}"`.
  - session keys: `trip_id: str | None`, `loaded_trip_id: str | None`.
- Behavior:
  - After successful generation in `_run`: `trip_id = store.create(request, itinerary, "generated", trial_email)`; on success set `st.session_state.trip_id = loaded_trip_id = trip_id`, `st.query_params["trip"] = trip_id`, then `maybe_purge(store, cfg.trip_retention_days)`. On exception: `trip_id = None`, `st.query_params.pop("trip", None)` equivalent (`del` guarded), and set a flag that renders `st.warning("Chưa lưu được trip, link chưa sẵn sàng")`.
  - Starting a new generation clears `trip_id`.
  - In `run_app`, before the form handling: `qid = st.query_params.get("trip")`; if `qid` and `qid != st.session_state.loaded_trip_id`: set `loaded_trip_id = qid`; `found = store.get(qid)` (exceptions → treated as error message `Không tải được trip lúc này, thử lại sau.`); if found set `itinerary`, `trip`, `trip_id = qid`, clear `generation_error`; else `st.warning("Không tìm thấy trip (có thể đã quá 90 ngày không ai mở).")` with the configured days number. No quota, no LLM.
  - In `_render_itinerary`, right under the `st.subheader`: if `st.session_state.trip_id`, render `st.caption("🔗 Link trip (bấm biểu tượng copy để sao chép)")` + `st.code(trip_link(st.context.url, trip_id), language=None)`.
  - "Áp dụng" button: after `apply_order`, if `trip_id`, `store.update_itinerary(trip_id, itinerary)`; exception → `st.toast("Chưa lưu được thay đổi")`, never raise.

- [ ] **Step 1: Write failing tests** for `trip_link`: `("http://localhost:8501/", id)` → `"http://localhost:8501/?trip=<id>"`; `("https://x.streamlit.app/?trip=old#a", id)` → `"https://x.streamlit.app/?trip=<id>"`; no trailing slash kept as given.
- [ ] **Step 2:** run, FAIL. **Step 3:** implement helpers + wiring. **Step 4:** full suite PASS and `python -c "import travel_agent.ui.streamlit_app"` imports.
- [ ] **Step 5:** README: add a short "Lưu trip & link" section: run `docs/supabase_trips.sql` once; `TRIP_RETENTION_DAYS`.
