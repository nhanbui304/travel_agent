# Lập lịch đi nước ngoài, đợt 1: mỗi chuyến một thành phố

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps dùng checkbox (`- [ ]`).

**Goal:** Lập được lịch một thành phố ở nước ngoài (Singapore, Bangkok, Seoul, Tokyo...) với giá theo tiền nước đó kèm VND, đi lại bằng metro hoặc taxi, và ngày đầu, ngày cuối tính theo giờ bay.

**Architecture:** Trước khi tạo job, API xác định nước của điểm đến rồi lưu nước, loại tiền, tỷ giá và giờ bay vào `TripRequest`. Các bước sau chỉ đọc từ đó. Thời gian đi metro là ước tính tại chỗ theo khoảng cách, chỉ đường thật thì mở Google Maps.

**Tech Stack:** FastAPI, Pydantic, httpx, Next.js 16, Vitest, pytest. Không thêm thư viện.

**Spec:** mục "Quyết định đã chốt" bên dưới (chốt trong lúc trao đổi, không có file spec riêng).

## Quyết định đã chốt

1. Mỗi chuyến một thành phố. Lịch nhiều thành phố (Tokyo rồi Osaka) để đợt sau.
2. Gõ tên nước nhỏ như Singapore thì lập luôn. Gõ tên nước lớn như Nhật Bản thì app hiện vài thành phố để chọn một.
3. Chưa hỗ trợ Trung Quốc đại lục, vì Google Maps ở đó thiếu và lệch dữ liệu. Hong Kong, Ma Cao, Đài Loan thì có.
4. Thêm hai cách đi: "Metro, xe buýt + đi bộ" (`transit`) và "Taxi" (`taxi`). Ở nước ngoài mặc định là `transit`, ở Việt Nam vẫn là xe máy. User luôn đổi được.
5. Có hai ô không bắt buộc: giờ hạ cánh và giờ bay về. Có giờ thì ngày đầu, ngày cuối nhẹ lại.
6. Giá hiện bằng tiền nước đó, bên dưới là dòng nhỏ quy ra VND. Tỷ giá lấy một lần lúc lập lịch, lưu theo chuyến, có ngày lấy. Không có tỷ giá thì không hiện dòng VND.
7. Chuyến trong Việt Nam và chuyến cũ giữ nguyên cách hiển thị.

## Ngoài phạm vi

Vé máy bay, khách sạn, visa, giờ tàu thật, nhiều thành phố, bản Streamlit (`src/travel_agent/ui/`), và phần bản đồ trong trang lịch (khóa phạm vi, nút quay về, bỏ nghiêng) đang giao cho phiên khác.

## Global Constraints

- **Chỉ bắt đầu khi phiên đang chạy song song đã commit xong.** Phiên đó đang sửa `jobs.py`, `plan.py`, `plan_edit.py`, `trip_steps.py`, `TourForm.tsx`, `DayList.tsx`, `trip.ts`, `edit.ts`. Đọc lại các file này trước khi làm.
- Không gọi SerpAPI thật khi test. Chỉ chạy thật một chuyến ở Task 8, sau khi chủ dự án đồng ý.
- Chuyến cũ không có trường mới phải đọc được: `country="VN"`, `currency="VND"`, `rate=None`.
- Giá lưu bằng số nguyên theo đơn vị tiền của chuyến (5 SGD là `5`). Không đổi kiểu `int` của `price_min`, `price_max`.
- Python thụt bằng tab. Chữ trên giao diện là tiếng Việt, không emoji.
- Commit không ghi Claude là đồng tác giả.
- Test Python: `PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q`. Test web, chạy trong `web/`: `npm test`, `npm run lint`, `npm run build`.

## Review Focus

1. Chuyến cũ và chuyến trong nước: giá, cách đi, prompt không đổi. (Task 1, 3, 6)
2. AI hoặc dịch vụ tỷ giá bị lỗi: báo thử lại hoặc bỏ dòng VND, không âm thầm coi là Việt Nam, không trừ lượt miễn phí. (Task 2)
3. Hạ cánh 23:30 hoặc bay về lúc 01:00: ngày đó được phép trống, không báo lỗi, không nhét đủ 3 bữa. (Task 4)
4. Chi phí bằng 0 hoặc tỷ giá hỏng do trình duyệt gửi lên (`0`, âm, `NaN`): không hiện VND sai. (Task 1, 6)
5. Sửa lịch bằng chat ở chuyến nước ngoài: giá mới vẫn theo tiền nước đó, cách đi `transit` không bị đổi về xe máy. (Task 3)

## Cấu trúc file

```
src/travel_agent/services/countries.py      MỚI  bảng nước: tên, tiền, thành phố gợi ý
src/travel_agent/services/destinations.py   MỚI  từ chữ user gõ ra nước và thành phố
src/travel_agent/services/exchange_rate.py  MỚI  lấy tỷ giá ra VND
src/travel_agent/services/transit.py        MỚI  ước tính phút đi metro + đi bộ
src/travel_agent/models/trip_request.py          thêm nước, tiền, tỷ giá, giờ bay
web/lib/money.ts                            MỚI  hiện giá theo tiền của chuyến
web/lib/directions.ts                       MỚI  link Google Maps cho từng đoạn
web/lib/cities.ts                                thêm thành phố nước ngoài
```

---

### Task 1: Bảng nước và các trường mới của chuyến

**Files:** Create `services/countries.py`, `tests/test_countries.py`. Modify `models/trip_request.py`, `models/travel_preferences.py`, `services/trip_codec.py`, `workflows/trip_steps.py` (`_to_graph`). Test `tests/test_trip_codec.py`.

**Interfaces (Produces):**
- `Country(code: str, name: str, currency: str, cities: tuple[str, ...] = (), aliases: tuple[str, ...] = ())`, frozen dataclass. `cities` rỗng nghĩa là lập lịch luôn cho cả nước.
- `COUNTRIES: dict[str, Country]`, `find_country(text: str) -> Country | None` (khớp tên hoặc alias, qua `normalize_name`), `get_country(code: str) -> Country` (mã lạ thì trả Việt Nam).
- `TripRequest` và `TravelPreferences` thêm: `country: str = "VN"`, `currency: str = "VND"`, `arrive_time: time | None = None`, `leave_time: time | None = None`. Riêng `TripRequest` thêm `rate: float | None = None` (1 đơn vị tiền bằng bao nhiêu VND) và `rate_date: str = ""`.
- `Transport = Literal["motorbike", "car", "walk", "transit", "taxi"]`.

Bảng nước:

| Mã | Tên | Tiền | Thành phố gợi ý |
|---|---|---|---|
| VN | Việt Nam | VND | Hà Nội, Đà Nẵng, TP HCM |
| SG | Singapore | SGD | (lập luôn) |
| HK | Hong Kong | HKD | (lập luôn) |
| MO | Ma Cao | MOP | (lập luôn) |
| TH | Thái Lan | THB | Bangkok, Chiang Mai, Phuket |
| MY | Malaysia | MYR | Kuala Lumpur, Penang, Kota Kinabalu |
| ID | Indonesia | IDR | Bali, Jakarta, Yogyakarta |
| PH | Philippines | PHP | Manila, Cebu, Boracay |
| KH | Campuchia | USD | Phnom Penh, Siem Reap |
| LA | Lào | LAK | Viêng Chăn, Luang Prabang |
| JP | Nhật Bản | JPY | Tokyo, Osaka, Kyoto |
| KR | Hàn Quốc | KRW | Seoul, Busan, Jeju |
| TW | Đài Loan | TWD | Đài Bắc, Đài Trung, Cao Hùng |
| AU | Úc | AUD | Sydney, Melbourne |
| GB | Anh | GBP | London, Edinburgh |
| FR | Pháp | EUR | Paris, Nice |
| IT | Ý | EUR | Rome, Venice, Milan |
| DE | Đức | EUR | Berlin, Munich |
| ES | Tây Ban Nha | EUR | Barcelona, Madrid |
| CH | Thụy Sĩ | CHF | Zurich, Lucerne |
| US | Mỹ | USD | New York, Los Angeles, San Francisco |
| AE | UAE | AED | Dubai, Abu Dhabi |

Alias tối thiểu: tên tiếng Anh, thêm "Sing", "Nhật", "Hàn", "Thái", "Hồng Kông", "Macau", "Hoa Kỳ". Campuchia dùng USD vì nơi du lịch thường niêm yết USD.

- [ ] **Step 1: Viết test.** `find_country("singapore").code == "SG"`, `find_country("Nhật").code == "JP"`, `find_country("Huế") is None`, `find_country("Trung Quốc") is None`, `get_country("ZZ").code == "VN"`. Trong codec: chuyến có `country="SG", currency="SGD", rate=20000.0, rate_date="2026-12-22", transport="transit", arrive_time=time(10, 30)` đi một vòng `request_to_dict` rồi `request_from_dict` vẫn y nguyên; dict cũ đọc ra `VN`, `VND`, `None`; `rate` là `0`, `-1`, `"abc"`, `float("nan")` đều đọc ra `None`.
- [ ] **Step 2: Chạy test, thấy fail.**
- [ ] **Step 3: Viết code.** `_to_graph` truyền các trường mới sang `TravelPreferences`. Giờ bay lưu dạng `"HH:MM"` hoặc bỏ trống.
- [ ] **Step 4: Chạy toàn bộ test Python, tất cả pass.**
- [ ] **Step 5: Commit** `feat: keep the country, currency and flight times of a trip`.

### Task 2: Nhận ra nước, lấy tỷ giá, tạo job

**Files:** Create `services/destinations.py`, `services/exchange_rate.py`, `tests/test_destinations.py`, `tests/test_exchange_rate.py`. Modify `api/jobs.py`, `workflows/trip_steps.py`, `services/tour_import.py`, `web/lib/jobs.ts`. Test `tests/test_api_jobs.py`.

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `Destination(city: str, country_code: str, choose: tuple[str, ...] = ())`; `choose` khác rỗng nghĩa là user phải chọn thành phố.
  - `resolve_destination(text: str, llm: StructuredLLM, *, deadline: float) -> Destination`, raise `UnsupportedCountry` khi nước không có trong bảng.
  - `TripSteps.resolve_destination(text: str) -> Destination`.
  - `rate_to_vnd(currency: str) -> tuple[float, str] | None`, trả tỷ giá và ngày `YYYY-MM-DD`.
  - `POST /api/jobs` nhận thêm `country: str | None`, `arrive_time: time | None`, `leave_time: time | None`; `transport` thành `Transport | None`, `None` nghĩa là app tự chọn. Trả `201 {"id"}`, hoặc `200 {"country": "Nhật Bản", "choose": ["Tokyo", "Osaka", "Kyoto"]}`.
  - `TourSchedule.country_code: str = "VN"`, AI điền khi đọc tour.

Quy tắc:
- Thứ tự xác định: `country` do web gửi và có trong bảng, rồi `find_country(text)`, cuối cùng mới hỏi AI bằng schema `{kind: city|country|unknown, country_code}`. Web gửi `country` nên các thành phố quen không tốn lượt hỏi AI.
- AI trả `unknown`: 422 "Chưa rõ nơi này ở đâu. Bạn ghi thêm tên nước nhé, ví dụ Kyoto, Nhật Bản."
- `UnsupportedCountry`: 422 "App chưa hỗ trợ nước này."
- AI lỗi: 503 theo `friendly_ai_error`.
- Tất cả việc trên xảy ra **trước** khi trừ lượt miễn phí.
- Tỷ giá: `GET https://open.er-api.com/v6/latest/{currency}`, đọc `rates.VND` và `time_last_update_unix`, timeout 5 giây, nhớ trong 12 giờ. Phải hỏi theo tiền nước đó: hỏi theo VND thì SGD bị làm tròn còn `5e-05`, sai nhiều. `VND` hoặc lỗi thì trả `None`.
- Dịch vụ này miễn phí, không cần key, yêu cầu ghi nguồn (Task 6 làm).

- [ ] **Step 1: Viết test** với AI và httpx giả: "Singapore" và "Nhật Bản" không gọi AI; "Kyoto" gọi AI một lần ra `JP`; "Thượng Hải" (AI trả `CN`) raise `UnsupportedCountry`. Tỷ giá: đúng URL `/latest/SGD`, gọi lần hai lấy từ bộ nhớ, timeout trả `None`.
- [ ] **Step 2: Viết test API:** Singapore không gửi `transport` thì request lưu `transit`, `SGD`, có tỷ giá; Huế với `country="VN"` lưu `motorbike`, `VND`; user chọn `motorbike` cho Bali thì giữ `motorbike`; "Nhật Bản" trả 200 có `choose` và không tạo job; các nhánh 200, 422, 503 không làm giảm `api.left()`.
- [ ] **Step 3: Chạy test, thấy fail. Step 4: Viết code. Step 5: Chạy toàn bộ test Python, pass.** `FakeSteps` trong test cần thêm `resolve_destination`.
- [ ] **Step 6: Commit** `feat: work out the country of a destination before planning`.

### Task 3: Prompt và tìm địa điểm theo nước

**Files:** Modify `prompts/planner_prompts.py`, `prompts/researcher_prompts.py`, `prompts/chat_prompts.py`, `models/llm_schemas.py`, `models/chat_schemas.py`, `services/maps_search_service.py`, `services/routing_service.py`, `workflows/travel_graph.py`, `workflows/trip_steps.py`, `services/chat_service.py`, `services/trip_edits.py`, `api/chat.py`, `api/places.py`. Test các file test tương ứng.

**Interfaces (Produces):**
- `price_rule(country: Country) -> str` trong `planner_prompts.py`, là nơi duy nhất viết câu về giá: "Ước tính price_min, price_max ({currency}/người, số nguyên) theo giá thực tế hiện nay ở {name}...", giữ nguyên phần sau của câu hiện có.
- `build_plan_prompt(..., country: Country)`, `build_price_estimate_prompt(..., country)`, `build_advice_prompt(..., country)`. `PLANNER_INSTRUCTIONS`, `PRICE_ESTIMATE_INSTRUCTIONS` và `ADVICE_INSTRUCTIONS` bỏ câu nhắc VND và Việt Nam.
- `MapsSearchService(api_key: str, country: str = "VN")`, gửi `gl` bằng mã nước viết thường.
- `RoutingService(api_key: str, country: str = "VN")`, gửi `boundary.country`; khóa cache có thêm mã nước.

- [ ] **Step 1: Viết test.** Prompt cho Singapore có `SGD/người` và `ở Singapore`, không có `VND`; prompt cho Việt Nam vẫn có `VND/người` và `ở Việt Nam`. `gl == "sg"` và `boundary.country == "SG"` cho Singapore. Cùng tên địa điểm ở hai nước không dùng chung cache. `replan_day` ở chuyến `transit` gửi `transport="transit"`.
- [ ] **Step 2: Chạy test, thấy fail. Step 3: Viết code.** Mô tả field giá trong schema đổi "(VND)" thành "(theo loại tiền ghi trong yêu cầu)". `trip_edits.py` hiện đổi mọi cách đi lạ về `motorbike`: dùng `typing.get_args(Transport)` thay cho danh sách viết tay. Researcher bỏ chữ "Việt Nam", thêm quy tắc giữ tên địa điểm như biển hiệu hoặc Google Maps, không dịch sang tiếng Việt. Bản Streamlit dùng giá trị mặc định nên không phải sửa.
- [ ] **Step 4: `grep -rnE "VND|Việt Nam" src/travel_agent/prompts src/travel_agent/models` chỉ còn các chỗ định dạng tiền Việt. Chạy toàn bộ test Python, pass.**
- [ ] **Step 5: Commit** `feat: research and price trips by country`.

### Task 4: Giờ bay

**Files:** Modify `models/travel_preferences.py`, `prompts/planner_prompts.py` (`schedule_rules`), `services/plan_builder.py` (`fix_draft`), `services/trip_edits.py` (`replan_day`). Test `tests/test_plan_builder.py`, `tests/test_planner_prompts.py`, `tests/test_trip_edits.py`.

**Interfaces (Produces):** `TravelPreferences.day_window(day: int) -> tuple[int, int]`, tính bằng phút từ 0:00, mặc định `(0, 1440)`. Ngày 1: bắt đầu từ giờ hạ cánh cộng 120. Ngày cuối: kết thúc ở giờ bay trừ 180. Không quay vòng qua nửa đêm.

- [ ] **Step 1: Viết test.** Hạ cánh 10:30 thì ngày 1 là `(750, 1440)`; bay 15:00 thì ngày cuối kết thúc ở 720. `fix_draft`: ngày 1 không có bữa sáng 07:30 và không thêm lại bữa trưa 12:00 khi hạ cánh 10:30; ngày giữa vẫn đủ 3 bữa; hạ cánh 23:30 và bay 01:00 cho ngày trống, không raise; không có giờ bay thì kết quả y như cũ; chuyến 1 ngày áp dụng cả hai giới hạn. `replan_day` cho ngày 1 giữ giờ hạ cánh, cho ngày giữa thì không áp giờ bay.
- [ ] **Step 2: Chạy test, thấy fail. Step 3: Viết code.** `fix_draft` bỏ hoạt động có giờ bắt đầu ngoài khung và chỉ thêm bữa có giờ nằm trong khung. `schedule_rules` thêm dòng "Ngày 1 chỉ xếp từ 12:30 vì vừa hạ cánh, đi nhẹ" và "Ngày cuối chỉ xếp tới 12:00 để ra sân bay" khi có giờ bay. Các câu "mỗi ngày đủ 3 bữa" trong prompt thêm "trừ ngày có giới hạn giờ".
- [ ] **Step 4: Chạy toàn bộ test Python, pass. Step 5: Commit** `feat: plan lighter arrival and departure days`.

### Task 5: Thời gian đi metro và taxi

**Files:** Create `services/transit.py`, `tests/test_transit.py`. Modify `services/routing_service.py`, `services/travel_times.py`, `services/maps_links.py`. Test `tests/test_routing_service.py`, `tests/test_maps_links.py`, `tests/test_plan_edit.py` (đang chứa test của `TravelTimes`).

**Interfaces (Produces):**
- `WALK_KM = 1.2`; `estimate_transit(a: Point, b: Point) -> Leg`. Km là đường chim bay nhân 1.3. Tới 1.2 km: đi bộ 4.5 km/h. Xa hơn: 12 phút ra ga và chờ, cộng quãng đường ở 30 km/h.
- `RoutingService.matrix(coords, "transit")` tính tại chỗ, không gọi mạng. `"taxi"` dùng `driving-car`.
- `TravelTimes.legs(..., "transit")` luôn trả `estimated=True`.
- `maps_links._travelmode`: `transit` ra `transit`, `taxi` ra `driving`.

- [ ] **Step 1: Viết test.** 1.0 km ra 13 phút, 6.0 km ra 24 phút (khoảng cách sau khi nhân 1.3); hai điểm trùng nhau ra 0 phút; `matrix(..., "transit")` không gọi httpx và có đường chéo bằng 0; `legs` báo ước tính; `taxi` gọi đúng `/driving-car`.
- [ ] **Step 2: Chạy test, thấy fail. Step 3: Viết code. Step 4: Chạy toàn bộ test Python, pass.**
- [ ] **Step 5: Commit** `feat: estimate metro and walking times`.

### Task 6: Web hiện tiền và chỉ đường

**Files:** Create `web/lib/money.ts`, `web/lib/money.test.ts`, `web/lib/directions.ts`, `web/lib/directions.test.ts`. Modify `web/lib/trip.ts`, `web/components/StopRow.tsx`, `StopForm.tsx`, `DayList.tsx`, `TripEditor.tsx`, `web/app/trip.css`. Python: `models/itinerary.py` (`format_price`), `services/calendar_service.py`, `api/plan.py`.

**Interfaces (Produces):**
- `type Money = { currency: string; rate?: number; rateDate?: string }`; `Trip.money: Money`, `parseTrip` điền mặc định `{ currency: "VND" }`.
- `priceLines(min: number | undefined, max: number | undefined, money: Money): { main: string; vnd?: string } | undefined`.
- `legUrl(from: Activity, to: Activity, transport: string | undefined, km: number): string | undefined`, dùng tọa độ, `travelmode` là `transit`, `walking` hoặc `driving`; `transit` dưới 1.2 km là `walking`; thiếu tọa độ thì `undefined`.
- Python: `format_price(price_min, price_max, kind=None, currency="VND")`; tiền khác VND ra dạng `~5–8 SGD/người`.

- [ ] **Step 1: Viết test.** `priceLines(5, 8, {currency: "SGD", rate: 20000})` ra `5–8 SGD` và `khoảng 100.000–160.000đ`; VND ra đúng chuỗi như `formatPrice` hiện tại, không có dòng dưới; 0 và 0 ra "Miễn phí", không có dòng dưới; thiếu tỷ giá, tỷ giá 0 hoặc `NaN` thì không có dòng dưới; VND làm tròn tới 1.000đ, từ 100.000đ thì tới 10.000đ. `legUrl` cho 6 km `transit` có `travelmode=transit`, 0.8 km có `walking`.
- [ ] **Step 2: Chạy test, thấy fail. Step 3: Viết code.** Dòng VND là chữ nhỏ màu phụ dưới giá chính. Nhãn ô nhập trong `StopForm` là `Giá từ ({currency})`, riêng VND vẫn là `(đ)`. Ở chuyến `transit`, mỗi đoạn hiện "Đi bộ" hoặc "Metro, xe buýt", "khoảng N phút" và link "Chỉ đường". Cuối lịch có dòng nhỏ "Quy đổi theo tỷ giá ngày 22/12/2026, nguồn Exchange Rate API" có link tới `https://www.exchangerate-api.com`, chỉ khi có tỷ giá.
- [ ] **Step 4: `TRANSPORT` thêm** `transit: "đi metro và đi bộ"`, `taxi: "đi taxi"`.
- [ ] **Step 5: Chạy test Python, test web, lint, build, tất cả pass. Step 6: Commit** `feat: show local prices with dong and directions for each leg`.

### Task 7: Form và bản đồ trang chủ

**Files:** Modify `web/components/PlanForm.tsx`, `TourForm.tsx`, `web/lib/jobs.ts`, `web/lib/cities.ts`. Test `web/components/NewTrip.test.tsx`, `web/lib/cities.test.ts`.

**Interfaces:**
- Consumes: `POST /api/jobs` của Task 2.
- Produces: `City.country?: string` (không có nghĩa là `VN`). `startPlan` trả `Answer<{ id: string } | { country: string; choose: string[] }>`.

Thêm vào `CITIES`, không có biển trên bản đồ: Singapore (103.82, 1.35), Hong Kong (114.17, 22.32), Bangkok (100.50, 13.76), Chiang Mai (98.98, 18.79), Phuket (98.39, 7.88), Kuala Lumpur (101.69, 3.14), Bali (115.19, -8.41), Seoul (126.98, 37.57), Busan (129.08, 35.18), Tokyo (139.69, 35.68), Osaka (135.50, 34.69), Kyoto (135.77, 35.01), Đài Bắc (121.56, 25.03, cũng là "Taipei"), Paris (2.35, 48.86), London (-0.13, 51.51).

- [ ] **Step 1: Viết test.** Gõ "Singapore" thì ô "Đi bằng" chuyển sang `transit`, xóa rồi gõ "Huế" thì về `motorbike`; user đã tự chọn `taxi` thì gõ tiếp không bị đổi. Thành phố lạ và user chưa chọn cách đi thì gửi `transport: null`. Trả lời có `choose` thì hiện các nút thành phố, bấm "Tokyo" thì điền vào ô điểm đến và gửi lại với đúng số ngày, ngày đi. Có giờ bay thì gửi `arrive_time`, `leave_time`; trống thì không gửi. Form được giữ lại sau khi đăng nhập có cả hai giờ bay.
- [ ] **Step 2: Sửa test cũ:** `cities.test.ts` đang coi "Paris" là nơi không biết, đổi thành "Atlantis".
- [ ] **Step 3: Chạy test, thấy fail. Step 4: Viết code.** Placeholder ô điểm đến: "Tên thành phố hoặc nước". Hai ô giờ bay nằm trong phần gập "Có giờ bay?". `TourForm` thêm hai cách đi mới.
- [ ] **Step 5: Chạy test, lint, build, pass. Step 6: Commit** `feat: plan trips abroad from the form`.

### Task 8: Chạy thử thật

- [ ] **Step 1:** Mở web với API giả, xem trên máy tính và cỡ điện thoại: form với Singapore, chọn thành phố cho Nhật Bản, trang lịch có giá SGD và link chỉ đường. Xem màu nền bản đồ ở Singapore, vì `mapStyle.json` có lớp tô riêng cho Việt Nam; nếu đất và biển khó phân biệt thì báo lại trước khi sửa.
- [ ] **Step 2:** Bấm vài link chỉ đường, kiểm tra Google Maps mở đúng chế độ tàu và đúng hai điểm.
- [ ] **Step 3: Hỏi chủ dự án trước**, rồi chạy thật đúng một chuyến Singapore 3 ngày, hạ cánh 10:30, bay về 15:00. Kiểm tra: mọi ghim nằm ở Singapore, giá hợp lý theo SGD, ngày đầu không có bữa sáng, ngày cuối dừng trước 12:00.
- [ ] **Step 4:** Mở một chuyến cũ và lập một chuyến Việt Nam bằng dữ liệu giả, so với trước: giá, cách đi, thời gian không đổi.
- [ ] **Step 5:** Cập nhật `README.md`: có đi nước ngoài, danh sách nước, giới hạn một thành phố mỗi chuyến.
