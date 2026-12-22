# Web mới, bước 1: nền tảng và trang Lịch trình chỉ xem

> **For agentic workers:** task này do agy thực hiện qua skill `delegate`, từng task một. Steps dùng checkbox (`- [ ]`).

**Goal:** Mở một chuyến đã lưu trên web Next.js mới (danh sách ngày, bản đồ, chuyển ngày kiểu GTA) và đăng nhập được bằng Google, chạy trên Vercel.

**Architecture:** Một dự án Vercel, hai service: `web/` (Next.js) và `src/` (FastAPI trong package `travel_agent`). `/api/*` vào FastAPI, còn lại vào Next.js. API dùng lại `trip_store`, `trip_codec`. Bản Streamlit không đổi.

**Tech Stack:** Next.js 16 (App Router, TypeScript), MapLibre GL 5, `@supabase/ssr`, Vitest; FastAPI, PyJWT[crypto], Python 3.13.

**Spec:** `docs/superpowers/specs/2026-12-22-web-app-editable-trips-design.md`

## Phạm vi của bước này

Có: đọc chuyến, danh sách ngày, bản đồ, đăng nhập, link `?trip=` cũ, đo thời gian tạo lịch.
Chưa có: sửa (bước 2), chia sẻ và phân quyền (bước 3), trang chủ và Dùng thử (bước 4), chat và .ics (bước 5).
Chi tiết địa điểm xổ xuống chuyển sang bước 2, vì nó gọi SerpAPI. **Bước 1 không gọi SerpAPI lần nào.**
Bước 2 tới 6 có kế hoạch riêng, viết khi bước trước xong.

## Global Constraints

- Không gọi SerpAPI thật, trong test lẫn khi thử tay.
- Không sửa `app.py`, `requirements.txt` ở gốc, và `src/travel_agent/ui/`.
- `SUPABASE_SERVICE_KEY` và mọi key AI chỉ có ở service Python. Biến `NEXT_PUBLIC_*` chỉ gồm URL Supabase và publishable key.
- Không in, log hay trả key, token, `owner_email` ra ngoài.
- Chữ trên giao diện là tiếng Việt, không emoji trang trí. Màu: `#1f6f5c`, `#f4a83a`, `#f7f5ef`; màu từng ngày chép từ `DAY_COLORS` (`ui/trip_board.py:47`).
- Python thụt bằng tab như code hiện có.
- Không copy code của TREK (AGPL).
- agy không commit, push hay deploy. Claude hỏi chủ dự án trước khi commit.
- Test Python: `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q` (mốc: 305 passed, 3 xfailed). Test web: `npm test` trong `web/`.

## Review Focus

1. Chuyến cũ thiếu trường (không tọa độ, giờ, ảnh, `legs`): trang vẫn hiện, không trắng. (Task 3, 4)
2. Bấm đổi ngày liên tục: dừng đúng ở ngày bấm sau cùng. (Task 4)
3. Link sai hoặc chuyến đã xóa: báo rõ, khác với lỗi mạng. (Task 1, 3)
4. Token hết hạn, sai dự án, hoặc ký kiểu khác: trả 401, không trả 500. (Task 2)
5. Đăng nhập xong phải quay lại đúng chuyến đang xem, và không bị dẫn sang web khác. (Task 5)

## Cấu trúc file

```
vercel.json                          định tuyến hai service
src/requirements.txt                 thư viện cho API, không có Streamlit
src/.python-version                  3.13
src/travel_agent/api/app.py          tạo FastAPI app, gắn router
src/travel_agent/api/deps.py         settings, trip store, người dùng hiện tại
src/travel_agent/api/trips.py        đọc chuyến
src/travel_agent/api/auth.py         kiểm tra token Supabase
scripts/measure_plan.py              đo thời gian tạo lịch
tests/conftest.py                    chặn SerpAPI trong toàn bộ test
web/app/page.tsx                     trang tạm, chuyển link ?trip= cũ
web/app/trip/[id]/page.tsx           trang Lịch trình
web/app/auth/callback/route.ts       nhận kết quả đăng nhập
web/components/{DayTabs,DayList,TripMap,AuthButton}.tsx
web/lib/{api,trip,mapCamera,nextPath}.ts
web/lib/supabase/{client,server,proxy}.ts, web/proxy.ts
```

---

### Task 1: API đọc chuyến đi

**Files:** Create `src/requirements.txt`, `src/.python-version`, `src/travel_agent/api/{__init__,app,deps,trips}.py`, `tests/conftest.py`, `tests/test_api_trips.py`

**Interfaces:**
- Consumes: `SupabaseTripStore(url, key).get(trip_id) -> tuple[TripRequest, Itinerary] | None`, `request_to_dict`, `itinerary_to_dict`, `Settings.load()`
- Produces:
  - `travel_agent.api.app:app`
  - `deps.get_trip_store() -> TripStore` (FastAPI dependency, test thay bằng `app.dependency_overrides`)
  - `GET /api/health` → `{"status": "ok"}`
  - `GET /api/trips/{trip_id}` → `{"id": str, "request": {...}, "itinerary": {...}}`

- [ ] **Step 1: `tests/conftest.py`** có fixture `autouse` thay `socket.getaddrinfo`; host chứa `serpapi` thì ném `RuntimeError("SerpAPI bị chặn trong test")`, host khác đi qua bình thường.
- [ ] **Step 2: Viết test fail** trong `tests/test_api_trips.py`, dùng `InMemoryTripStore`:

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
	assert "secret-host" not in response.text  # lỗi giả của store chứa chuỗi này
```

- [ ] **Step 3: Chạy test**, phải fail vì chưa có `travel_agent.api`.
- [ ] **Step 4: Viết API.** Bỏ `duration_matrix` và `distance_matrix` khỏi từng ngày trước khi trả. Lỗi store: log loại lỗi, trả 503 `"Chưa tải được chuyến đi, thử lại sau."`. 404: `"Không tìm thấy chuyến đi này."`. Đặt route `def` thường, vì store dùng httpx đồng bộ. Tắt `/docs`, `/redoc`, `/openapi.json`.
- [ ] **Step 5: `src/requirements.txt`**: `fastapi`, `PyJWT[crypto]`, `agno>=2.2.10`, `openai`, `tavily-python`, `google-search-results`, `icalendar`, `python-dotenv`, `langgraph`, `httpx`, `trafilatura`. Cài thêm `fastapi` và `uvicorn` vào `.venv`.
- [ ] **Step 6: Chạy lại toàn bộ test.** Mong đợi: không test cũ nào fail.

### Task 2: Kiểm tra đăng nhập ở API

**Files:** Create `src/travel_agent/api/auth.py`, `tests/test_api_auth.py`; Modify `api/app.py`, `api/deps.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class User: id: str; email: str`
  - `verify_token(token: str, *, signing_key, issuer: str) -> User`, ném `InvalidToken`
  - `deps.optional_user() -> User | None`: không có header thì `None`, token sai thì 401
  - `deps.require_user() -> User`: không có thì 401 `"Bạn cần đăng nhập."`
  - `GET /api/me` → `{"email": str}`

- [ ] **Step 1: Viết test fail**, tự tạo cặp khóa ES256 trong test:

```python
def test_valid_token_returns_lowercase_email(): ...   # "A@Gmail.com" -> "a@gmail.com"
def test_me_without_token_is_401(): ...
@pytest.mark.parametrize("bad", ["expired", "wrong_issuer", "wrong_audience", "other_key", "hs256", "alg_none", "no_email", "garbage"])
def test_bad_token_is_401(bad): ...
def test_jwks_unreachable_is_503(): ...
```

- [ ] **Step 2: Viết code** với `jwt.PyJWKClient(f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json")`, giữ một client dùng chung. Chỉ nhận `ES256`, `RS256`; `audience="authenticated"`; `issuer=f"{SUPABASE_URL}/auth/v1"`; bắt buộc có `exp`, `sub`, `email`.
- [ ] **Step 3: Chạy test**, pass hết.

### Task 3: Trang Lịch trình, phần danh sách

**Files:** Create `web/` bằng `create-next-app` (TypeScript, App Router, ESLint, không Tailwind), `web/lib/{api,trip}.ts`, `web/components/{DayTabs,DayList}.tsx`, `web/app/page.tsx`, `web/app/trip/[id]/page.tsx`, `web/lib/trip.test.ts`, `web/components/DayList.test.tsx`; Modify `.gitignore` (`web/node_modules/`, `web/.next/`, `web/.env*.local`, `.vercel/`)

**Interfaces:**
- Consumes: `GET /api/trips/{id}`
- Produces:
  - `web/lib/trip.ts`: kiểu `Trip`, `Day`, `Activity`, `Leg = [minutes: number, km: number] | null` khớp `trip_codec.py`; `type DaySelection = number | "all"`; `parseTrip(json: unknown): Trip`
  - `loadTrip(id: string): Promise<{ status: "ok"; trip: Trip } | { status: "missing" } | { status: "error" }>`
  - `<DayTabs days selected onSelect />`, `<DayList trip selected activeKey onActivate />`; `activityKey(day: number, index: number): string` → `"2-0"`

- [ ] **Step 1: Viết test fail:**
  - `parseTrip` với hoạt động chỉ có `title`: không ném lỗi, `start_time` là `undefined`, `legs` là `[]`.
  - `DayList` của hoạt động đó: có tên, không có chữ `undefined`, `null`, `NaN`.
  - `DayList` với `legs: [[12, 3.4]]`: hiện `12 phút · 3.4 km` giữa hai điểm.
  - `warnings` của ngày được hiện.
  - `loadTrip`: 404 → `missing`; 503 và mất mạng → `error`.
- [ ] **Step 2: Viết code.** Đổi ngày chỉ đổi state ở trình duyệt, không tải lại dữ liệu. `missing`: "Không tìm thấy chuyến đi này. Có thể link sai hoặc chuyến đã bị xóa." `error`: "Chưa tải được chuyến đi." kèm nút "Thử lại".
- [ ] **Step 3: Trang `/`**: có `?trip=<uuid hợp lệ>` thì chuyển sang `/trip/<uuid>`; nếu không thì hiện tên app và dòng "Trang chủ đang được làm."
- [ ] **Step 4: Chạy local.** `next.config.ts` chuyển `/api/*` về `http://127.0.0.1:8000` chỉ khi `NODE_ENV` là `development`. Thêm vào `.claude/launch.json` hai cấu hình: `web` cổng 3000 và `api` (`uvicorn travel_agent.api.app:app --app-dir src --port 8000`). File này không commit.
- [ ] **Step 5: Kiểm tra:** `npm test`, `npm run lint`, `npm run build` đều pass.

### Task 4: Bản đồ và chuyển ngày kiểu GTA

**Files:** Create `web/lib/mapCamera.ts`, `web/lib/mapCamera.test.ts`, `web/components/TripMap.tsx`; Modify `web/app/trip/[id]/page.tsx`

**Interfaces:**
- Consumes: `Trip`, `DaySelection`, `activityKey`
- Produces:
  - `type Pin = { key: string; day: number; order: number; lat: number; lon: number; title: string; color: string }`
  - `pinsForDay(trip: Trip, selected: DaySelection): Pin[]`
  - `runDayTransition(map: MapLike, from: Pin[], to: Pin[], opts: { reducedMotion: boolean; onReveal: () => void }): () => void`, giá trị trả về là hàm hủy
  - `<TripMap trip selected activeKey onActivate />`

- [ ] **Step 1: Viết test fail** với map giả và đồng hồ giả:
  - `pinsForDay` bỏ điểm thiếu tọa độ, giữ đúng số thứ tự của điểm còn lại.
  - Chuyển ngày bình thường gọi lần lượt: `easeTo` 650 ms, `onReveal` ở 650 ms, `flyTo` 900 ms ở 800 ms, `easeTo` về `pitch: 0` 400 ms ở 1700 ms.
  - Gọi hàm hủy ở 700 ms: không còn lệnh nào chạy sau đó.
  - `reducedMotion: true`: chỉ một lệnh nhảy thẳng, không hẹn giờ.
  - `to` rỗng: không gọi lệnh camera nào, vẫn gọi `onReveal`.
- [ ] **Step 2: Viết code**, lấy số liệu và thứ tự từ `state.runGtaDayTransition` (`ui/trip_board.py:2725`). Nền bản đồ: cùng URL OpenFreeMap như bản cũ. Tạo map một lần, đổi ngày không tạo lại. Tháo component thì hủy hoạt cảnh và gọi `map.remove()`.
- [ ] **Step 3: Nối danh sách và bản đồ:** bấm thẻ thì ghim nổi lên và bản đồ lướt tới; bấm ghim thì thẻ cuộn vào tầm nhìn. Bản đồ lỗi thì danh sách vẫn dùng được, chỗ bản đồ ghi "Không tải được bản đồ."
- [ ] **Step 4: Bố cục:** từ 900 px trở lên danh sách trái, bản đồ phải. Dưới 900 px bản đồ ở trên, danh sách ở dưới, không cuộn ngang.
- [ ] **Step 5: Kiểm tra:** `npm test`, `npm run build` pass.

### Task 5: Đăng nhập Google

**Files:** Create `web/lib/supabase/{client,server,proxy}.ts`, `web/proxy.ts`, `web/lib/nextPath.ts`, `web/lib/nextPath.test.ts`, `web/app/auth/callback/route.ts`, `web/components/AuthButton.tsx`, `web/.env.example`; Modify `web/app/layout.tsx`, `web/lib/api.ts`

**Interfaces:**
- Consumes: `GET /api/me`
- Produces: `safeNextPath(value: string | null): string`; `apiFetch(path: string, init?: RequestInit): Promise<Response>` gắn `Authorization: Bearer` khi đã đăng nhập

- [ ] **Step 1: Test fail cho `safeNextPath`:** `"/trip/abc?x=1"` giữ nguyên; `null`, `""`, `"https://evil.com"`, `"//evil.com"`, `"/\\evil.com"`, `"trip/abc"` đều trả `"/"`.
- [ ] **Step 2: Viết code** theo hướng dẫn Next.js của Supabase (`docs/guides/auth/server-side/creating-a-client`). `proxy.ts` chỉ làm mới phiên bằng `getClaims()`, **không** chuyển người chưa đăng nhập đi đâu, vì xem chuyến không cần đăng nhập. Matcher bỏ qua `/api`.
- [ ] **Step 3: `AuthButton`:** chưa đăng nhập hiện "Đăng nhập"; đã đăng nhập hiện email và "Đăng xuất". Gọi `signInWithOAuth({ provider: "google" })` với `redirectTo` là `/auth/callback?next=<đường dẫn hiện tại>`. Lỗi ở callback thì về lại trang cũ với dòng "Đăng nhập chưa thành công, thử lại."
- [ ] **Step 4: `web/.env.example`** chỉ có tên biến: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. Thiếu biến thì trang xem chuyến vẫn chạy, chỉ ẩn nút đăng nhập.
- [ ] **Step 5: Kiểm tra:** `npm test`, `npm run build` pass, cả khi không có biến môi trường.

### Task 6: Đưa lên Vercel và đo thời gian tạo lịch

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

- [ ] **Step 2: `scripts/measure_plan.py --destination "Vũng Tàu" --days 3`** tạo lịch bằng kho địa điểm Supabase với `serpapi_api_key=""` và `trial_serpapi_api_key=""`, không lưu chuyến, in số giây từng bước (`on_step`) và tổng. Script từ chối chạy nếu key SerpAPI chưa rỗng.
- [ ] **Step 3: Claude chạy script** một lần cho 3 ngày, một lần cho 7 ngày, rồi cộng thêm các mức chờ tối đa trong `Settings` (`llm_plan_timeout` 60 giây, `llm_fallback_timeout` 180 giây) để ra trường hợp xấu nhất. Xấu nhất trên 240 giây thì kế hoạch bước 4 phải chia việc tạo lịch thành nhiều lượt gọi. Ghi số đo vào cuối file này.
- [ ] **Step 4: README** thêm mục chạy web mới ở máy và danh sách biến môi trường, chỉ ghi tên biến.
- [ ] **Step 5: Chủ dự án làm** (Claude hướng dẫn từng bước, không nhập key thay):
  1. Tạo dự án Vercel từ repo, thư mục gốc là gốc repo, preset "Services".
  2. Nhập biến môi trường: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. Các key AI để tới bước 4.
  3. Supabase: bật Google trong Authentication, chuyển sang JWT signing keys nếu đang dùng khóa kiểu cũ, thêm địa chỉ Vercel và `http://localhost:3000/**` vào Redirect URLs.
  4. Google Cloud: thêm địa chỉ callback mà Supabase hiển thị.
- [ ] **Step 6: Claude kiểm tra bản trên Vercel.** Services đang là bản Beta. Nếu build không chạy được với cấu hình trên thì chuyển sang hai dự án Vercel, `web` dùng rewrite tới địa chỉ của `api`; code không đổi.

## Claude nghiệm thu bước 1

- [ ] Tự chạy test Python và web.
- [ ] Trên trình duyệt với chuyến Vũng Tàu đã lưu: 1440x900 và 375x812, đổi ngày nhanh nhiều lần, bấm thẻ và ghim, link sai, `/?trip=<id>`.
- [ ] Đăng nhập, quay lại đúng chuyến, `/api/me` trả đúng email, đăng xuất. Chủ dự án tự đăng nhập.
- [ ] Mã gửi xuống trình duyệt không chứa `SUPABASE_SERVICE_KEY`.
- [ ] Bản Streamlit vẫn mở được.

## Số đo thời gian tạo lịch

Đo ngày 2026-12-22 ở máy local, Vũng Tàu, kho địa điểm đã lưu, không gọi SerpAPI. Khi có gọi SerpAPI sẽ lâu hơn.

| Bước | 3 ngày | 7 ngày |
|---|---|---|
| Nghiên cứu | 18,2s | 34,5s |
| Lấy địa điểm | 2,6s | 1,5s |
| Lập lịch | 19,2s | 44,8s |
| Tính đường đi | 11,2s | 17,6s |
| Tổng | 51,1s | 98,4s |

Cả hai lần Gemini đều có lượt báo quá tải (503) và phải thử lại. Lần 7 ngày, hai câu trả lời lập lịch đầu bị cắt giữa chừng.

Xấu nhất: riêng bước lập lịch có thể chờ 4 lần x 60 giây rồi thêm model dự phòng 180 giây, vượt 300 giây. Vì vậy bước 4 phải chia việc tạo lịch thành nhiều lượt gọi.

## Khác với kế hoạch

- Không làm `apiFetch` ở bước này, vì chưa có gì trên web cần gửi token. Chuyển sang bước 2.
- Khoảng cách viết kiểu Việt Nam: "12 phút, 3,4 km".
- Script đo thay Google Maps bằng bản giả thay vì để trống key, vì key trống thì app bỏ luôn kho địa điểm.
- Chủ dự án yêu cầu Claude tự code, không giao agy.
