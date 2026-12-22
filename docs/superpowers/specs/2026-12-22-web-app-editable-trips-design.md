# Bản web mới: tự sửa lịch, chia sẻ kiểu Google Docs

Ngày 2026-12-22. Trạng thái: chờ duyệt. Chưa code.

Dấu **[đề xuất]** là phần Claude tự chọn, chưa được chốt riêng trong trao đổi.

## Vì sao làm

- Người dùng chỉ sửa được lịch qua trợ lý, hoặc thêm và bỏ điểm. Họ cần tự tay sửa, và biết thay đổi đó có hợp lý không.
- Giao diện Streamlit xấu: khung chat đẩy nội dung qua lại, nút chat và khung chat ở hai góc khác nhau, gợi ý Đà Lạt / Hội An thừa, "Tải lịch tour" không nói rõ cách dùng.

## Kết quả cần đạt

1. Kéo thả và sửa từng điểm, giờ giấc tự tính lại, có nhận xét nên hay không nên kèm lý do.
2. Chia sẻ chuyến đi như Google Docs.
3. Khách dùng thử không cần đăng nhập.
4. Đổi trang, mở chat, đổi ngày không làm trang chạy lại.

## Ngoài phạm vi đợt này

- Hiệu ứng trang chủ (bản đồ chấm, đường bay): làm trang chủ đơn giản trước, thiết kế lại sau.
- Thấy người khác đang kéo điểm nào, lịch sử phiên bản, bình luận.
- Chia tiền, đồ cần mang, xuất PDF, đặt chỗ, nhật ký, chạy offline.
- Tìm chuyến bay và khách sạn: đang là mục thử nghiệm ở bản cũ, không mang sang. **[đề xuất]**

## Các hướng đã cân nhắc

| Hướng | Được | Mất |
|---|---|---|
| Giữ Streamlit | Ít việc nhất | Mỗi thao tác dễ chạy lại trang, sửa chung chỉ cập nhật sau vài giây |
| **Next.js + Python cùng trên Vercel (đã chọn)** | Mượt, một nơi deploy, giữ phần lên lịch Python | Viết lại giao diện, mỗi lượt chạy tối đa 300 giây |
| Next.js trên Vercel, Python ở máy chủ khác | Không giới hạn 300 giây | Thêm một nơi phải quản lý, gói miễn phí thường ngủ khi vắng khách |

Nếu đo thấy việc tạo lịch có thể vượt 300 giây thì tách thành nhiều bước, chưa cần đổi sang hướng ba.

Số đã đo: thư viện Python khi bỏ Streamlit khoảng 96 MB, mức Vercel cho phép là 500 MB. Ngoài thư mục `ui/` chỉ có `config/settings.py` dùng Streamlit.

## Các trang

- **Trang chủ:** ô điểm đến, số ngày, ngày đi, nhịp đi, phương tiện, nút "Lập lịch"; nút "Dùng thử"; mục "Đã có lịch từ công ty tour?". Không có gợi ý Đà Lạt / Hội An.
- **Chuyến của tôi:** chuyến mình tạo và chuyến được mời. Cần đăng nhập.
- **Lịch trình:** danh sách ngày bên trái, bản đồ bên phải. Giữ các phần đang có: chuyển ngày kiểu GTA, chi tiết xổ xuống, tìm địa điểm, tải file .ics.

**Mục lịch tour:** ô thả ảnh và ô dán chữ ngay trên trang. Lời giải thích: "Đã có lịch từ công ty tour? Gửi ảnh (png, jpg, webp, tối đa 4 MB) hoặc dán chữ, app sẽ dựng thành lịch có bản đồ để bạn sửa." Bản cũ cho 5 MB, giảm còn 4 MB vì Vercel nhận mỗi lần tối đa 4,5 MB.

**Chat:** hộp thoại nổi kiểu Facebook, nút và khung cùng ở góc phải dưới, đè lên trang và không đẩy nội dung. Có nút thu nhỏ. Trên điện thoại mở gần kín màn hình. Chỉ có ở trang Lịch trình **[đề xuất]**, vì tạo chuyến đã có form.

## Tự sửa lịch

**Trên mỗi điểm:** kéo thả trong ngày và sang ngày khác, giờ bắt đầu, thời gian ở lại, ghi chú, giá, đổi địa điểm, khóa giờ, bỏ. Thêm được điểm tự nhập, không có trên Google; muốn hiện trên bản đồ thì chấm vị trí. Trên điện thoại có thêm "Chuyển sang ngày…". Kéo thả phải làm được bằng bàn phím.

**Tính lại giờ:** thay đổi ít nhất có thể, giống cách app đang đẩy giờ.
- Điểm vừa thả bắt đầu khi điểm trước kết thúc cộng thời gian di chuyển.
- Các điểm sau chỉ bị đẩy trễ hơn khi bị chồng giờ, không tự kéo sớm lên.
- Điểm khóa giờ không bao giờ đổi. Nếu không kịp tới thì cảnh báo.
- Người dùng tự đổi giờ một điểm thì giờ đó được giữ, các điểm sau tính lại.

**Nhận xét sau khi sửa:** áp dụng ngay, rồi hiện thẻ có kết luận, lý do bằng số, nút "Hoàn tác" và "Hỏi trợ lý".
- Lý do lấy từ: phút di chuyển trước và sau, giờ mở cửa, bữa ăn lệch khung giờ, không kịp điểm khóa giờ, ngày kết thúc quá muộn.
- **Nên:** giảm từ 5 phút di chuyển, không phát sinh vấn đề. **[đề xuất]**
- **Không nên:** phát sinh vấn đề, hoặc thêm từ 15 phút di chuyển. **[đề xuất]**
- **Được:** các trường hợp còn lại.
- Khi "Không nên", app thử mọi vị trí trong ngày đó và gợi ý vị trí tốt nhất kèm nút áp dụng.
- Không dùng AI cho kết luận này. Thiếu giờ mở cửa thì ghi "chưa rõ giờ mở cửa", không đoán.
- Không lấy được đường đi thì ước lượng theo khoảng cách và ghi rõ "ước lượng".

**Tự sắp xếp ngày:** hiện thứ tự mới và số phút tiết kiệm để xem trước. Điểm khóa giờ và bữa ăn giữ nguyên chỗ.

**Thời tiết:** nhiệt độ và khả năng mưa theo ngày từ Open-Meteo, không cần key. Ngày đi quá xa chưa có dự báo thì không hiện gì. Gói miễn phí chỉ cho mục đích phi thương mại và cần ghi nguồn.

## Chia sẻ kiểu Google Docs

Nút "Chia sẻ" mở hộp thoại:
- **Mời bằng email:** quyền Xem hoặc Chỉnh sửa, có hiệu lực khi người đó đăng nhập đúng email. App không gửi thư, chủ chuyến tự gửi link. **[đề xuất]**
- **Quyền chung:** Hạn chế / Ai có link đều xem / Ai có link đều chỉnh sửa. Mặc định là "Ai có link đều xem".
- Chủ chuyến đổi hoặc thu hồi quyền bất cứ lúc nào.

| Người mở | Xem | Sửa | Đổi quyền, xóa |
|---|---|---|---|
| Chủ chuyến | có | có | có |
| Người được quyền sửa, đã đăng nhập | có | có | không |
| Người được quyền xem | có | không, có nút "Tạo bản sao để sửa" | không |
| Người lạ khi "Hạn chế" | không | không | không |

- Sửa và tạo bản sao luôn cần đăng nhập Google.
- Tự lưu sau mỗi thay đổi, hiện "Đang lưu" rồi "Đã lưu".
- **Nhiều người cùng mở:** người khác lưu thì màn hình mình tự cập nhật trong vài giây, có ảnh đại diện những ai đang xem.
- **Không ghi đè nhau:** mỗi lần lưu gửi một thay đổi kèm số phiên bản. Phiên bản đã cũ thì máy chủ áp dụng lại lên bản mới nhất; không áp dụng được (ví dụ điểm đã bị xóa) thì báo và không làm mất bản của người kia.
- **Hoàn tác:** chỉ khi chưa ai sửa tiếp sau thay đổi đó. **[đề xuất]**
- Chuyến cũ không ghi người tạo: ai có link xem được và tạo bản sao được, không ai sửa bản gốc.

## Dùng thử

- "Dùng thử" mở chuyến Vũng Tàu mẫu, không cần đăng nhập. Bản sửa lưu trong trình duyệt của từng người, có nút "Làm lại từ đầu".
- Ảnh, review, giờ mở cửa lưu sẵn trong chuyến mẫu. Ô tìm địa điểm chỉ tìm trong kho đã lưu. **Bản dùng thử không bao giờ gọi SerpAPI hay AI.**
- Tạo lịch, chat, lưu và chia sẻ thì mời đăng nhập, dùng lượt miễn phí hiện có (5 lượt một tuần).

## Kỹ thuật

- Next.js (TypeScript) cho giao diện, FastAPI bọc các service Python hiện có, cùng một dự án Vercel. Bản đồ vẫn MapLibre với OpenFreeMap.
- Supabase cho dữ liệu, đăng nhập Google (Supabase Auth) và báo thay đổi (Realtime). Realtime chỉ báo "có phiên bản mới", nội dung luôn tải qua API đã kiểm tra quyền.
- Mọi quyền kiểm tra ở máy chủ. Trình duyệt không giữ khóa quản trị Supabase.
- Dữ liệu thêm: mã cố định cho từng điểm, ghi chú, khóa giờ, số phiên bản của chuyến, quyền chung, bảng thành viên. Thời gian ở lại dùng giờ kết thúc đang có.
- Phần tính lại giờ và nhận xét là API không lưu trạng thái, để chuyến thật và bản dùng thử dùng chung.
- Lưu lại thời gian di chuyển giữa các cặp điểm, tránh gọi lại mỗi lần kéo.
- Chuyến cũ và link `?trip=` cũ vẫn mở được sau khi chuyển.

## Kiểm thử và lượt SerpAPI

SerpAPI sắp hết lượt:
- Test tự động chặn hẳn gọi mạng ra SerpAPI, chỉ dùng dữ liệu ghi sẵn.
- Thử trên trình duyệt bằng chuyến đã lưu.
- Chỉ gọi thật một lần ở cuối cho tìm địa điểm và chi tiết địa điểm, hỏi trước khi gọi.
- Yêu cầu gửi cho agy ghi rõ các điều trên.

Phải có test cho: đẩy giờ và khóa giờ, kết luận nhận xét, bảng quyền ở trên, hai người lưu cùng lúc, bản dùng thử không gọi SerpAPI.

## Thứ tự làm

1. Nền: API, đăng nhập, trang Lịch trình chỉ xem, đo thời gian tạo lịch.
2. Tự sửa lịch: kéo thả, tính lại giờ, nhận xét, hoàn tác.
3. Chia sẻ, phân quyền, cập nhật khi nhiều người cùng mở.
4. Trang chủ đơn giản, lịch tour, Chuyến của tôi, Dùng thử.
5. Chat nổi, thời tiết, tự sắp xếp ngày, key riêng của người dùng, .ics.
6. Chuyển hẳn: bản Streamlit chạy song song tới khi bước 5 xong.

Mỗi bước giao agy code, neon high review, Claude kiểm tra, rồi hỏi trước khi push.

## Việc cần chủ dự án tự làm

- Tạo dự án Vercel và nối với repo GitHub.
- Bật đăng nhập Google trong Supabase, thêm địa chỉ web mới vào Google Cloud.
- Chạy file SQL mới trong Supabase.
- Nhập các key vào phần cài đặt của Vercel.
