# Phase B: saved trips and private links (short design)

Date: 2026-12-20 · Status: awaiting user approval

## Intent
- **Automatic saving:** every finished itinerary is saved to Supabase and gets its own link `…/?trip=<uuid>`.
- **Reopening costs no LLM calls:** opening the link (on another device, or sent to friends) shows the same itinerary without running the LLM again.
- **Groundwork for phase C+D:** chat and tour schedule uploads will attach to a saved trip.
- **Keep the database small:** the user is worried about going over Supabase's Free plan (about 500 MB).

## Goals / non-goals
- **Goals:**
  - save as soon as planning finishes;
  - opening the link loads the itinerary again;
  - pressing "Áp dụng" (Apply) on a suggested order saves the change;
  - a link field to copy from;
  - trips nobody opens for 90 days are deleted automatically.
- **Non-goals:**
  - a "my trips" list;
  - separate view and edit permissions;
  - the chat UI (phase C+D). This phase only creates the `trip_messages` table.
- **Anti-goals:**
  - a failed save breaking the planning run;
  - opening a link using up a trial run or calling the LLM;
  - a trip larger than about 20 KB.

## Approaches
- **A. A `trips` table in Supabase (chosen).** Supports queries and cleanup, and reuses the PostgREST-over-httpx pattern from the place catalogue.
- **B. Compress the whole itinerary into the URL.** No database, but links are several KB long, hard to send, and chat can't be attached later.
- **C. JSON files in Supabase Storage.** No queries or cleanup by date, and chat still needs a table.

## Design
- **SQL** (`docs/supabase_trips.sql`, run once, idempotent, RLS on, granted to service_role):
  - `trips`: `id uuid pk default gen_random_uuid()`, `created_at`, `updated_at`, `last_opened_at`, `source` (`generated` | `uploaded`), `owner_email` (null under open access), `request jsonb` (the user's form), `itinerary jsonb`.
  - `trip_messages`: `id`, `trip_id → trips on delete cascade`, `role` (`user` | `assistant`), `content`, `created_at`.
  - The function `purge_stale_trips(p_days int)` deletes trips whose `last_opened_at` is more than `p_days` days old.
- **Compact storage:**
  - Itineraries are stored as JSON, with ISO dates and times and without empty or default fields.
  - The time/distance matrices are kept, so "Áp dụng" works after reopening without calling ORS. Minutes are rounded to integers and km to 1 decimal. A day has at most about 8 stops, so about 1–2 KB per day. A 3-day trip is about 5–10 KB.
  - Images are not stored.
  - The itinerary's `notices` are stored too.
- **`services/trip_store.py`:**
  - `TripStore` has `create(request, itinerary, source, owner_email) -> id`, `get(id) -> (request, itinerary) | None` (which also updates `last_opened_at`), `update_itinerary(id, itinerary)`, `purge_stale(days)`.
  - Two versions: `InMemoryTripStore` for tests and `SupabaseTripStore`.
  - Functions convert `Itinerary` / `TripRequest` to dicts and back, with a full round trip.
- **UI:**
  - **After planning:** call `create`, then set `st.query_params["trip"] = id`. If saving fails, still show the itinerary, with the small warning "Chưa lưu được trip, link chưa sẵn sàng" (trip not saved, link not ready).
  - **Opening a page with `?trip=`** for a trip that isn't in the session: call `get`, load the request and itinerary into the session and show them. No quota used, no LLM call. If it isn't found, show "Không tìm thấy trip (có thể đã quá 90 ngày không ai mở)" (trip not found, possibly unopened for over 90 days).
  - **Link field:** below the itinerary title, "🔗 Link trip" as `st.code(url)`, which has a built-in copy button. `url` = `st.context.url` + `?trip=<id>`.
  - **"Áp dụng":** call `update_itinerary` after changing the order.
  - **Planning a new trip** replaces `?trip=` with the new trip's id.
- **Cleanup:** `purge_stale_trips(90)` runs when a trip is saved, at most once a day per app process. The number of days is set with `TRIP_RETENTION_DAYS`, default 90.
- **Permissions:** anyone with the link can view the trip and press "Áp dụng". Accepted during development; the id is a UUID, so it is hard to guess.

## Storage estimate (Free plan, about 500 MB)
- **Trips:** 5–10 KB each, so about 50,000 trips.
- **Places:** about 1 KB per place.
- **Chat:** about 0.5 KB per message.
- **Conclusion:** the 90-day cleanup keeps the total stable.

## Left to the builder
Names of helper functions, the exact JSON format, and how to check "once a day".
