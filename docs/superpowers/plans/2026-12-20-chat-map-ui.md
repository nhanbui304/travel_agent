# Chat + Map UI (Phase C+D) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 3-column page (chat · itinerary · pydeck map) where chat classifies each message (plan request, place question, tour schedule, place list, other) and acts on it, with a one-click "Thêm vào lịch".

**Architecture:** Pure services do the work (`chat_service.handle_message`, `trip_editor`, `day_routing`), injected with the LLM, Maps, places store, trip store and routing so they are unit-testable with fakes. Streamlit modules (`ui/chat_panel.py`, `ui/map_view.py`) only render and route clicks.

**Tech Stack:** Python 3.11, Streamlit 1.68 (`st.chat_input(accept_file=True)`, `st.segmented_control`, `st.pydeck_chart`), pydeck (bundled), agno `Image`, pydantic v2, httpx/PostgREST, pytest.

**Spec:** docs/superpowers/specs/2026-12-20-chat-map-ui-design.md

## Global Constraints
- Tabs for indentation; Vietnamese user text; no new dependencies; never log keys; do not commit; do not touch `tests/test_web_content_service.py`, `.env`, `.claude/`, `.superpowers/`.
- LLM only via `StructuredLLM.run` (structured output, no tools). Chat messages never consume trial quota; tour upload never consumes quota.
- Only places found by `MapsSearchService.lookup_place` are stored. Chat never changes the itinerary without a button click.
- Images: png/jpg/jpeg/webp, ≤ 5 MB, one per message, never stored. Text ≤ 2000 chars. History sent to LLM: last 6 messages.
- Every failure in chat/Maps/ORS/store becomes an assistant message or warning, never an exception on the page; LLM errors go through `friendly_llm_error`.
- Colors: `#1f6f5c` (primary), `#f4a83a` (accent), `#f7f5ef` (chat background).
- Test command: `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q` (baseline `173 passed, 3 xfailed`).

## Review Focus
- Button clicked twice / page rerun after click → place added exactly once (payload `applied` flag checked before applying).
- `place_question` with no current trip → info reply, no button, no crash on missing city (fall back to the city named in the message; none → ask which city).
- Tour schedule where every stop fails Maps lookup → trip still created with activities without coords; map shows "N điểm chưa có tọa độ"; no ORS call with < 2 points.
- Reopening `?trip=` shows saved messages, and an already-applied button renders as "✓ Đã thêm" (payload persisted).
- Upsert of an existing place with `meals=[]` keeps its previous meals (union, never overwrite with empty).

---

### Task 1: Data layer (meals, messages, SQL)

**Files:**
- Create: `docs/supabase_chat.sql`
- Modify: `src/travel_agent/models/place.py`, `src/travel_agent/services/places_store.py`, `src/travel_agent/services/plan_builder.py`, `src/travel_agent/services/trip_store.py`
- Test: `tests/test_places_catalog.py`, `tests/test_plan_builder.py`, `tests/test_trip_store.py`

**Interfaces:**
- Produces:
  - `Place.meals: list[str] = field(default_factory=list)` (values from `"breakfast" | "lunch" | "dinner"`).
  - Places stores read/write `meals`; upsert unions with existing meals (in-memory and SQL).
  - `build_candidates(...)`: a candidate's `meals` = its research meals ∪ `place.meals` (order: breakfast, lunch, dinner; deduped); catalog-only candidates get `place.meals`.
  - `@dataclass ChatMessage: id: str; role: str; content: str; payload: dict | None; created_at: datetime`.
  - `TripStore.add_message(trip_id: str, role: str, content: str, payload: dict | None = None) -> str`, `list_messages(trip_id: str, limit: int = 50) -> list[ChatMessage]` (oldest first), `update_message_payload(message_id: str, payload: dict) -> None`. Invalid trip id → `add_message` raises `ValueError`, `list_messages` returns `[]`, no HTTP request.
- SQL `docs/supabase_chat.sql` (idempotent, comments like the other SQL files): `alter table places add column if not exists meals text[] not null default '{}'`; `create or replace function upsert_places(p_rows jsonb)` identical to `docs/supabase_places.sql` plus `meals text[]` in the recordset, insert `coalesce(r.meals, '{}')`, and on conflict `meals = (select coalesce(array_agg(distinct m), '{}') from unnest(places.meals || coalesce(excluded.meals, '{}')) m)`; `alter table trip_messages add column if not exists payload jsonb`; keep `security definer`, `set search_path = public, pg_temp`, revoke/grant pattern; grant `select, insert, update` on trip_messages to service_role already exists — re-grant harmlessly. PostgREST: messages via `/trip_messages` (POST with `Prefer: return=representation`, GET `trip_id=eq.<id>&order=created_at.asc,id.asc&limit=`, PATCH `id=eq.<id>`).

- [ ] Step 1: failing tests: `test_upsert_unions_meals` (in-memory: upsert with `["breakfast"]`, then `[]`, then `["lunch"]` → `["breakfast","lunch"]`); `test_supabase_upsert_sends_meals` (MockTransport body rows contain `meals`); `test_fresh_places_reads_meals` (Supabase select includes `meals`); `test_candidates_merge_catalog_meals` (catalog place meals `["breakfast"]`, research meals `["lunch"]` → `["breakfast","lunch"]`); trip store: `test_messages_round_trip_in_memory` (add 2, list order, update payload), `test_supabase_message_requests`, `test_messages_invalid_trip_id`.
- [ ] Step 2: run → FAIL. Step 3: implement. Step 4: suite → PASS.

### Task 2: LLM images + chat schemas + prompts

**Files:**
- Create: `src/travel_agent/models/chat_schemas.py`, `src/travel_agent/prompts/chat_prompts.py`
- Modify: `src/travel_agent/agents/llm.py`
- Test: `tests/test_llm.py`, `tests/test_chat_schemas.py`

**Interfaces:**
- Produces:
  - `StructuredLLM.run(..., images: Sequence[tuple[bytes, str]] = ())` — each `(content, format)` passed to agno as `images=[Image(content=..., format=...)]` on every attempt (primary and fallback). Existing callers unchanged.
  - Schemas (pydantic, all fields defaulted so partial JSON validates):
    - `PlanFill(destination: str = "", num_days: int | None = None, start_date: str = "" (ISO), pace: Literal["", "relaxed","balanced","packed"] = "", transport: Literal["", "motorbike","car","walk"] = "")`
    - `PlaceAsk(name: str = "", city: str = "", category: Literal["food","cafe","sight"] = "food")`
    - `TourStop(day: int = 1, time: str = "", name: str = "", note: str = "")`
    - `ListedPlace(name: str = "", category: Literal["food","cafe","sight"] = "food", meals: list[Literal["breakfast","lunch","dinner"]] = [], dish: str = "")`
    - `ChatIntent(kind: Literal["plan_request","place_question","tour_schedule","place_list","other"], reply: str = "", city: str = "", plan: PlanFill = PlanFill(), place: PlaceAsk = PlaceAsk(), stops: list[TourStop] = [], places: list[ListedPlace] = [])`
    - `PlaceAdvice(fit: Literal["good","ok","poor"], reason: str, day: int, action: Literal["insert","replace"], time: str, replace_index: int | None = None)`
  - `chat_prompts.build_intent_prompt(message: str, trip_summary: str, history: list[tuple[str, str]], has_image: bool) -> str`, `INTENT_INSTRUCTIONS: list[str]`, `build_advice_prompt(place_line: str, trip_summary: str, distances: list[str]) -> str`, `ADVICE_INSTRUCTIONS: list[str]`, `trip_summary(request, itinerary) -> str` (city, days, per day `HH:MM name` with index, ≤ 1500 chars).
  - Instructions must say: reply in Vietnamese; a schedule with days/times is `tour_schedule`; several places without times is `place_list`; one named place is `place_question`; "đi X N ngày" is `plan_request`; meals only for food/cafe; breakfast only for breakfast dishes; advice prefers the nearest slot and meal kind matching the dish.
- [ ] Step 1: failing tests: `test_run_passes_images_to_agent` (fake Agent records `images` kwarg, primary and fallback); `test_run_without_images_unchanged`; schemas: partial JSON `{"kind":"other"}` validates, invalid pace rejected; `test_trip_summary_limits_length`; `test_intent_prompt_includes_history_last_6`.
- [ ] Step 2–4: FAIL → implement → PASS.

### Task 3: Day routing + trip editor

**Files:**
- Create: `src/travel_agent/services/day_routing.py`, `src/travel_agent/services/trip_editor.py`
- Modify: `src/travel_agent/workflows/travel_graph.py` (`_optimize_day` delegates to `refresh_day_routes`; behavior unchanged)
- Test: `tests/test_trip_editor.py` (existing route tests must still pass)

**Interfaces:**
- Produces:
  - `refresh_day_routes(day: ItineraryDay, destination: str, transport: str, routing: RoutingService, *, geocode_missing: bool = True) -> None` — body moved from `TravelGraph._optimize_day` (geocode missing, matrix, legs, `suggest_order`); also clears a stale `day.suggestion` before recomputing.
  - `place_to_activity(place: Place, day_number: int, start: time, title: str | None = None) -> ItineraryActivity` (lat/lon/place_id/rating/reviews/location=address or name, `is_meal = place.category in ("food","cafe")`, title default `f"Ăn tại {name}"` for food, `f"Cà phê {name}"` for cafe, `f"Tham quan {name}"` for sight).
  - `add_place_to_day(itinerary: Itinerary, place: Place, day_number: int, action: str, start: time, replace_index: int | None) -> ItineraryDay` — `replace` swaps the activity at `replace_index` (keeps its start time); `insert` places it sorted by start time (activities without time keep position); invalid day → `ValueError`; invalid/None replace_index with `replace` → falls back to insert.
  - `parse_hhmm(text: str) -> time | None` (accepts `7:30`, `07h30`, `7h`).
  - `build_itinerary_from_stops(stops: list[TourStop], resolved: dict[str, Place], start_date: date) -> Itinerary` — days 1..max(day), activities sorted by time, resolved stops get Place data via `place_to_activity` (title keeps stop name), unresolved stops keep name only.
- [ ] Step 1: failing tests: `test_replace_keeps_time`, `test_insert_sorted_by_time`, `test_replace_bad_index_inserts`, `test_invalid_day_raises`, `test_parse_hhmm_variants`, `test_build_from_stops_keeps_unresolved`, `test_refresh_day_routes_fewer_than_two_points_no_matrix_call` (fake routing counts calls), `test_refresh_clears_stale_suggestion`.
- [ ] Step 2–4: FAIL → implement → PASS (full suite, incl. existing route tests).

### Task 4: Chat service

**Files:**
- Create: `src/travel_agent/services/chat_service.py`
- Test: `tests/test_chat_service.py`

**Interfaces:**
- Consumes: Tasks 1–3, `MapsSearchService.lookup_place`, `haversine_km`, `PlacesStore.upsert/add_mentions`, `friendly_llm_error`.
- Produces:
  - `@dataclass ChatContext: request: TripRequest | None; itinerary: Itinerary | None; history: list[tuple[str, str]]`
  - `@dataclass ChatResult: reply: str; payload: dict | None = None; form_fill: PlanFill | None = None; new_trip: tuple[TripRequest, Itinerary] | None = None`
  - `class ChatService(llm, maps, places_store, routing_factory: Callable[[], RoutingService | None], config: Settings)` with `handle(text: str, image: tuple[bytes, str] | None, ctx: ChatContext) -> ChatResult`. Never raises: LLM error → `ChatResult(reply="⚠️ " + friendly_llm_error(...))`.
  - Payload for an add button: `{"type": "add_place", "place": <Place as dict incl. meals>, "day": int, "action": "insert"|"replace", "time": "HH:MM", "replace_index": int|None, "applied": False}`.
  - `validate_image(name: str, data: bytes) -> tuple[bytes, str] | str` — returns `(data, fmt)` or a Vietnamese error string (`"Chỉ nhận ảnh png, jpg, webp tối đa 5 MB."`).
- Behavior per spec "Luồng xử lý một tin nhắn": step names for `llm.run`: `"chat"` (intent, deadline `llm_extract_timeout`, or `llm_fallback_timeout` when an image is attached) and `"tư vấn"` (advice, deadline `llm_extract_timeout`). Maps lookups for stops/places run in a `ThreadPoolExecutor(max_workers=5)`. Mentions: `source="chat"` for place_question and place_list, `"tour_upload"` for tour stops, `source_url=""`. Tour trip: `TripRequest(destination=city, num_days=max day, start_date=today)`; `refresh_day_routes` per day when routing available (errors swallowed per day). Missing SerpAPI key → reply `"Chưa tra được Google Maps lúc này."` for maps-dependent kinds. Replies (exact):
  - plan_request: `"Mình đã điền sẵn form bên phải, bạn kiểm tra rồi bấm Lập kế hoạch nhé."`
  - place not found: `"Không tìm thấy “{name}” trên Google Maps."`
  - tour: `"Đã tạo trip từ lịch tour: {days} ngày, {n} điểm ({missing} điểm chưa tìm thấy trên Google Maps)."` (omit the parenthesis when 0)
  - place_list: `"Đã lưu {saved}/{total} địa điểm vào kho cho {city}."`
  - place_question reply: `"{name} ⭐ {rating} ({reviews}) · cách {nearest} {km} km. {fit_label}: {reason}"` with fit labels `Hợp`, `Tạm được`, `Không hợp lắm`; no trip → `"{name} ⭐ {rating} ({reviews}) · {address}"`.
- [ ] Step 1: failing tests (ScriptedLLM + fake maps/store/routing): one test per kind; no-trip place question has no payload; LLM error → friendly reply; image attached → `images` passed and fallback deadline used; place_list with 1 not found → `1/2`; tour with all stops missing → trip created, routing not called; `validate_image` rejects 6 MB and `.gif`.
- [ ] Step 2–4: FAIL → implement → PASS.

### Task 5: UI (layout, map, chat panel, start screen)

**Files:**
- Create: `src/travel_agent/ui/map_view.py`, `src/travel_agent/ui/chat_panel.py`
- Modify: `src/travel_agent/ui/streamlit_app.py`, `src/travel_agent/ui/forms.py`, `src/travel_agent/ui/session_state.py`, `README.md`
- Test: `tests/test_map_view.py`, `tests/test_chat_panel.py`

**Interfaces:**
- Produces:
  - `map_view.day_map_data(day: ItineraryDay) -> tuple[list[dict], list[list[float]], int]` — points `{"n": index+1, "name", "lon", "lat"}` for activities with coords, path `[[lon, lat], ...]` in order, count missing. `build_day_deck(day) -> pydeck.Deck | None` (None when no points): ScatterplotLayer (`#1f6f5c`), TextLayer (numbers, white), PathLayer (accent), view centered on the mean with zoom 12 (13 if span < 3 km). `render_day_map(day)` draws it with `st.pydeck_chart` and caption `"{missing} điểm chưa có tọa độ"` when > 0.
  - `chat_panel.apply_payload(itinerary, payload) -> bool` — applies an unapplied `add_place` payload via `add_place_to_day`, sets `payload["applied"] = True`, returns True; already applied → False (no change).
  - `chat_panel.render_chat(...)`: messages from `st.session_state.messages` (list of dicts `role, content, payload, id`), add button label `"＋ Thêm vào ngày {day}, {time}"`, applied → disabled `"✓ Đã thêm"`. On click: `apply_payload` → `refresh_day_routes` for that day (if ORS key) → `trip_store.update_itinerary` + `update_message_payload` → rerun; errors → `st.toast`.
  - forms: widgets get keys `form_destination, form_days, form_start, form_pace, form_transport`; `prefill_form(fill: PlanFill)` writes non-empty values into those keys before the form renders (via a pending dict applied at the top of the run, since widget keys can't be set after render).
- Behavior:
  - `st.set_page_config(layout="wide")`; with a trip: `st.columns([3, 4, 4])` → chat | header (title + 🔗 link) + `st.segmented_control` days (key `selected_day`) + itinerary of that day | map of that day. Without trip: `st.columns([3, 8])` → chat | start screen ("Bạn muốn đi đâu?", chips `Đà Lạt 3 ngày`, `Hội An 2 ngày`, `📷 Tải lịch tour` which send that text as a chat message / show hint, then the form).
  - `st.chat_input("Hỏi quán, gửi ảnh lịch tour hoặc gõ “Đà Lạt 3 ngày”…", accept_file=True, file_type=["png","jpg","jpeg","webp"], max_chars=2000)`.
  - Message persistence: before a trip exists messages live in session; when a trip is created (form or tour) pending messages are written with `add_message`; afterwards each user/assistant message is saved immediately (failures → toast). Loading `?trip=` also loads `list_messages` into `st.session_state.messages`.
  - `new_trip` from chat: `trip_store.create(..., source="uploaded")`, set as current, `?trip=`, rerun. `form_fill` → `prefill_form` + rerun.
  - Restyle CSS with the three colors; keep existing itinerary rendering (cards, legs, Áp dụng, Google Maps links) inside the middle column; activities numbered to match map pins.
  - README: section "Chat & bản đồ" + run `docs/supabase_chat.sql` once.
- [ ] Step 1: failing tests: `test_day_map_data_skips_missing`, `test_build_day_deck_none_without_points`, `test_build_day_deck_layers` (3 layers, center), `test_apply_payload_once` (second call False, one activity added), `test_prefill_only_non_empty`.
- [ ] Step 2: FAIL. Step 3: implement. Step 4: full suite PASS; `python -c "import travel_agent.ui.streamlit_app"` OK; start the app (`.claude/launch.json` "streamlit") and check: start screen renders, chat replies to "xin chào", typing "Đà Lạt 2 ngày" prefills the form; no tracebacks in the page.
