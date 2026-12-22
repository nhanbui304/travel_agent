# AI Travel Planner

Trợ lý lập kế hoạch du lịch bằng tiếng Việt. Ứng dụng nghiên cứu điểm đến,
đọc thêm các nguồn web và tạo lịch trình theo số ngày người dùng chọn.

## Tính năng

- Nghiên cứu điểm tham quan, văn hóa, ẩm thực và trải nghiệm địa phương bằng Tavily.
- Dùng LLM API tương thích OpenAI để tạo itinerary tiếng Việt.
- Fetch nội dung chính từ các URL du lịch được tìm thấy để bổ sung ngữ cảnh.
- Tìm chuyến bay và khách sạn qua SerpAPI khi người dùng bật tùy chọn (đang thử nghiệm).
- Tạo đúng số ngày yêu cầu và chuyển mỗi hoạt động có giờ thành một event trong file `.ics`.
- Thêm itinerary vào Google Calendar khi chạy local và đã cấu hình OAuth (đang thử nghiệm).
- Giao diện Streamlit; workflow được điều phối bằng LangGraph.

## Tech stack

- **Python 3.11+**
- **Streamlit**: giao diện người dùng
- **LangGraph**: điều phối workflow
- **Agno**: xây dựng Researcher và Planner agent
- **OpenAI-compatible API**: OpenRouter hoặc provider tương thích khác
- **Tavily**: tìm kiếm web nghiên cứu điểm đến
- **SerpAPI**: tìm kiếm chuyến bay và khách sạn (chỉ cần cho tính năng thử nghiệm)
- **icalendar**: xuất lịch `.ics`
- **Google Calendar API**: tạo calendar riêng khi chạy local

## Sử dụng web public

Mở ứng dụng tại [AI Travel Planner trên Streamlit](https://travelagent-hjjytfk4i88unxxfgjgb3e.streamlit.app/).
Bạn không cần mở VS Code, terminal hoặc chạy Streamlit local để sử dụng web.

### 1. Dùng thử miễn phí

Nhấn **Đăng nhập với Google** ở thanh bên. Mỗi tài khoản Google có **5 lượt miễn phí
mỗi tuần** (reset 00:00 thứ Hai, giờ Việt Nam). Cả app có thêm trần chung mỗi ngày để
giữ hạn mức API miễn phí. Lượt chạy bị lỗi không bị trừ.

### 2. Hoặc dùng API key riêng

Mở **Dùng API key riêng** ở thanh bên và nhập:

- [Tavily key](https://app.tavily.com/home)
- LLM API key: [Gemini (Google AI Studio)](https://aistudio.google.com/apikey) hoặc
  [OpenRouter](https://openrouter.ai/settings/keys)

Mặc định model là `gemini-3.5-flash-lite` với base URL
`https://generativelanguage.googleapis.com/v1beta/openai/`. Dùng OpenRouter thì đổi
base URL thành `https://openrouter.ai/api/v1` và chọn model tương ứng.

Key chỉ dùng trong phiên hiện tại và không được lưu.

### 3. Tạo lịch trình

1. Nhập điểm đến, ví dụ `Hà Nội` hoặc `Nha Trang`.
2. Chọn số ngày và ngày bắt đầu chuyến đi.
3. Nếu cần, bật **Tìm chuyến bay** hoặc **Tìm khách sạn**.
4. Nhấn **Lập kế hoạch** và chờ ứng dụng nghiên cứu, fetch nguồn web rồi tạo itinerary.
5. Nhấn **Tải lịch trình (.ics)** để import vào Google Calendar, Apple Calendar,
	Outlook hoặc ứng dụng lịch khác.

> [!WARNING]
> **Lưu ý về các tính năng thử nghiệm**
>
> Các tính năng dưới đây hiện vẫn đang trong quá trình phát triển:
>
> - **Tìm chuyến bay / Tìm khách sạn:** Kết quả có thể thiếu, sai hoặc chưa được cập nhật. Không nên sử dụng làm căn cứ duy nhất để đặt chuyến bay hoặc phòng.
> - Các tính năng flight, hotel và Google Calendar bị ẩn trên bản public; bật bằng `ENABLE_EXPERIMENTAL=true`.
> - **Google Calendar:** Tính năng hiện chưa ổn định và chủ yếu phù hợp khi chạy local với OAuth. Không khuyến khích sử dụng trên web public.
> - **Xuất lịch trình:** Luồng được khuyến nghị là tạo itinerary và sử dụng **Tải lịch trình (.ics)**.
> - **OpenRouter:** Nếu model miễn phí bị quá tải hoặc cho kết quả không ổn định, hãy thử chọn một model cố định khác.
>
> Nếu không bật tính năng flight/hotel, ứng dụng vẫn có thể tạo itinerary dựa trên nghiên cứu về điểm đến.

> [!TIP]
>
> ### Import file `.ics` vào Google Calendar
>
> 1. Trong ứng dụng, nhấn **Tải lịch trình (.ics)** và lưu file về máy.
> 2. Mở [Google Calendar](https://calendar.google.com/).
> 3. Nhấn biểu tượng bánh răng, chọn **Cài đặt**.
> 4. Ở menu bên trái, chọn **Nhập và xuất**.
> 5. Trong phần **Nhập**, chọn file `.ics` vừa tải.
> 6. Chọn calendar muốn thêm lịch trình, rồi nhấn **Nhập**.
>
> Mỗi hoạt động có giờ sẽ được thêm thành một sự kiện riêng. Ngày hoặc hoạt động không có giờ sẽ được thêm dưới dạng sự kiện cả ngày.
>
> Nếu muốn giữ itinerary riêng biệt, nên tạo một calendar mới trước khi import.


## Setup

```powershell
git clone <URL_REPOSITORY>
cd ai_travel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Mở `.env` và điền các biến cần thiết:

```env
TAVILY_API_KEY=your_tavily_key
LLM_API_KEY=your_llm_api_key
LLM_MODEL=nvidia/nemotron-3.5-lightning:free
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MAX_TOKENS=8192
LLM_TIMEOUT=90
# Model dự phòng khi hết lượt trên endpoint Gemini (để trống để tắt)
LLM_FALLBACK_MODEL=gemma-4-31b-it
# Read timeout (giây) cho bước trích xuất nghiên cứu
LLM_EXTRACT_TIMEOUT=45
# Read timeout (giây) cho bước lập lịch trình
LLM_PLAN_TIMEOUT=60
# Read timeout (giây) cho model dự phòng
LLM_FALLBACK_TIMEOUT=180
OLLAMA_MODEL=llama3.2:3b
GOOGLE_CALENDAR_TIMEZONE=Asia/Ho_Chi_Minh
# Tuỳ chọn: chỉ cần cho tìm chuyến bay/khách sạn thử nghiệm (ENABLE_EXPERIMENTAL=true)
SERPAPI_API_KEY=
# Tuỳ chọn: key OpenRouteService để tính thời gian di chuyển và đề xuất tối ưu thứ tự
ORS_API_KEY=
```

Không commit `.env`, API key, `credentials.json` hoặc `token.json`.

## Bật chế độ dùng thử (cho người deploy)

1. **Key máy chủ:** điền `TRIAL_LLM_API_KEY` (Gemini) và `TRIAL_TAVILY_API_KEY`
   (hoặc `TAVILY_API_KEY`) vào `.env` hoặc Streamlit Secrets. `SERPAPI_API_KEY` / `TRIAL_SERPAPI_API_KEY`
   chỉ cần nếu bật tính năng thử nghiệm tìm chuyến bay/khách sạn (`ENABLE_EXPERIMENTAL=true`). Các key này không bao giờ hiển thị trên UI.
2. **Supabase (lưu lượt dùng & danh mục địa điểm):** tạo project free tại [supabase.com](https://supabase.com),
   vào **SQL Editor**, chạy nội dung [docs/supabase_quota.sql](docs/supabase_quota.sql) và
   [docs/supabase_places.sql](docs/supabase_places.sql) (tạo bảng `places` và `place_mentions`
   để lưu địa điểm thật từ Google Maps). Lấy `Project URL` và `service_role` key ở
   **Project Settings → API**, điền vào `SUPABASE_URL` / `SUPABASE_SERVICE_KEY`.
   Không có Supabase thì quota và danh mục địa điểm lưu trong bộ nhớ và mất khi app restart.
3. **Đăng nhập Google:** trong [Google Cloud Console](https://console.cloud.google.com/apis/credentials)
   tạo **OAuth client ID** loại *Web application*, thêm Authorized redirect URI
   `http://localhost:8501/oauth2callback` (local) và `https://<app>.streamlit.app/oauth2callback` (Cloud).
   Điền `client_id`, `client_secret` và một `cookie_secret` ngẫu nhiên theo mẫu
   [.streamlit/secrets.example.toml](.streamlit/secrets.example.toml) vào `.streamlit/secrets.toml`
   (local) hoặc mục Secrets của Streamlit Cloud.
4. Chỉnh hạn mức bằng `TRIAL_WEEKLY_QUOTA` (mặc định 5) và `TRIAL_DAILY_GLOBAL_CAP` (mặc định 100).
5. **Chế độ dev/test không cần đăng nhập:** đặt `OPEN_ACCESS=true` để mọi người dùng chung key của server mà không cần đăng nhập Google (vẫn áp dụng trần chung mỗi ngày `TRIAL_DAILY_GLOBAL_CAP`).

## Lưu trip & link

Mỗi lịch trình lập xong được tự động lưu và cấp link riêng dạng `?trip=<uuid>` để mở lại mà không gọi LLM.

- Trên Supabase SQL Editor, chạy một lần nội dung [docs/supabase_trips.sql](docs/supabase_trips.sql) (dùng chung `SUPABASE_URL` và `SUPABASE_SERVICE_KEY`). Không có Supabase thì trip chỉ lưu tạm trong bộ nhớ và mất khi app restart.
- `TRIP_RETENTION_DAYS` (mặc định `90`): số ngày không ai mở trước khi trip cũ tự động bị xóa (chạy dọn tối đa 1 lần mỗi ngày).

## Chat & bản đồ

- Bố cục rộng 3 cột khi đã có trip: **chat tư vấn** bên trái · **lịch trình theo ngày** (chọn bằng nút ngày `st.segmented_control`) ở giữa · **bản đồ pydeck** đánh số ghim và đường nối bên phải. Khi chưa có trip, màn hình đầu gộp ô chat bên trái với gợi ý bấm nhanh và form bên phải.
- Ô chat dùng chung hỗ trợ đính kèm 1 ảnh (`png`, `jpg`, `jpeg`, `webp`, tối đa 5 MB) và phân loại 5 ý định: lập lịch (điền sẵn form), hỏi 1 quán (tra Google Maps + tư vấn + nút **＋ Thêm vào ngày X, HH:MM**), tải lịch tour (tạo trip `source="uploaded"`), lưu danh sách quán kèm nhãn bữa ăn (`meals`), và hỏi đáp khác.
- Tin nhắn chat và tải lịch tour không trừ lượt dùng thử.
- Trên Supabase SQL Editor, chạy một lần nội dung [docs/supabase_chat.sql](docs/supabase_chat.sql) (idempotent) để thêm cột `places.meals`, cập nhật `upsert_places` hợp nhất nhãn bữa ăn, và thêm cột `trip_messages.payload`.

## Chạy local

```powershell
streamlit run app.py
```

Mở [http://localhost:8501](http://localhost:8501), nhập điểm đến, số ngày và
ngày bắt đầu, sau đó nhấn **Lập kế hoạch**. Flight và hotel là tùy chọn.
Sau khi có itinerary, có thể tải file `.ics` để import vào ứng dụng calendar.

Google Calendar cần thêm `credentials.json` ở thư mục gốc và chỉ phù hợp với
OAuth local. Khi deploy public, nên tạm dùng chức năng tải `.ics` hoặc triển
khai OAuth Web riêng cho từng user.

## Bản web mới (đang làm)

Giao diện Next.js trong `web/`, API FastAPI trong `src/travel_agent/api/`. Bản Streamlit vẫn là bản chính. Đã có trên bản web:

- Trang chủ (`/`): lập lịch mới, hoặc gửi ảnh / dán chữ lịch của công ty tour. Cần đăng nhập. Lập lịch tính vào lượt miễn phí mỗi tuần, đọc lịch tour thì không.
- `/new/<id>`: tiến độ lập lịch. Mỗi lần gọi API chỉ làm một bước nên không vượt 300 giây của Vercel; đóng trang rồi mở lại thì làm tiếp.
- `/trip/<id>`: xem, sửa tay, chia sẻ và sửa chung. `/trips`: chuyến của tôi, chuyến được mời, xóa chuyến.
- Trong `/trip/<id>`: khung chat trợ lý ở góc phải dưới (chỉ người được sửa chuyến; đoạn chat dùng chung cho mọi người sửa), dự báo thời tiết từng ngày của Open-Meteo (trình duyệt gọi thẳng, không cần khóa, gói miễn phí chỉ dành cho mục đích phi thương mại), "Sắp lại ngày" cho đỡ đi đường, "Tải lịch" ra file `.ics`.
- `/keys`: key Gemini, Tavily, SerpAPI riêng. Key chỉ lưu trong trình duyệt, gửi kèm từng lần gọi API, máy chủ không lưu. Đủ Gemini và Tavily thì lập lịch không tính lượt.
- `/demo`: chuyến mẫu, không cần đăng nhập, không gọi AI hay SerpAPI. Bản sửa chỉ nằm trên trình duyệt.

Chạy ở máy, mỗi khối một cửa sổ:

```bash
pip install -r requirements.txt -r src/requirements.txt uvicorn
python -m uvicorn travel_agent.api.app:app --app-dir src --port 8000
```

```bash
cd web
npm install
npm run dev
```

Mở `http://localhost:3000/trip/<id chuyến>`. Link cũ dạng `/?trip=<id>` cũng dùng được.

| Biến | Dùng ở |
|---|---|
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | API |
| Khóa AI, `TAVILY_API_KEY`, `SERPAPI_API_KEY` | API, để lập lịch và đọc lịch tour (giống bản Streamlit) |
| `ORS_API_KEY` | API, để tính đường đi khi sửa lịch; thiếu thì ước lượng theo khoảng cách |
| `LIVE_PLACE_DETAILS=true` | API, cho phép tải ảnh và đánh giá từ SerpAPI (mặc định tắt) |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Web, để bật đăng nhập (xem `web/.env.example`) |

Trước khi bật `LIVE_PLACE_DETAILS`, chạy `docs/supabase_place_details.sql` một lần trong Supabase. Mỗi địa điểm chỉ tốn lượt SerpAPI (1 đến 3) ở lần tải đầu tiên.

Chạy thêm `docs/supabase_sharing.sql` một lần trong Supabase trước khi deploy: quyền chia sẻ, số phiên bản, hoàn tác và báo thay đổi trực tiếp. Thiếu file này thì trang lịch trình không mở được.

Sau đó chạy `docs/supabase_jobs.sql` một lần: bảng giữ tiến độ lập lịch. Thiếu file này thì không lập được chuyến mới trên bản web.

`SUPABASE_SERVICE_KEY` không bao giờ được đặt trong biến `NEXT_PUBLIC_*`.

## Demo

![Streamlit demo](docs/images/streamlit-demo.png)


## Kiểm tra

```powershell
$env:PYTHONPATH = "src"
pytest -q
python -m compileall -q app.py src tests
```

## Tài liệu

- [Workflow LangGraph](docs/workflow.md)
- [Design decisions](docs/design.md)

## Credits

This project is based on the original AI Travel Agent example from
[awesome-llm-apps](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/starter_ai_agents/ai_travel_agent).

The original project is distributed under the
[Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
This project contains substantial modifications and additional features.