# Luồng lập lịch

Tài liệu này mô tả cách app biến một yêu cầu, hoặc ảnh lịch tour, thành chuyến đi trên [didaydido.vercel.app](https://didaydido.vercel.app).

## Mỗi lần gọi làm một bước

Vercel cho mỗi lần gọi API chạy tối đa 300 giây, nên việc lập lịch được chia thành từng bước. Tiến độ nằm trong bảng `trip_jobs` của Supabase.

```mermaid
sequenceDiagram
    participant W as Trình duyệt
    participant A as API
    participant D as Supabase
    W->>A: POST /api/jobs hoặc /api/jobs/tour
    A->>D: tạo job
    A-->>W: id của job
    loop tới khi xong hoặc lỗi
        W->>A: POST /api/jobs/{id}/run
        A->>D: nhận bước tiếp theo
        A->>D: lưu kết quả của bước
        A-->>W: bước hiện tại
    end
    A->>D: lưu chuyến đi
    W->>W: mở /trip/{id}
```

- Đóng trang giữa chừng thì mở lại `/new/<id>` là làm tiếp.
- Mỗi bước được giữ 320 giây, để hai tab không cùng làm một bước.
- Bước lỗi được thử lại vài lần. Nếu vẫn lỗi thì job dừng và lượt miễn phí được trả lại.

Code: `api/jobs.py`, `services/trip_jobs.py`, `workflows/trip_steps.py`.

## Lập từ điểm đến

```mermaid
flowchart LR
    research --> collect_places --> plan_itinerary --> optimize_routes --> trip[Lưu chuyến đi]
```

| Bước | Việc làm |
|---|---|
| `research` | Tìm bài viết du lịch bằng Tavily, AI rút ra địa điểm và lưu ý. Nếu AI lỗi ở đây thì vẫn lập tiếp từ danh sách địa điểm |
| `collect_places` | Lấy điểm tham quan, quán ăn, quán cà phê từ danh mục trong Supabase. Loại nào còn ít địa điểm mới thì gọi SerpAPI, rồi lưu vào danh mục để lần sau khỏi gọi lại |
| `plan_itinerary` | AI chọn và xếp địa điểm theo ngày, trả về JSON theo khuôn cố định. App kiểm tra và sửa bản nháp trước khi dùng |
| `optimize_routes` | Tính quãng đường và thời gian bằng OpenRouteService. Không có thì ước lượng theo khoảng cách |

## Lập từ lịch tour

`POST /api/jobs/tour` đọc ảnh hoặc chữ ngay trong lần gọi đầu, nên ảnh không bao giờ được lưu. Sau đó chỉ có một bước, `stops`:

1. Tìm từng điểm dừng trong danh mục, chưa có thì hỏi Google Maps qua SerpAPI.
2. Đổi sang tên thật của địa điểm và tính đường đi.
3. Báo chỗ đóng cửa và ngày kết thúc quá muộn. Giờ của tour được giữ.
4. Thêm các địa điểm khác trong thành phố để gợi ý.

Mỗi điểm chưa có trong danh mục tốn một lượt SerpAPI.

## Sửa chuyến

Trang lịch gửi từng thao tác tới `POST /api/trips/{id}/edit` kèm số phiên bản đang xem. API luôn áp thao tác lên bản mới nhất, nên không ai ghi đè lên người khác. Nếu điểm cần sửa vừa bị người khác đổi mất thì API báo để người dùng xem lại. `services/plan_edit.py` tính lại giờ và đường đi của ngày bị đổi.

Khi thêm địa điểm mà không chỉ rõ vị trí, app thử từng chỗ trong ngày rồi chọn chỗ ít tốn đường và hợp giờ mở cửa nhất.

Chuyến mẫu `/demo` dùng `POST /api/plan/edit`: cùng cách tính, nhưng không lưu gì trên máy chủ.

## Chạy cả luồng trong LangGraph Studio

`workflows/travel_graph.py` nối các bước trên thành một graph LangGraph, tiện để xem kết quả từng bước:

```powershell
langgraph dev
```

```json
{
  "destination": "Hà Nội",
  "num_days": 3,
  "start_date": "2027-01-15"
}
```

Graph này còn hai nhánh tìm chuyến bay và khách sạn (`include_flights`, `include_hotels`). Bản web chưa dùng hai nhánh đó.

`scripts/measure_plan.py` đo thời gian từng bước mà không tốn lượt SerpAPI.
