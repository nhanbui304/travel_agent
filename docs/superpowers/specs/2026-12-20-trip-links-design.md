# Đợt B: lưu trip + link riêng (short design)

Date: 2026-12-20 · Status: awaiting user approval

## Intent
- **Lưu tự động:** mỗi lịch trình lập xong được lưu lên Supabase và có link riêng `…/?trip=<uuid>`.
- **Mở lại không tốn LLM:** mở link (máy khác, gửi bạn bè) thấy lại đúng lịch mà không chạy LLM lại.
- **Nền cho đợt C+D:** chat và tải lịch tour lên sẽ gắn vào một trip đã lưu.
- **Không làm phình database:** user lo vượt gói Free của Supabase (khoảng 500 MB).

## Goals / non-goals
- **Goals:**
  - lập xong là tự lưu;
  - mở link thì nạp lại lịch;
  - bấm "Áp dụng" thứ tự đề xuất thì lưu lại;
  - có ô link để sao chép;
  - trip không ai mở quá 90 ngày thì tự xóa.
- **Non-goals:**
  - danh sách "trip của tôi";
  - chia quyền xem/sửa;
  - UI chat (đợt C+D). Ở đợt này `trip_messages` chỉ tạo bảng.
- **Anti-goals:**
  - lưu thất bại làm hỏng lượt lập lịch;
  - mở link mà tốn lượt dùng thử hoặc gọi LLM;
  - một trip lớn hơn khoảng 20 KB.

## Approaches
- **A. Bảng `trips` trên Supabase (chọn).** Có truy vấn, có dọn dẹp, dùng lại kiểu gọi PostgREST qua httpx như kho địa điểm.
- **B. Nén cả lịch vào URL.** Không cần database, nhưng link dài vài KB, khó gửi, và không gắn được chat về sau.
- **C. File JSON trên Supabase Storage.** Không truy vấn hay dọn dẹp theo ngày được, và chat vẫn cần bảng.

## Design
- **SQL** (`docs/supabase_trips.sql`, chạy 1 lần, idempotent, bật RLS, grant cho service_role):
  - `trips`: `id uuid pk default gen_random_uuid()`, `created_at`, `updated_at`, `last_opened_at`, `source` (`generated` | `uploaded`), `owner_email` (null khi open access), `request jsonb` (form người dùng), `itinerary jsonb`.
  - `trip_messages`: `id`, `trip_id → trips on delete cascade`, `role` (`user` | `assistant`), `content`, `created_at`.
  - Hàm `purge_stale_trips(p_days int)` xóa trip có `last_opened_at` cũ hơn `p_days` ngày.
- **Lưu gọn:**
  - Lịch lưu dạng JSON: ngày giờ ở dạng ISO, bỏ các trường rỗng hoặc mặc định.
  - Ma trận thời gian/quãng đường vẫn được lưu, để "Áp dụng" chạy được sau khi mở lại mà không gọi ORS. Phút làm tròn thành số nguyên, km lấy 1 chữ số thập phân. Mỗi ngày tối đa khoảng 8 điểm nên khoảng 1–2 KB một ngày. Một trip 3 ngày khoảng 5–10 KB.
  - Không lưu ảnh.
  - `notices` của lịch được lưu luôn.
- **`services/trip_store.py`:**
  - `TripStore` gồm `create(request, itinerary, source, owner_email) -> id`, `get(id) -> (request, itinerary) | None` (đồng thời cập nhật `last_opened_at`), `update_itinerary(id, itinerary)`, `purge_stale(days)`.
  - Có hai bản: `InMemoryTripStore` cho test và `SupabaseTripStore`.
  - Có hàm chuyển `Itinerary` / `TripRequest` sang dict và ngược lại, đi được trọn vòng.
- **UI:**
  - **Lập xong:** gọi `create`, rồi đặt `st.query_params["trip"] = id`. Nếu lưu lỗi thì vẫn hiện lịch, kèm cảnh báo nhỏ "Chưa lưu được trip, link chưa sẵn sàng".
  - **Mở trang có `?trip=`** mà trip đó chưa có trong phiên: gọi `get`, nạp request và lịch vào phiên rồi hiển thị. Không trừ quota, không gọi LLM. Không tìm thấy thì báo "Không tìm thấy trip (có thể đã quá 90 ngày không ai mở)".
  - **Ô link:** dưới tiêu đề lịch có "🔗 Link trip" dạng `st.code(url)`; ô này có sẵn nút copy. `url` = `st.context.url` + `?trip=<id>`.
  - **"Áp dụng":** gọi `update_itinerary` sau khi đổi thứ tự.
  - **Lập trip mới** thì thay `?trip=` bằng mã trip mới.
- **Dọn dẹp:** `purge_stale_trips(90)` chạy khi lưu trip, tối đa 1 lần mỗi ngày cho mỗi tiến trình app. Số ngày cấu hình bằng `TRIP_RETENTION_DAYS`, mặc định 90.
- **Quyền:** ai có link thì xem được và bấm "Áp dụng" được. Chấp nhận ở giai đoạn dev; mã là UUID nên khó đoán.

## Ước lượng dung lượng (gói Free khoảng 500 MB)
- **Trip:** 5–10 KB mỗi trip, tức khoảng 50.000 trip.
- **Places:** khoảng 1 KB mỗi địa điểm.
- **Chat:** khoảng 0,5 KB mỗi tin nhắn.
- **Kết luận:** dọn 90 ngày giữ cho tổng dung lượng ổn định.

## Left to the builder
Tên hàm phụ, định dạng JSON chi tiết, và cách kiểm tra "1 lần mỗi ngày".
