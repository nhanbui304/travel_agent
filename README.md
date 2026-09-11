# AI Travel Planner

Trợ lý lập kế hoạch du lịch bằng tiếng Việt. Ứng dụng nghiên cứu điểm đến,
đọc thêm các nguồn web và tạo lịch trình theo số ngày người dùng chọn.

## Tính năng

- Nghiên cứu điểm tham quan, văn hóa, ẩm thực và trải nghiệm địa phương bằng SerpAPI.
- Dùng LLM API tương thích OpenAI để tạo itinerary tiếng Việt.
- Fetch nội dung chính từ các URL du lịch được tìm thấy để bổ sung ngữ cảnh.
- Tìm chuyến bay và khách sạn qua SerpAPI khi người dùng bật tùy chọn.
- Tạo đúng số ngày yêu cầu và chuyển mỗi hoạt động có giờ thành một event trong file `.ics`.
- Thêm itinerary vào Google Calendar khi chạy local và đã cấu hình OAuth.
- Giao diện Streamlit; workflow được điều phối bằng LangGraph.

## Tech stack

- **Python 3.11+**
- **Streamlit**: giao diện người dùng
- **LangGraph**: điều phối workflow
- **Agno**: xây dựng Researcher và Planner agent
- **OpenAI-compatible API**: OpenRouter hoặc provider tương thích khác
- **SerpAPI**: tìm kiếm web, chuyến bay và khách sạn
- **httpx + trafilatura**: fetch và trích xuất nội dung web
- **icalendar**: xuất lịch `.ics`
- **Google Calendar API**: tạo calendar riêng khi chạy local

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
SERPAPI_API_KEY=your_serpapi_key
LLM_API_KEY=your_llm_api_key
LLM_MODEL=nvidia/nemotron-3.5-lightning:free
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MAX_TOKENS=4096
LLM_TIMEOUT=90
OLLAMA_MODEL=llama3.2:3b
GOOGLE_CALENDAR_TIMEZONE=Asia/Ho_Chi_Minh
```

Không commit `.env`, API key, `credentials.json` hoặc `token.json`.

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

## Demo

Giao diện Streamlit khi chạy local được minh họa bằng screenshot trong phần
demo của project. Để đưa ảnh vào repository, lưu screenshot tại
`docs/images/streamlit-demo.png` rồi thêm:

```markdown
![Streamlit demo](docs/images/streamlit-demo.png)
```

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