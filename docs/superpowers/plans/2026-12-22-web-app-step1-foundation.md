# New web app, step 1: foundation and read-only itinerary page

> **For agentic workers:** agy carries out these tasks through the `delegate` skill, one at a time. Steps use checkboxes (`- [ ]`).

App strings are quoted in Vietnamese, as they appear on screen.

**Goal:** Open a saved trip on the new Next.js web app (list of days, map, GTA-style day changes) and sign in with Google, running on Vercel.

**Architecture:** One Vercel project with two services: `web/` (Next.js) and `src/` (FastAPI inside the `travel_agent` package). `/api/*` goes to FastAPI and everything else to Next.js. The API reuses `trip_store` and `trip_codec`. The Streamlit version doesn't change.

**Tech Stack:** Next.js 16 (App Router, TypeScript), MapLibre GL 5, `@supabase/ssr`, Vitest; FastAPI, PyJWT[crypto], Python 3.13.

**Spec:** `docs/superpowers/specs/2026-12-22-web-app-editable-trips-design.md`

## Scope of this step

Included: reading trips, list of days, map, sign-in, old `?trip=` links, measuring planning time.
Not yet: editing (step 2), sharing and permissions (step 3), home page and trial version (step 4), chat and .ics (step 5).
Expandable place details move to step 2, because they call SerpAPI. **Step 1 never calls SerpAPI.**
Steps 2 to 6 get their own plans, each written when the previous step is done.

## Global Constraints

- No real SerpAPI calls, in tests or when trying things by hand.
- Don't edit `app.py`, the root `requirements.txt` or `src/travel_agent/ui/`.
- `SUPABASE_SERVICE_KEY` and all AI keys exist only in the Python service. `NEXT_PUBLIC_*` variables hold only the Supabase URL and publishable key.
- Never print, log or return keys, tokens or `owner_email`.
- Interface text is in Vietnamese, with no decorative emoji. Colors: `#1f6f5c`, `#f4a83a`, `#f7f5ef`; day colors copied from `DAY_COLORS` (`ui/trip_board.py:47`).
- Python is indented with tabs, like the existing code.
- Don't copy TREK's code (AGPL).
- agy doesn't commit, push or deploy. Claude asks the project owner before committing.
- Python tests: `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q` (baseline: 305 passed, 3 xfailed). Web tests: `npm test` in `web/`.

## Review Focus

1. Old trips with missing fields (no coordinates, times, photos or `legs`): the page still shows, not blank. (Tasks 3, 4)
2. Changing days repeatedly: stops on the last day clicked. (Task 4)
3. A wrong link or deleted trip: a clear message, different from a network error. (Tasks 1, 3)
4. A token that is expired, from the wrong project or signed another way: returns 401, not 500. (Task 2)
5. After signing in, return to the trip being viewed, and never get sent to another site. (Task 5)

## File structure

```
vercel.json                          routes the two services
src/requirements.txt                 API libraries, without Streamlit
src/.python-version                  3.13
src/travel_agent/api/app.py          creates the FastAPI app, attaches routers
src/travel_agent/api/deps.py         settings, trip store, current user
src/travel_agent/api/trips.py        reads trips
src/travel_agent/api/auth.py         checks Supabase tokens
scripts/measure_plan.py              measures planning time
tests/conftest.py                    blocks SerpAPI in every test
web/app/page.tsx                     temporary page, forwards old ?trip= links
web/app/trip/[id]/page.tsx           itinerary page
web/app/auth/callback/route.ts       receives the sign-in result
web/components/{DayTabs,DayList,TripMap,AuthButton}.tsx
web/lib/{api,trip,mapCamera,nextPath}.ts
web/lib/supabase/{client,server,proxy}.ts, web/proxy.ts
```

---

### Task 1: API for reading trips

**Files:** Create `src/requirements.txt`, `src/.python-version`, `src/travel_agent/api/{__init__,app,deps,trips}.py`, `tests/conftest.py`, `tests/test_api_trips.py`

**Interfaces:**
- Consumes: `SupabaseTripStore(url, key).get(trip_id) -> tuple[TripRequest, Itinerary] | None`, `request_to_dict`, `itinerary_to_dict`, `Settings.load()`
- Produces:
  - `travel_agent.api.app:app`
  - `deps.get_trip_store() -> TripStore` (FastAPI dependency, replaced in tests with `app.dependency_overrides`)
  - `GET /api/health` → `{"status": "ok"}`
  - `GET /api/trips/{trip_id}` → `{"id": str, "request": {...}, "itinerary": {...}}`

- [ ] **Step 1: `tests/conftest.py`** has an `autouse` fixture replacing `socket.getaddrinfo`; a host containing `serpapi` raises `RuntimeError("SerpAPI bị chặn trong test")`, other hosts pass through as usual.
- [ ] **Step 2: Write failing tests** in `tests/test_api_trips.py`, using `InMemoryTripStore`:

```python
def test_serpapi_is_blocked():
	with pytest.raises(RuntimeError, match="SerpAPI"):
		socket.getaddrinfo("serpapi.com", 443)

def test_get_trip_returns_request_and_itinerary(client, saved_id):
	body = client.get(f"/api/trips/{saved_id}").json()
	assert body["id"] == saved_id
	assert body["request"]["destination"] == "Vũng Tàu"
	assert body["itinerary"]["days"][0]["activities"][0]["title"] == "Bãi Sau"

def test_get_trip_hides_private_and_heavy_fields(client, saved_id):
	response = client.get(f"/api/trips/{saved_id}")
	assert "owner_email" not in response.text
	assert "matrix" not in response.text

@pytest.mark.parametrize("trip_id", ["abc", str(uuid.uuid4())])
def test_unknown_trip_is_404(client, trip_id):
	assert client.get(f"/api/trips/{trip_id}").status_code == 404

def test_store_failure_is_503_without_internals(failing_client):
	response = failing_client.get(f"/api/trips/{uuid.uuid4()}")
	assert response.status_code == 503
	assert "secret-host" not in response.text  # the store's fake error contains this string
```

- [ ] **Step 3: Run the tests**; they must fail because `travel_agent.api` doesn't exist yet.
- [ ] **Step 4: Write the API.** Remove `duration_matrix` and `distance_matrix` from each day before returning. Store errors: log the error type and return 503 `"Chưa tải được chuyến đi, thử lại sau."`. 404: `"Không tìm thấy chuyến đi này."`. Use plain `def` routes, because the store uses synchronous httpx. Turn off `/docs`, `/redoc`, `/openapi.json`.
- [ ] **Step 5: `src/requirements.txt`**: `fastapi`, `PyJWT[crypto]`, `agno>=2.2.10`, `openai`, `tavily-python`, `google-search-results`, `icalendar`, `python-dotenv`, `langgraph`, `httpx`, `trafilatura`. Also install `fastapi` and `uvicorn` in `.venv`.
- [ ] **Step 6: Run the whole test suite again.** Expected: no existing test fails.

### Task 2: Checking sign-in in the API

**Files:** Create `src/travel_agent/api/auth.py`, `tests/test_api_auth.py`; Modify `api/app.py`, `api/deps.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class User: id: str; email: str`
  - `verify_token(token: str, *, signing_key, issuer: str) -> User`, raises `InvalidToken`
  - `deps.optional_user() -> User | None`: `None` without a header, 401 for a bad token
  - `deps.require_user() -> User`: 401 `"Bạn cần đăng nhập."` when there is none
  - `GET /api/me` → `{"email": str}`

- [ ] **Step 1: Write failing tests**, creating an ES256 key pair in the test:

```python
def test_valid_token_returns_lowercase_email(): ...   # "A@Gmail.com" -> "a@gmail.com"
def test_me_without_token_is_401(): ...
@pytest.mark.parametrize("bad", ["expired", "wrong_issuer", "wrong_audience", "other_key", "hs256", "alg_none", "no_email", "garbage"])
def test_bad_token_is_401(bad): ...
def test_jwks_unreachable_is_503(): ...
```

- [ ] **Step 2: Write the code** with `jwt.PyJWKClient(f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json")`, keeping one shared client. Accept only `ES256`, `RS256`; `audience="authenticated"`; `issuer=f"{SUPABASE_URL}/auth/v1"`; require `exp`, `sub`, `email`.
- [ ] **Step 3: Run the tests**; all pass.

### Task 3: Itinerary page, the list

**Files:** Create `web/` with `create-next-app` (TypeScript, App Router, ESLint, no Tailwind), `web/lib/{api,trip}.ts`, `web/components/{DayTabs,DayList}.tsx`, `web/app/page.tsx`, `web/app/trip/[id]/page.tsx`, `web/lib/trip.test.ts`, `web/components/DayList.test.tsx`; Modify `.gitignore` (`web/node_modules/`, `web/.next/`, `web/.env*.local`, `.vercel/`)

**Interfaces:**
- Consumes: `GET /api/trips/{id}`
- Produces:
  - `web/lib/trip.ts`: types `Trip`, `Day`, `Activity`, `Leg = [minutes: number, km: number] | null` matching `trip_codec.py`; `type DaySelection = number | "all"`; `parseTrip(json: unknown): Trip`
  - `loadTrip(id: string): Promise<{ status: "ok"; trip: Trip } | { status: "missing" } | { status: "error" }>`
  - `<DayTabs days selected onSelect />`, `<DayList trip selected activeKey onActivate />`; `activityKey(day: number, index: number): string` → `"2-0"`

- [ ] **Step 1: Write failing tests:**
  - `parseTrip` with an activity that only has `title`: doesn't throw, `start_time` is `undefined`, `legs` is `[]`.
  - `DayList` for that activity: shows the name, and never the text `undefined`, `null` or `NaN`.
  - `DayList` with `legs: [[12, 3.4]]`: shows `12 phút · 3.4 km` between the two stops.
  - The day's `warnings` are shown.
  - `loadTrip`: 404 → `missing`; 503 and no network → `error`.
- [ ] **Step 2: Write the code.** Changing days only changes browser state and doesn't reload data. `missing`: "Không tìm thấy chuyến đi này. Có thể link sai hoặc chuyến đã bị xóa." `error`: "Chưa tải được chuyến đi." with a "Thử lại" (Try again) button.
- [ ] **Step 3: The `/` page**: with `?trip=<valid uuid>`, redirect to `/trip/<uuid>`; otherwise show the app name and the line "Trang chủ đang được làm."
- [ ] **Step 4: Run locally.** `next.config.ts` forwards `/api/*` to `http://127.0.0.1:8000` only when `NODE_ENV` is `development`. Add two configurations to `.claude/launch.json`: `web` on port 3000 and `api` (`uvicorn travel_agent.api.app:app --app-dir src --port 8000`). Don't commit this file.
- [ ] **Step 5: Check:** `npm test`, `npm run lint`, `npm run build` all pass.

### Task 4: Map and GTA-style day changes

**Files:** Create `web/lib/mapCamera.ts`, `web/lib/mapCamera.test.ts`, `web/components/TripMap.tsx`; Modify `web/app/trip/[id]/page.tsx`

**Interfaces:**
- Consumes: `Trip`, `DaySelection`, `activityKey`
- Produces:
  - `type Pin = { key: string; day: number; order: number; lat: number; lon: number; title: string; color: string }`
  - `pinsForDay(trip: Trip, selected: DaySelection): Pin[]`
  - `runDayTransition(map: MapLike, from: Pin[], to: Pin[], opts: { reducedMotion: boolean; onReveal: () => void }): () => void`, which returns a cancel function
  - `<TripMap trip selected activeKey onActivate />`

- [ ] **Step 1: Write failing tests** with a fake map and fake clock:
  - `pinsForDay` drops stops without coordinates and keeps the right numbers for the rest.
  - A normal day change calls, in order: `easeTo` 650 ms, `onReveal` at 650 ms, `flyTo` 900 ms at 800 ms, `easeTo` to `pitch: 0` 400 ms at 1700 ms.
  - Calling cancel at 700 ms: nothing runs after that.
  - `reducedMotion: true`: a single direct jump, no timers.
  - Empty `to`: no camera calls, but `onReveal` is still called.
- [ ] **Step 2: Write the code**, taking values and order from `state.runGtaDayTransition` (`ui/trip_board.py:2725`). Basemap: the same OpenFreeMap URL as the old version. Create the map once and don't recreate it when the day changes. On unmount, cancel the animation and call `map.remove()`.
- [ ] **Step 3: Connect the list and map:** clicking a card raises its pin and glides the map there; clicking a pin scrolls its card into view. If the map fails, the list still works and the map area says "Không tải được bản đồ."
- [ ] **Step 4: Layout:** from 900 px up, list on the left and map on the right. Below 900 px, map on top and list below, with no horizontal scrolling.
- [ ] **Step 5: Check:** `npm test`, `npm run build` pass.

### Task 5: Google sign-in

**Files:** Create `web/lib/supabase/{client,server,proxy}.ts`, `web/proxy.ts`, `web/lib/nextPath.ts`, `web/lib/nextPath.test.ts`, `web/app/auth/callback/route.ts`, `web/components/AuthButton.tsx`, `web/.env.example`; Modify `web/app/layout.tsx`, `web/lib/api.ts`

**Interfaces:**
- Consumes: `GET /api/me`
- Produces: `safeNextPath(value: string | null): string`; `apiFetch(path: string, init?: RequestInit): Promise<Response>`, which adds `Authorization: Bearer` when signed in

- [ ] **Step 1: Failing tests for `safeNextPath`:** `"/trip/abc?x=1"` stays the same; `null`, `""`, `"https://evil.com"`, `"//evil.com"`, `"/\\evil.com"`, `"trip/abc"` all return `"/"`.
- [ ] **Step 2: Write the code** following Supabase's Next.js guide (`docs/guides/auth/server-side/creating-a-client`). `proxy.ts` only refreshes the session with `getClaims()` and does **not** redirect signed-out visitors, because viewing a trip needs no sign-in. The matcher skips `/api`.
- [ ] **Step 3: `AuthButton`:** signed out shows "Đăng nhập" (Sign in); signed in shows the email and "Đăng xuất" (Sign out). Call `signInWithOAuth({ provider: "google" })` with `redirectTo` set to `/auth/callback?next=<current path>`. If the callback fails, go back to the previous page with "Đăng nhập chưa thành công, thử lại."
- [ ] **Step 4: `web/.env.example`** has variable names only: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. Without them the trip page still works and only the sign-in button is hidden.
- [ ] **Step 5: Check:** `npm test`, `npm run build` pass, including without the environment variables.

### Task 6: Deploy to Vercel and measure planning time

**Files:** Create `vercel.json`, `scripts/measure_plan.py`; Modify `README.md`

- [ ] **Step 1: `vercel.json`:**

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "services": {
    "web": { "root": "web/", "framework": "nextjs" },
    "api": {
      "root": "src/",
      "entrypoint": "travel_agent.api.app:app",
      "functions": { "**/*.py": { "maxDuration": 300 } }
    }
  },
  "rewrites": [
    { "source": "/api/(.*)", "destination": { "service": "api" } },
    { "source": "/(.*)", "destination": { "service": "web" } }
  ]
}
```

- [ ] **Step 2: `scripts/measure_plan.py --destination "Vũng Tàu" --days 3`** plans with the Supabase place catalogue and `serpapi_api_key=""`, `trial_serpapi_api_key=""`, doesn't save the trip, and prints the seconds for each step (`on_step`) and in total. The script refuses to run if the SerpAPI keys are not empty.
- [ ] **Step 3: Claude runs the script** once for 3 days and once for 7 days, then adds the maximum waits in `Settings` (`llm_plan_timeout` 60 seconds, `llm_fallback_timeout` 180 seconds) to get the worst case. If the worst case is over 240 seconds, the step 4 plan must split planning into several calls. Record the measurements at the end of this file.
- [ ] **Step 4: README** gets a section on running the new web app locally and a list of environment variables, names only.
- [ ] **Step 5: The project owner does this** (Claude guides each step and never enters keys for them):
  1. Create a Vercel project from the repo, with the repo root as the root directory and the "Services" preset.
  2. Enter the environment variables: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. The AI keys wait until step 4.
  3. Supabase: turn on Google in Authentication, switch to JWT signing keys if the old key type is in use, and add the Vercel address and `http://localhost:3000/**` to Redirect URLs.
  4. Google Cloud: add the callback address that Supabase shows.
- [ ] **Step 6: Claude checks the version on Vercel.** Services is in Beta. If the build doesn't work with the configuration above, switch to two Vercel projects, with `web` using a rewrite to the `api` address; the code doesn't change.

## Claude's acceptance checks for step 1

- [ ] Run the Python and web tests.
- [ ] In the browser with the saved Vũng Tàu trip: 1440x900 and 375x812, change days quickly many times, click cards and pins, a wrong link, `/?trip=<id>`.
- [ ] Sign in, return to the same trip, `/api/me` returns the right email, sign out. The project owner signs in themselves.
- [ ] The code sent to the browser doesn't contain `SUPABASE_SERVICE_KEY`.
- [ ] The Streamlit version still opens.

## Planning time measurements

Measured on 2026-12-22 on a local machine, Vũng Tàu, with the saved place catalogue and no SerpAPI calls. Runs that call SerpAPI take longer.

| Step | 3 days | 7 days |
|---|---|---|
| Research | 18.2s | 34.5s |
| Collect places | 2.6s | 1.5s |
| Plan the itinerary | 19.2s | 44.8s |
| Work out routes | 11.2s | 17.6s |
| Total | 51.1s | 98.4s |

In both runs Gemini reported being overloaded (503) at times and had to be retried. In the 7-day run, the first two planning answers were cut off partway.

Worst case: the planning step alone can wait 4 x 60 seconds and then 180 seconds for the fallback model, which is over 300 seconds. Step 4 therefore has to split planning into several calls.

## Differences from the plan

- `apiFetch` was not built in this step, because nothing on the web needs to send a token yet. Moved to step 2.
- Distances use Vietnamese formatting: "12 phút, 3,4 km".
- The measuring script replaces Google Maps with a fake instead of leaving the key empty, because with an empty key the app skips the place catalogue altogether.
- The project owner asked Claude to write the code itself instead of delegating to agy.
