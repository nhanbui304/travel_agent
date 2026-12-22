# Đi đây đi đó

Web lập lịch trình du lịch bằng tiếng Việt: nhập điểm đến, hoặc gửi ảnh lịch tour thấy trên TikTok, rồi nhận lịch theo ngày có giờ, quãng đường và bản đồ để sửa theo ý mình.

**Dùng ngay: [didaydido.vercel.app](https://didaydido.vercel.app)**. Muốn xem trước thì mở [chuyến mẫu Vũng Tàu](https://didaydido.vercel.app/demo), không cần đăng nhập.

[![Trang lịch của chuyến mẫu Vũng Tàu](docs/images/trip.jpg)](https://didaydido.vercel.app/demo)

## Làm được gì

- **Lập lịch từ điểm đến:** chọn số ngày, ngày đi, nhịp đi và phương tiện. Thường mất 1 đến 2 phút, đóng trang rồi mở lại vẫn làm tiếp.
- **Lập lịch từ ảnh hoặc chữ của tour:** app đọc các điểm dừng, tìm chúng trên Google Maps, tính đường đi, rồi báo chỗ đóng cửa hoặc ngày kết thúc quá muộn.
- **Sửa bằng tay:** kéo thả điểm giữa các ngày, đổi giờ, khóa giờ, đổi chỗ khác, sắp lại ngày cho đỡ đi đường, hoàn tác.
- **Thêm địa điểm gợi ý:** kéo từ khung bên phải sang lịch. App tự tìm giờ hợp, hoặc để ở cuối ngày.
- **Trợ lý:** nhắn yêu cầu sửa lịch hay hỏi về một quán. Lịch chỉ đổi khi bạn bấm đồng ý.
- **Chia sẻ:** gửi link chỉ xem hoặc cho sửa, mời theo email. Thay đổi hiện ngay cho người đang cùng mở.
- **Thời tiết từng ngày** và **tải lịch `.ics`** cho Google Calendar, Apple Calendar, Outlook.

### Lượt dùng

Đăng nhập bằng Google để lập lịch. Mỗi tài khoản có 5 lượt lập lịch miễn phí mỗi tuần, tính lại vào thứ Hai; cả app có thêm trần chung mỗi ngày. Lượt bị lỗi được trả lại. Đọc lịch tour, sửa lịch và nhắn trợ lý không tính lượt.

Muốn lập không giới hạn thì nhập key [Gemini](https://aistudio.google.com/apikey) và [Tavily](https://app.tavily.com/home) của bạn ở trang [Key riêng](https://didaydido.vercel.app/keys). Key chỉ nằm trong trình duyệt của bạn và được gửi kèm từng lần gọi, máy chủ không lưu.

## Công nghệ

| Phần | Dùng |
|---|---|
| Web (`web/`) | Next.js 16, React 19, MapLibre GL với bản đồ OpenFreeMap, dnd-kit |
| API (`src/travel_agent/`) | Python, FastAPI, LangGraph |
| Dữ liệu và đăng nhập | Supabase (Postgres, Google OAuth, Realtime) |
| AI | Gemini qua API tương thích OpenAI, có model dự phòng |
| Nguồn dữ liệu | Tavily (bài viết du lịch), SerpAPI (Google Maps), OpenRouteService (đường đi), Open-Meteo (thời tiết) |
| Chạy trên | Vercel, web và API chung một tên miền |

Chi tiết: [luồng lập lịch](docs/workflow.md), [các quyết định thiết kế](docs/design.md), [hệ thống giao diện](web/DESIGN.md).

## Chạy ở máy

Cần Python 3.11 trở lên, Node.js 20.9 trở lên và một project Supabase (xem phần dưới).

```powershell
git clone https://github.com/nhanbui304/travel_agent.git
cd travel_agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
Copy-Item web/.env.example web/.env.local
```

Điền `.env` và `web/.env.local`, rồi chạy mỗi khối một cửa sổ:

```powershell
python -m uvicorn travel_agent.api.app:app --app-dir src --port 8000
```

```powershell
cd web
npm install
npm run dev
```

Mở [http://localhost:3000](http://localhost:3000). Trang `/demo` xem được cả khi chưa có Supabase hay key nào.

### Biến môi trường

| Biến | Dùng để |
|---|---|
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | API đọc và ghi dữ liệu. Bắt buộc |
| `TRIAL_LLM_API_KEY`, `TRIAL_LLM_MODEL`, `TRIAL_LLM_BASE_URL` | AI dùng chung cho lượt miễn phí |
| `TRIAL_TAVILY_API_KEY` | Tìm bài viết du lịch. Trống thì dùng `TAVILY_API_KEY` |
| `TRIAL_SERPAPI_API_KEY` | Tìm địa điểm trên Google Maps. Trống thì dùng `SERPAPI_API_KEY` |
| `ORS_API_KEY` | Tính đường đi. Thiếu thì ước lượng theo khoảng cách |
| `TRIAL_WEEKLY_QUOTA`, `TRIAL_DAILY_GLOBAL_CAP` | Số lượt mỗi người mỗi tuần, trần chung mỗi ngày |
| `LIVE_PLACE_DETAILS` | `true` để API tải ảnh và đánh giá mới từ SerpAPI, tốn 1 đến 3 lượt cho mỗi địa điểm ở lần đầu. Mặc định tắt |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Đăng nhập ở phía web, đặt trong `web/.env.local` |

Danh sách đầy đủ nằm trong [.env.example](.env.example). `SUPABASE_SERVICE_KEY` có toàn quyền trên database, nên không bao giờ đặt nó trong biến `NEXT_PUBLIC_*`. Không commit `.env`.

### Supabase

1. Vào **SQL Editor**, chạy lần lượt mỗi file một lần: [quota](docs/supabase_quota.sql), [places](docs/supabase_places.sql), [trips](docs/supabase_trips.sql), [chat](docs/supabase_chat.sql), [place_details](docs/supabase_place_details.sql), [sharing](docs/supabase_sharing.sql), [jobs](docs/supabase_jobs.sql).
2. Trong [Google Cloud Console](https://console.cloud.google.com/apis/credentials), tạo **OAuth client ID** loại *Web application* với redirect URI `https://<project>.supabase.co/auth/v1/callback`.
3. Trong Supabase, bật **Authentication → Providers → Google** bằng client vừa tạo. Ở **URL Configuration**, thêm `http://localhost:3000/auth/callback` và `https://<tên miền>/auth/callback`.

## Đưa lên Vercel

[vercel.json](vercel.json) khai báo hai dịch vụ: web ở `/`, API ở `/api`. Đặt các biến ở trên trong **Settings → Environment Variables**, rồi chạy ở thư mục gốc:

```powershell
vercel deploy --prod
```

Project hiện chưa nối với GitHub, nên push lên `main` không tự cập nhật trang web.

## Kiểm tra

```powershell
$env:PYTHONPATH = "src"
pytest -q
```

```powershell
cd web
npm test
npm run lint
npm run build
```

Test không gọi SerpAPI thật.

## Credits

This project is based on the original AI Travel Agent example from
[awesome-llm-apps](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/starter_ai_agents/ai_travel_agent).

The original project is distributed under the
[Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
This project contains substantial modifications and additional features.
