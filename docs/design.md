# Các quyết định thiết kế

Tài liệu này ghi lý do đằng sau các lựa chọn chính. Cách từng bước chạy nằm ở [workflow.md](workflow.md), phần giao diện nằm ở [web/DESIGN.md](../web/DESIGN.md).

## Next.js và FastAPI, chung một tên miền

App ban đầu viết bằng Streamlit. Kéo thả, bản đồ và nhiều người cùng sửa đều vướng, vì Streamlit chạy lại cả trang sau mỗi thao tác. Bản hiện tại tách giao diện sang Next.js và giữ phần lập lịch bằng Python sau FastAPI.

Vercel chạy cả hai từ một repo ([vercel.json](../vercel.json)). Web gọi `/api/...` trên cùng tên miền, nên không cần cấu hình CORS.

## Trình duyệt không đụng thẳng vào database

Các bảng của Supabase bật row level security và chỉ máy chủ có quyền đọc, ghi bằng `SUPABASE_SERVICE_KEY`. Trình duyệt chỉ dùng Supabase để đăng nhập và nghe tin báo chuyến vừa thay đổi; nội dung chuyến luôn đi qua API, nơi kiểm tra quyền xem và quyền sửa.

## Lập lịch thành nhiều lần gọi ngắn

Một lần lập lịch có thể lâu hơn giới hạn 300 giây của Vercel. Thay vì thêm một hàng đợi riêng, trình duyệt gọi từng bước và Supabase giữ tiến độ. Đổi lại, lịch chỉ chạy tiếp khi có trang đang mở.

## Số phiên bản thay cho khóa

Mỗi chuyến có một số phiên bản. Trang chỉ gửi thao tác, API áp thao tác đó lên bản mới nhất rồi lưu nếu số phiên bản chưa đổi; nếu vừa đổi thì làm lại. Cách này đơn giản hơn sửa đồng thời kiểu Google Docs, và đủ dùng cho một nhóm bạn cùng sửa lịch.

## AI trả về dữ liệu có khuôn, code kiểm tra lại

AI trả JSON theo model Pydantic. Tọa độ, đánh giá và giờ mở cửa lấy từ danh mục địa điểm, không để AI tự viết. Giờ giấc và quãng đường do code tính, nên sửa tay và sửa qua trợ lý cho kết quả như nhau.

Trợ lý chỉ đề xuất thay đổi. Lịch chỉ đổi khi người dùng đồng ý.

## Danh mục địa điểm dùng chung

SerpAPI giới hạn số lượt mỗi tháng, nên địa điểm tìm được đều lưu vào Supabase và dùng lại cho mọi người. Ảnh và đánh giá cũng chỉ tải một lần cho mỗi địa điểm. Việc tải mới mặc định tắt (`LIVE_PLACE_DETAILS`), nên nhiều địa điểm chỉ có số sao mà chưa có bài đánh giá; app nói rõ điều đó và dẫn sang Google Maps.

## Key riêng không lưu ở máy chủ

Key người dùng nhập nằm trong trình duyệt và được gửi kèm từng lần gọi. Địa chỉ của nhà cung cấp AI được cố định, để không ai khiến máy chủ gửi yêu cầu tới nơi khác.

## Chuyến mẫu không cần tài khoản

`/demo` dùng dữ liệu đóng gói sẵn, không gọi AI hay SerpAPI. Bản sửa chỉ nằm trên trình duyệt.

## Các phần trong code

- `web/app`, `web/components`, `web/lib`: trang, thành phần giao diện, và phần tính toán không dính giao diện.
- `api/`: nhận yêu cầu, kiểm tra đăng nhập và quyền.
- `workflows/`: các bước lập lịch.
- `services/`: tìm kiếm, địa điểm, đường đi, sửa lịch, lưu trữ.
- `models/`, `prompts/`: kiểu dữ liệu và câu lệnh cho AI.

## Giới hạn hiện tại

- Chỉ lập lịch trong Việt Nam, mỗi chuyến một thành phố.
- Chưa tìm chuyến bay và khách sạn trên web.
- Chuyến cũ không tự xóa.
- Dự báo thời tiết dùng gói miễn phí của Open-Meteo, chỉ dành cho mục đích phi thương mại.
