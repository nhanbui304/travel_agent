# AI Travel Planner

Trợ lý lập kế hoạch du lịch bằng tiếng Việt. Ứng dụng nghiên cứu điểm đến,
đọc thêm các nguồn web và tạo lịch trình theo số ngày người dùng chọn.

## Tính năng

- Nghiên cứu điểm tham quan, văn hóa, ẩm thực và trải nghiệm địa phương bằng SerpAPI.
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
- **SerpAPI**: tìm kiếm web, chuyến bay và khách sạn
- **httpx + trafilatura**: fetch và trích xuất nội dung web
- **icalendar**: xuất lịch `.ics`
- **Google Calendar API**: tạo calendar riêng khi chạy local

## Sử dụng web public

Mở ứng dụng tại [AI Travel Planner trên Streamlit](https://travelagent-hjjytfk4i88unxxfgjgb3e.streamlit.app/).
Bạn không cần mở VS Code, terminal hoặc chạy Streamlit local để sử dụng web.

### 1. Tạo API key

Ứng dụng cần hai API key để nghiên cứu và lập lịch trình:

- [Tạo tài khoản và lấy SerpAPI key](https://serpapi.com/users/sign_up)
- [Tạo tài khoản và lấy OpenRouter API key](https://openrouter.ai/settings/keys)

Khuyến khích dùng OpenRouter vì cung cấp API tương thích OpenAI và cho phép chọn
nhiều model trong cùng một giao diện. Người dùng cần tự kiểm tra hạn mức, giá
và điều kiện sử dụng của từng provider/model.

### 2. Nhập cấu hình trong web

1. Mở mục **Cấu hình API** ở thanh bên trái.
2. Dán **SerpAPI key** vào ô `SerpAPI key`.
3. Dán **OpenRouter API key** vào ô `LLM API key`.
4. Ở ô `LLM model`, nhập model OpenRouter muốn dùng. Có thể bắt đầu với:

	```text
	nvidia/nemotron-3.5-lightning:free
	```

5. Giữ `LLM base URL` là:

	```text
	https://openrouter.ai/api/v1
	```

API key được nhập dưới dạng mật khẩu và chỉ dùng cho phiên chạy hiện tại.
Không gửi key qua chat, screenshot, URL hoặc commit vào GitHub.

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