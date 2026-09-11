# Travel workflow

Tài liệu này mô tả workflow LangGraph và các dịch vụ được gọi trong AI Travel Planner.

## Tổng quan

Graph được đăng ký trong `langgraph.json` bằng entrypoint:

```text
src/travel_agent/workflows/langgraph_entry.py:graph
```

Luồng chính:

```mermaid
flowchart TD
    START([__start__]) --> research[research]
    research --> fetch[fetch_sources]
    fetch --> flights{include_flights?}
    flights -->|Có| search_flights[search_flights]
    flights -->|Không| hotels{include_hotels?}
    search_flights --> hotels
    hotels -->|Có| search_hotels[search_hotels]
    hotels -->|Không| plan[plan_itinerary]
    search_hotels --> plan
    plan --> END([__end__])
```

Streamlit là giao diện chính. Khi chạy `langgraph dev`, LangGraph Studio sử dụng cùng workflow để xem state, node và kết quả từng bước.

## State đầu vào

Graph nhận các trường chính sau:

| Trường | Ý nghĩa |
| --- | --- |
| `destination` | Điểm đến, ví dụ `Hà Nội` |
| `num_days` | Số ngày cần lập lịch trình |
| `start_date` | Ngày bắt đầu, dạng `YYYY-MM-DD` |
| `include_flights` | Có tìm chuyến bay hay không |
| `include_hotels` | Có tìm khách sạn hay không |
| `departure_airport` | Mã sân bay khởi hành, ví dụ `SGN` |
| `adults` | Số người lớn khi tìm khách sạn |

`langgraph_entry.py` chuyển state này thành `TravelPreferences`. Sân bay đến được suy ra từ destination bằng `_destination_airport` khi destination nằm trong danh sách hỗ trợ.

## Chi tiết từng node

### `research`

- Gọi `create_researcher()`.
- Model sử dụng `OpenAIChat` với `LLM_BASE_URL`, `LLM_MODEL` và `LLM_API_KEY`.
- Agent có `SerpApiTools`, nên có thể gọi `search_google` cho các truy vấn nghiên cứu.
- Kết quả được lưu vào `research_results`.
- Researcher được yêu cầu tìm điểm tham quan, hoạt động địa phương, nguồn chính thức và nguồn du lịch uy tín.

Node này là bước duy nhất tạo nghiên cứu bằng agent. Nếu LLM hoặc SerpAPI lỗi, workflow có thể dừng và Streamlit hiển thị lỗi cho người dùng.

### `fetch_sources`

- Trích tối đa 5 URL HTTP/HTTPS từ `research_results`.
- Bỏ qua localhost, loopback và địa chỉ IP private.
- Dùng `httpx` với timeout 10 giây cho mỗi URL.
- Dùng `trafilatura` để lấy nội dung chính của trang.
- Giới hạn nội dung mỗi trang ở 8.000 ký tự.
- Bỏ qua trang lỗi và tiếp tục bằng kết quả Researcher ban đầu.

Kết quả được lưu vào `fetched_pages`. Đây là HTTP fetch trực tiếp, không phải một tool của LLM agent.

### `search_flights`

Node này chỉ chạy khi `include_flights=True`.

- Kiểm tra `departure_airport` phải có giá trị.
- Gọi `TravelSearchService.search_flights()`.
- Service sử dụng SerpAPI `GoogleSearch` để lấy chuyến bay.
- Kết quả được chuẩn hóa thành các model flight rồi chuyển thành dictionary trong workflow state.

Nếu không bật tìm chuyến bay, graph đi thẳng tới nhánh kiểm tra khách sạn.

### `search_hotels`

Node này chỉ chạy khi `include_hotels=True`.

- Gọi `TravelSearchService.search_hotels()`.
- Service sử dụng SerpAPI `GoogleSearch`.
- Kết quả được chuẩn hóa thành các model hotel rồi chuyển thành dictionary trong workflow state.

Nếu không bật tìm khách sạn, graph đi thẳng tới `plan_itinerary`.

### `plan_itinerary`

- Ghép `research_results`, `fetched_pages`, `flight_results` và `hotel_results` vào prompt.
- Gọi `create_planner()` với `OpenAIChat`.
- Planner tạo lịch trình tiếng Việt theo từng ngày.
- `parse_itinerary_text()` chuyển output Markdown-like thành `Itinerary`.
- Kiểm tra output có ngày và đúng tập ngày người dùng yêu cầu.
- Nếu thiếu hoặc thừa ngày, Planner được gọi lại một lần bằng repair prompt.
- Gắn ngày bắt đầu, kết quả chuyến bay và khách sạn vào itinerary.

Đây là node cuối trước khi graph kết thúc. Việc xuất ICS hoặc tạo Google Calendar được thực hiện sau workflow, từ giao diện/service calendar, không phải node LangGraph riêng.

## Các trường hợp rẽ nhánh

| Flight | Hotel | Node được gọi sau `fetch_sources` |
| --- | --- | --- |
| Tắt | Tắt | `plan_itinerary` |
| Bật | Tắt | `search_flights` -> `plan_itinerary` |
| Tắt | Bật | `search_hotels` -> `plan_itinerary` |
| Bật | Bật | `search_flights` -> `search_hotels` -> `plan_itinerary` |

## Luồng dữ liệu

```text
TravelPreferences
    -> research_results
    -> fetched_pages
    -> flight_results (optional)
    -> hotel_results (optional)
    -> planner prompt
    -> Itinerary
```

Các node tìm kiếm không bắt buộc khi người dùng tắt tùy chọn tương ứng. Vì vậy itinerary vẫn có thể được tạo chỉ với nghiên cứu điểm đến và nội dung web.

## Xuất lịch

Sau khi nhận `Itinerary`:

- `calendar_service.py` tạo một `VEVENT` cho mỗi hoạt động có giờ.
- Thời gian kết thúc lấy theo hoạt động kế tiếp; hoạt động cuối mặc định dài một giờ.
- Ngày không có hoạt động theo giờ được xuất thành event cả ngày.
- `google_calendar_service.py` dùng OAuth local với `credentials.json` và `token.json` để tạo calendar riêng.

Các service calendar không tự gọi LLM hoặc SerpAPI.

## Chạy và quan sát graph

Cài dependencies và cấu hình `.env` trước, sau đó chạy:

```powershell
langgraph dev
```

Graph có tên `travel_agent` theo `langgraph.json`. Trong LangGraph Studio, có thể nhập state đầu vào, tạo run và quan sát kết quả từng node.

Ví dụ state tối thiểu:

```json
{
  "destination": "Hà Nội",
  "num_days": 3,
  "start_date": "2026-09-11",
  "include_flights": false,
  "include_hotels": false,
  "adults": 2
}
```

Không đưa API key, nội dung `.env`, `credentials.json` hoặc `token.json` vào state, screenshot hay tài liệu public.

## Streamlit và LangGraph Studio

- Streamlit gọi workflow nội bộ để phục vụ người dùng cuối.
- LangGraph Studio dùng entrypoint trong `langgraph_entry.py` để debug và quan sát graph.
- Hai cách chạy dùng chung các agent và service chính, nhưng Studio nhận state dạng dictionary còn Streamlit khởi tạo state từ form.
