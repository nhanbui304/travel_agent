# AI Travel Planner

Trợ lý lập kế hoạch du lịch. Ứng dụng dùng LangGraph để điều phối nghiên cứu điểm đến, đọc thêm nội dung từ nguồn web, lập lịch trình theo ngày và xuất từng hoạt động thành sự kiện calendar.

## Tính năng

- Nghiên cứu điểm đến bằng SerpAPI.
- Lập lịch trình bằng LLM API tương thích OpenAI.
- Tạo đúng số ngày người dùng chọn.
- Ưu tiên điểm tham quan, trải nghiệm địa phương và nguồn web cụ thể.
- Fetch nội dung từ một số URL nghiên cứu để cung cấp thêm ngữ cảnh cho Planner.
- Tìm chuyến bay và khách sạn qua SerpAPI khi người dùng bật tùy chọn.
- Xuất `.ics` với mỗi hoạt động có giờ là một event riêng.
- Tạo Google Calendar riêng qua OAuth (khi chạy local).
- Chạy LangGraph local để quan sát từng node.

## Kiến trúc

```text
Streamlit UI
	|
	v
LangGraph
	|
	+--> Researcher + SerpAPI
	+--> Fetch source pages
	+--> Flight search (optional)
	+--> Hotel search (optional)
	+--> Planner + LLM API
	|
	+--> ICS export / Google Calendar
```

## Yêu cầu

- Python 3.11 hoặc mới hơn.
- SerpAPI key.
- LLM API key tương thích OpenAI, ví dụ OpenRouter.

+  Ollama chỉ cần nếu muốn chạy model local.

## Fist time?

```powershell
git clone <URL_REPOSITORY>
cd ai_travel
```

Nếu đã clone project trước đó và muốn lấy code mới:

```powershell
git pull origin main
```

## Chạy local

```powershell
cd ai_travel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run app.py
```

Mở `http://localhost:8501` và điền các API trong `.env`:

```env
SERPAPI_API_KEY=your_serpapi_key
LLM_API_KEY=your_llm_api_key
LLM_MODEL=nvidia/nemotron-3.5-lightning:free
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MAX_TOKENS=4096
LLM_TIMEOUT=90
OLLAMA_MODEL=llama3.2:3b
GOOGLE_CALENDAR_TIMEZONE=Asia/Ho_Chi_Minh
```

## Cách sử dụng

1. Nhập điểm đến, ví dụ `Hà Nội` hoặc `Nha Trang`.
2. Chọn số ngày và ngày bắt đầu chuyến đi.
3. Nhấn **Lập kế hoạch**.
4. Ứng dụng sẽ nghiên cứu điểm đến, đọc thêm các nguồn web và tạo lịch trình bằng tiếng Việt.
5. Chọn **Tải lịch trình (.ics)** để import vào Google Calendar hoặc ứng dụng lịch khác.
6. Nếu đã cấu hình Google OAuth local, chọn **Thêm vào Google Calendar** để tạo một calendar riêng.

Tìm chuyến bay và khách sạn là các tính năng tùy chọn. Nếu không chọn, ứng dụng chỉ lập itinerary và không gọi các API tìm kiếm tương ứng.

## Chạy test

```powershell
$env:PYTHONPATH = "src"
pytest -q
python -m compileall -q app.py src tests
```

## LLM provider

Ứng dụng dùng `OpenAIChat` với `LLM_BASE_URL`, nên có thể dùng OpenRouter hoặc provider tương thích OpenAI. Model free có thể bị rate limit hoặc quá tải; nên dùng model ID cố định thay vì `openrouter/free` để output ổn định hơn.

Nếu muốn chạy local bằng Ollama, mở phần Ollama đã được comment trong:

- `src/travel_agent/agents/researcher.py`
- `src/travel_agent/agents/planner.py`

Sau đó chạy:

```powershell
ollama pull llama3.2:3b
ollama serve
```

## Google Calendar local

Tính năng thêm vào Google Calendar cần OAuth:

1. Enable Google Calendar API trong Google Cloud.
2. Tạo OAuth Client loại Desktop app.
3. Tải file JSON và đặt tên `credentials.json` ở thư mục gốc project.
4. Thêm tài khoản Google vào Test users.
5. Chạy app và cấp quyền lần đầu.

Ứng dụng sẽ tạo `token.json` sau khi OAuth thành công. OAuth hiện phù hợp cho chạy local; khi deploy public cần chuyển sang OAuth Web application và lưu token riêng cho từng người dùng.

## LangGraph local

LangGraph chỉ cần chạy riêng khi muốn quan sát graph/node trên web:

```powershell
langgraph dev
```

Streamlit vẫn là giao diện chính và gọi LangGraph nội bộ. Cấu hình graph nằm trong `langgraph.json`.

## Credits

This project is based on the original AI Travel Agent example from
[awesome-llm-apps](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/starter_ai_agents/ai_travel_agent).

The original project is distributed under the
[Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
This project contains substantial modifications and additional features.