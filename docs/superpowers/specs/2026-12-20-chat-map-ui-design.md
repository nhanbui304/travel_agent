# Phase C+D: itinerary + map interface, advice chat and tour schedule upload

Date: 2026-12-20 · Status: awaiting user approval

App strings are quoted in Vietnamese, as they appear on screen.

## Intent
- **Edit the itinerary by talking:** an existing itinerary is changed through chat instead of being planned again. For example, ask about a restaurant seen online: the AI looks it up on Google Maps, judges whether it suits the itinerary and proposes a specific slot. One button adds it.
- **Upload an existing schedule:** send a tour schedule (photo or text) and it becomes a trip with a map and legs. Send a list of restaurants and it is saved to the catalogue.
- **Add data right in the chat:** the user wants to add restaurants and places for the provinces themselves. A better catalogue gives better itineraries, for example breakfasts that really are breakfast dishes.
- **An interface of its own:** the user said something like TripAdvisor would be fine, but wants the UI to look different. They chose layout **B. Itinerary + map** from the sketches.

## Goals
1. **Three-part layout:** chat on the left, itinerary in the middle, map on the right. On narrow screens Streamlit stacks the columns itself.
2. **The first screen** combines the form and the chat (the user asked for both):
   - one shared input with image attachment, plus quick suggestions;
   - the "Tùy chỉnh" (Customize) form stays as it is;
   - typing a plain sentence makes the AI fill in the form; the user checks it and presses "Lập kế hoạch" (Plan) themselves.
3. **Chat understands 5 kinds of message:**
   - a request to plan a trip;
   - a question about a restaurant or place;
   - a tour schedule (photo or text);
   - a list of restaurants or places;
   - any other question or edit request (answered in text).
4. **A "＋ Thêm vào ngày X, HH:MM"** (Add to day X) button that follows the AI's proposal. Pressing it inserts or replaces in the right place, recalculates the legs, updates the map and saves to the trip.
5. **Chat saved with the trip:** opening a `?trip=` link shows both the itinerary and the conversation.
6. **Meal labels in the place catalogue** (`meals`), used when planning.

## Non-goals (this phase)
- The AI replanning a whole day or trip for a large edit request. This phase only answers in text.
- Drag-and-drop ordering, a delete button per activity, several images in one message, PDF, voice.
- User accounts, a "my trips" list, permissions.
- A limit on chat messages. The user's rule: no quota optimization during development.

## Anti-goals (works, but still counts as a failure)
- A polluted catalogue: only save places found on Google Maps.
- Chat changing the itinerary before the user presses the button.
- The form-based planning flow getting slower or breaking.
- Errors in chat, image reading or Maps crashing the page. Show only a friendly error message (`friendly_llm_error`).

## Constraints
- **Language and stack:** Vietnamese; Streamlit 1.68, which has `st.chat_input(accept_file=True, file_type=[...])`.
- **LLM:** use `StructuredLLM` (lite first, Gemma as fallback) with structured output, and don't let the LLM call tools itself. Reason: lite hits a 400 `thought_signature` error when using tools.
- **Image reading, tested for real:**
  - lite read a tour schedule photo through agno `images=[Image(content=..., format=...)]` in 1.6 seconds, with the right kind and all 6 stops;
  - Gemma hadn't finished after 60 seconds, so when falling back to Gemma the image deadline uses `llm_fallback_timeout` (180 seconds).
- **Map:** pydeck ships with Streamlit, needs no key and uses the Carto basemap by default. No new libraries.
- **Images:** png, jpg, jpeg and webp only, up to 5 MB; images are not stored. Text messages are limited to 2,000 characters.
- **Trial runs:** only planning a new trip uses one; chat messages don't. Creating a trip from a tour schedule doesn't either, because it reads an existing schedule instead of planning one.

## Approaches (chosen by the user)
- **Map:**
  - **pydeck (chosen):** free, with numbered pins and lines between stops.
  - Folium: needs a new library and reloads more slowly.
  - Google Maps embed: needs billing enabled.
- **How chat understands intent:**
  - **Code routing + structured output (chosen):** 1–2 calls per message, stable, and the Gemma fallback still works.
  - Letting the LLM call tools itself (agent): lite fails with tools, the number of calls is hard to predict, Gemma is very slow.
- **Adding to the itinerary:** the AI proposes a day and time slot, and code inserts or replaces in the right place without calling the LLM to replan everything.

## Design

### Layout
- **Page frame:** `layout="wide"`, with `st.columns([3, 4, 4])` split into chat, itinerary and map. Compact header: logo, trip name and the trip link field from phase B.
- **Choosing a day:** use `st.segmented_control`, not tabs, because the selected day must be known to draw the map. The itinerary and map both follow the selected day.
- **Itinerary column:** keep the current display, with activity cards, legs, "Áp dụng" (Apply) suggestions and the Google Maps button. Each activity has a number matching its map pin.
- **Map column** uses pydeck:
  - `ScatterplotLayer` for pins, `TextLayer` for numbers, `PathLayer` for the line in the day's order;
  - centers itself on the day's stops;
  - activities without coordinates are not drawn, and a note under the map says "N điểm chưa có tọa độ" (N stops without coordinates).
- **Colors:** moss green `#1f6f5c`, terracotta orange `#f4a83a`, cream background `#f7f5ef`, as in the sketch.
- **Before there is an itinerary:**
  - chat takes the left column;
  - the right column (columns 2 and 3 merged) is the first screen: the heading "Bạn muốn đi đâu?" (Where do you want to go?), the suggestions "Đà Lạt 3 ngày", "Hội An 2 ngày", "📷 Tải lịch tour", and the "Tùy chỉnh" form;
  - the shared chat input is `st.chat_input` at the bottom of the page.

### Handling a message
1. **Classify:** the text (and image, if any) goes into one structured call with the `ChatIntent` schema.
   - Fields: `kind` (`plan_request` | `place_question` | `tour_schedule` | `place_list` | `other`), `reply` (a short answer for `other`), `plan` (destination, num_days, start_date, pace, transport), `place` (name, city), `stops[]` (day, time, name), `places[]` (name, category, meals[], dish).
   - The prompt includes a summary of the current trip if there is one: city, number of days, compact activities. Only the last 6 chat messages are sent.
2. **Code acts on `kind`:**
   - **`plan_request`:** fill in the form (update the values in `st.session_state`), then reply "Mình đã điền sẵn form, bạn kiểm tra rồi bấm Lập kế hoạch nhé" (form filled in, please check it and press Plan). Never plan automatically.
   - **`place_question`:**
     - Look the place up with `MapsSearchService.lookup_place(name, city, category, near=trip center)`.
     - Not found: reply "Không tìm thấy trên Google Maps" and save nothing.
     - Found: save to the catalogue with source `chat`. If there is a trip, make a second call, `PlaceAdvice` (`fit`: good / okay / poor, `reason`, `day`, `action`: insert / replace, `time`, `replace_index`). It receives the distance from the place to each activity (haversine, computed in code) so the AI can choose somewhere close.
     - The reply includes the rating, number of reviews, distance, reason and the "＋ Thêm vào ngày X, HH:MM" button. Without a trip it only gives the place's details, with no button.
   - **`tour_schedule`:**
     - Look up each stop on Maps, with at most 5 parallel threads, and add them to a trip on the given days and times.
     - Stops that can't be found stay in the itinerary without coordinates.
     - Compute legs with ORS, reusing the existing logic in `_optimize_day`, extracted into a shared service function.
     - Create a trip with `source="uploaded"`, make it the current trip and change `?trip=`. Stops that were found are saved to the catalogue with source `tour_upload`.
     - Reply: "Đã tạo trip từ lịch tour: N ngày, M điểm (K điểm chưa tìm thấy trên Google Maps)." (trip created: N days, M stops, K not found on Google Maps)
   - **`place_list`:** look up each place, save it to the catalogue with `meals` and `category`, then reply "Đã lưu X/Y địa điểm vào kho cho {city}" (X of Y places saved). Save only what was found.
   - **`other`:** answer with `reply`.
3. **Pressing the add button:** a pure function `add_place_to_day(day, place, action, time, replace_index)`:
   - creates an `ItineraryActivity` with coordinates, rating, number of reviews, and `is_meal` for restaurants;
   - inserts by time, or replaces the activity at `replace_index`;
   - calls ORS again for that day to get new matrices and legs, clears old reordering suggestions, then calls `update_itinerary`;
   - if ORS fails, still adds the place but without legs;
   - the button works once: after a press it becomes "✓ Đã thêm" (Added).

### Storage
- **Run `docs/supabase_chat.sql` once** (idempotent):
  - `alter table places add column if not exists meals text[] not null default '{}'`, and `upsert_places` also writes `meals`, merging with existing labels and never overwriting them with an empty list;
  - `alter table trip_messages add column if not exists payload jsonb`, for button data such as place, day, action, time and whether it was pressed.
- **`Place.meals: list[str] = []`** is read and written through the store. When `build_candidates` makes the candidate list, it merges `meals` from the catalogue with labels from the research articles, so the breakfast rule can use data the user entered.
- **`TripStore` gains** `add_message(trip_id, role, content, payload=None)`, `list_messages(trip_id, limit=50)` and `update_message_payload(id, payload)` for the "Added" state.
- **Messages sent before there is a trip** live only in the session. When a trip is created, from the form or a tour schedule, they are written to it. Opening `?trip=` loads the messages too.

### Errors and limits
- **LLM error:** show a message with `friendly_llm_error`; the user's message is kept.
- **Maps error or missing SerpAPI key:** show "Chưa tra được Google Maps lúc này" (can't check Google Maps right now).
- **Invalid image** (wrong format or over 5 MB): say so right away, without calling the LLM.
- **Gemma fallback:** read images with a 180-second deadline, and show the same fallback warning as in planning.

## Left to the builder
- Names of new modules. Suggested: `services/chat_service.py` (routing), `services/trip_editor.py` (adding to the itinerary, recalculating a day), `ui/map_view.py`, `ui/chat_panel.py`, `prompts/chat_prompts.py`, `models/chat_schemas.py`.
- Prompt details, exact CSS, and how to handle Streamlit reruns so the button only takes effect once.
- How to split the plan into tasks.
