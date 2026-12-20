# Đợt C+D: giao diện Lịch + Bản đồ, chat tư vấn và tải lịch tour lên

Date: 2026-12-20 · Status: awaiting user approval

## Intent
- **Sửa lịch bằng cách nói chuyện:** lịch đã có thì sửa qua chat, không phải lập lại từ đầu. Ví dụ hỏi về một quán thấy trên mạng: AI tra Google Maps, đánh giá quán có hợp với lịch không, đề xuất một chỗ cụ thể. Bạn bấm một nút là thêm vào.
- **Tải lịch có sẵn lên:** gửi lịch tour (ảnh hoặc chữ) thì thành một trip có bản đồ và chặng đi. Gửi danh sách quán thì lưu vào kho.
- **Nhập dữ liệu ngay trong chat:** bạn muốn tự bổ sung quán ăn, địa điểm cho các tỉnh. Kho tốt hơn thì lịch tốt hơn, ví dụ bữa sáng đúng là món sáng.
- **Giao diện riêng:** user muốn "giống tripadvisor cũng được… chỉnh UI cho khác đi". Đã chọn bố cục **B. Lịch + bản đồ** trên bản phác.

## Goals
1. **Bố cục 3 vùng:** chat bên trái, lịch ở giữa, bản đồ bên phải. Trên màn hình hẹp, Streamlit tự xếp chồng các cột.
2. **Màn hình đầu** gộp form và chat (user: "kết hợp cả 2"):
   - một ô gõ chung có đính kèm ảnh, kèm các gợi ý bấm nhanh;
   - form "Tùy chỉnh" giữ nguyên như hiện tại;
   - gõ câu tự nhiên thì AI điền sẵn form, user kiểm tra rồi tự bấm "Lập kế hoạch".
3. **Chat hiểu 5 loại tin nhắn:**
   - yêu cầu lập lịch;
   - hỏi về một quán hoặc địa điểm;
   - lịch tour (ảnh hoặc chữ);
   - danh sách quán hoặc địa điểm;
   - câu hỏi hoặc yêu cầu sửa khác (trả lời bằng chữ).
4. **Nút "＋ Thêm vào ngày X, HH:MM"** theo đề xuất của AI. Bấm thì chèn hoặc thay đúng chỗ, tính lại chặng, cập nhật bản đồ và lưu vào trip.
5. **Lưu chat theo trip:** mở link `?trip=` thì thấy lại cả lịch lẫn cuộc chat.
6. **Kho địa điểm có nhãn bữa ăn** (`meals`), và lúc lập lịch thì dùng các nhãn này.

## Non-goals (đợt này)
- AI tự lập lại cả một ngày hay cả chuyến theo yêu cầu sửa lớn. Đợt này chỉ trả lời bằng chữ.
- Kéo thả để sắp xếp, nút xóa từng hoạt động, nhiều ảnh trong một tin nhắn, PDF, giọng nói.
- Tài khoản người dùng, danh sách "trip của tôi", chia quyền.
- Giới hạn số tin nhắn chat. Theo quy tắc của user: đang dev thì không tối ưu quota.

## Anti-goals (làm được mà vẫn coi là hỏng)
- Kho bị rác: chỉ lưu những địa điểm tra được trên Google Maps.
- Chat tự sửa lịch khi user chưa bấm nút.
- Luồng lập lịch bằng form bị chậm đi hoặc hỏng.
- Lỗi chat, đọc ảnh hay Maps làm sập trang. Chỉ báo bằng một tin nhắn lỗi thân thiện (`friendly_llm_error`).

## Constraints
- **Ngôn ngữ và công nghệ:** tiếng Việt; Streamlit 1.68, có `st.chat_input(accept_file=True, file_type=[...])`.
- **LLM:** dùng `StructuredLLM` (lite trước, Gemma dự phòng), structured output, không cho LLM tự gọi công cụ. Lý do: lite gặp lỗi 400 `thought_signature` khi dùng công cụ.
- **Đọc ảnh đã kiểm tra thật:**
  - lite đọc ảnh lịch tour qua agno `images=[Image(content=..., format=...)]`: 1,6 giây, đúng loại và đủ 6 điểm dừng;
  - Gemma quá 60 giây vẫn chưa xong, nên khi dự phòng bằng Gemma thì deadline đọc ảnh dùng `llm_fallback_timeout` (180 giây).
- **Bản đồ:** pydeck có sẵn trong Streamlit, không cần key, nền bản đồ mặc định là Carto. Không thêm thư viện mới.
- **Ảnh:** chỉ nhận png, jpg, jpeg, webp, tối đa 5 MB; ảnh không lưu. Tin nhắn chữ tối đa 2.000 ký tự.
- **Lượt dùng thử:** chỉ việc lập lịch mới bị trừ lượt; tin nhắn chat thì không. Tạo trip từ lịch tour cũng không trừ lượt, vì đây là đọc lịch có sẵn chứ không phải lập lịch.

## Approaches (user đã chọn)
- **Bản đồ:**
  - **pydeck (chọn):** miễn phí, có ghim đánh số và đường nối các điểm.
  - Folium: phải thêm thư viện, tải lại chậm hơn.
  - Google Maps nhúng: cần bật thanh toán.
- **Cách chat hiểu ý:**
  - **Code điều phối + structured output (chọn):** mỗi tin nhắn tốn 1–2 lượt gọi, ổn định, Gemma dự phòng vẫn dùng được.
  - Để LLM tự gọi công cụ (agent): lite lỗi khi dùng công cụ, số lượt gọi khó đoán, Gemma rất chậm.
- **Thêm vào lịch:** AI đề xuất ngày và khung giờ, code chèn hoặc thay đúng chỗ, không gọi LLM lập lại cả lịch.

## Design

### Bố cục
- **Khung trang:** `layout="wide"`, dùng `st.columns([3, 4, 4])` chia thành chat, lịch và bản đồ. Phần đầu trang gọn: logo, tên trip và ô link trip của đợt B.
- **Chọn ngày:** dùng `st.segmented_control`, không dùng tab, vì cần biết ngày đang chọn để vẽ bản đồ. Lịch và bản đồ cùng đổi theo ngày được chọn.
- **Cột lịch:** giữ cách hiển thị hiện tại, gồm thẻ hoạt động, chặng đi, gợi ý "Áp dụng" và nút Google Maps. Mỗi hoạt động có số thứ tự trùng với số trên ghim bản đồ.
- **Cột bản đồ** dùng pydeck:
  - `ScatterplotLayer` cho các ghim, `TextLayer` cho số thứ tự, `PathLayer` cho đường nối theo thứ tự trong ngày;
  - tự căn giữa theo các điểm của ngày;
  - hoạt động không có tọa độ thì không vẽ, và ghi chú dưới bản đồ: "N điểm chưa có tọa độ".
- **Màu:** xanh rêu `#1f6f5c`, cam đất `#f4a83a`, nền kem `#f7f5ef`, như bản phác.
- **Khi chưa có lịch:**
  - chat chiếm cột trái;
  - cột phải (gộp cột 2 và 3) là màn hình đầu: tiêu đề "Bạn muốn đi đâu?", các gợi ý "Đà Lạt 3 ngày", "Hội An 2 ngày", "📷 Tải lịch tour", và form "Tùy chỉnh";
  - ô chat dùng chung là `st.chat_input` ở cuối trang.

### Luồng xử lý một tin nhắn
1. **Phân loại:** chữ (và ảnh nếu có) được gửi vào một lượt gọi structured với schema `ChatIntent`.
   - Các trường: `kind` (`plan_request` | `place_question` | `tour_schedule` | `place_list` | `other`), `reply` (câu trả lời ngắn cho loại `other`), `plan` (destination, num_days, start_date, pace, transport), `place` (name, city), `stops[]` (day, time, name), `places[]` (name, category, meals[], dish).
   - Prompt kèm tóm tắt trip hiện tại nếu có: thành phố, số ngày, các hoạt động gọn. Lịch sử chat chỉ gửi 6 tin gần nhất.
2. **Code xử lý theo `kind`:**
   - **`plan_request`:** điền vào form (cập nhật các giá trị trong `st.session_state`) rồi trả lời "Mình đã điền sẵn form, bạn kiểm tra rồi bấm Lập kế hoạch nhé". Không tự lập lịch.
   - **`place_question`:**
     - Tra quán bằng `MapsSearchService.lookup_place(name, city, category, near=tâm của trip)`.
     - Không tìm thấy: trả lời "Không tìm thấy trên Google Maps", không lưu gì.
     - Tìm thấy: lưu vào kho với nguồn `chat`. Nếu đang có trip thì gọi thêm lượt 2 `PlaceAdvice` (`fit`: tốt / tạm / không hợp, `reason`, `day`, `action`: insert / replace, `time`, `replace_index`). Lượt này đưa vào khoảng cách từ quán tới từng hoạt động (code tính bằng haversine) để AI chọn chỗ gần.
     - Câu trả lời gồm rating, số đánh giá, khoảng cách, lý do, và nút "＋ Thêm vào ngày X, HH:MM". Chưa có trip thì chỉ báo thông tin quán, không có nút.
   - **`tour_schedule`:**
     - Tra từng điểm dừng trên Maps, chạy song song tối đa 5 luồng, nối vào trip theo đúng ngày giờ đã cho.
     - Điểm không tra được vẫn giữ trong lịch nhưng không có tọa độ.
     - Tính chặng bằng ORS, dùng lại logic hiện có của `_optimize_day`, tách ra thành hàm service để dùng chung.
     - Tạo trip với `source="uploaded"`, đặt làm trip hiện tại và đổi `?trip=`. Các điểm tra được lưu vào kho với nguồn `tour_upload`.
     - Trả lời: "Đã tạo trip từ lịch tour: N ngày, M điểm (K điểm chưa tìm thấy trên Google Maps)."
   - **`place_list`:** tra từng địa điểm, lưu vào kho kèm `meals` và `category`, rồi trả lời "Đã lưu X/Y địa điểm vào kho cho {thành phố}". Chỉ lưu những gì tra được.
   - **`other`:** trả lời bằng `reply`.
3. **Bấm nút "Thêm vào lịch":** một hàm thuần `add_place_to_day(day, place, action, time, replace_index)`:
   - tạo `ItineraryActivity` có tọa độ, rating, số đánh giá, `is_meal` khi là quán ăn;
   - chèn theo giờ, hoặc thay hoạt động ở `replace_index`;
   - gọi lại ORS cho ngày đó để có ma trận và chặng mới, xóa gợi ý đổi thứ tự cũ, rồi `update_itinerary`;
   - lỗi ORS thì vẫn thêm nhưng không có chặng;
   - nút dùng một lần: bấm rồi thì đổi thành "✓ Đã thêm".

### Lưu dữ liệu
- **Chạy 1 lần `docs/supabase_chat.sql`** (idempotent):
  - `alter table places add column if not exists meals text[] not null default '{}'`, và hàm `upsert_places` cũng ghi `meals`: hợp nhất với nhãn cũ, không ghi đè thành rỗng;
  - `alter table trip_messages add column if not exists payload jsonb`, dùng cho dữ liệu nút như place, day, action, time, đã bấm hay chưa.
- **`Place.meals: list[str] = []`** đọc và ghi qua store. Khi `build_candidates` tạo danh sách ứng viên thì hợp nhất `meals` từ kho với nhãn từ bài nghiên cứu, nhờ đó quy tắc bữa sáng dùng được dữ liệu user tự nhập.
- **`TripStore` thêm** `add_message(trip_id, role, content, payload=None)`, `list_messages(trip_id, limit=50)` và `update_message_payload(id, payload)` cho trạng thái "Đã thêm".
- **Tin nhắn trước khi có trip** chỉ nằm trong phiên. Khi trip được tạo, từ form hay từ lịch tour, các tin nhắn đó được ghi vào trip. Mở `?trip=` thì nạp cả tin nhắn.

### Lỗi và giới hạn
- **LLM lỗi:** hiện một tin nhắn với `friendly_llm_error`, tin nhắn của user vẫn được giữ.
- **Maps lỗi hoặc không có SerpAPI key:** báo "Chưa tra được Google Maps lúc này".
- **Ảnh không hợp lệ** (sai định dạng hoặc quá 5 MB): báo ngay, không gọi LLM.
- **Gemma dự phòng:** đọc ảnh với deadline 180 giây, và hiện cảnh báo dự phòng như ở phần lập lịch.

## Left to the builder
- Tên các module mới. Gợi ý: `services/chat_service.py` (điều phối), `services/trip_editor.py` (thêm vào lịch, tính lại ngày), `ui/map_view.py`, `ui/chat_panel.py`, `prompts/chat_prompts.py`, `models/chat_schemas.py`.
- Nội dung prompt chi tiết, CSS cụ thể, cách xử lý mỗi lần Streamlit chạy lại để nút chỉ có tác dụng một lần.
- Cách chia các task trong kế hoạch.
