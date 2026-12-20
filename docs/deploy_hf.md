# Deploy lên Hugging Face Spaces (Docker)

1. Vào [huggingface.co/new-space](https://huggingface.co/new-space), tạo Space mới:
   - **Space SDK**: chọn **Docker**
   - **Template**: chọn **Blank**
   - **Visibility**: chọn **Public**
2. Vào **Settings → Variables and secrets → New secret**, tạo secret tên `STREAMLIT_SECRETS_TOML`. Dán toàn bộ nội dung TOML giống file `.streamlit/secrets.toml` đang dùng trên Streamlit Cloud. Các key cần có (không điền giá trị vào tài liệu/repo):
   - `TRIAL_LLM_API_KEY`
   - `TRIAL_TAVILY_API_KEY` (hoặc `TAVILY_API_KEY` dự phòng)
   - `TRIAL_SERPAPI_API_KEY` (tuỳ chọn, chỉ cần khi bật tìm chuyến bay/khách sạn thử nghiệm hoặc tra Google Maps)
   - `ORS_API_KEY` (tuỳ chọn, tính chặng di chuyển và kiểm tra giờ)
   - `OPEN_ACCESS`
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_KEY`
   - `[auth]`: `redirect_uri`, `cookie_secret`
   - `[auth.google]`: `client_id`, `client_secret`, `server_metadata_url`
3. Trong `[auth]` của `STREAMLIT_SECRETS_TOML`, đặt:
   - `redirect_uri = "https://<space-subdomain>.hf.space/oauth2callback"`
   Sau đó mở **Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client ID → Authorized redirect URIs** và thêm đúng URL `https://<space-subdomain>.hf.space/oauth2callback`.
4. Lưu ý về cờ proxy trong `scripts/hf_entrypoint.py`: vì Hugging Face nhúng Space qua iframe khác domain (`huggingface.co` bọc `*.hf.space`), entrypoint chạy kèm `--server.enableCORS false` và `--server.enableXsrfProtection false` để upload ảnh lịch tour và WebSocket hoạt động ổn định sau proxy.
5. Tạo token trên Hugging Face (**Settings → Access Tokens**) với quyền **Write**.
6. Trong GitHub repo, vào **Settings → Secrets and variables → Actions**:
   - Tab **Secrets**: thêm `HF_TOKEN` (dán HF write token).
   - Tab **Variables**: thêm `HF_SPACE` với giá trị `user/space-name` (ví dụ `nhanbui/di-day-di-do`).
7. Push lên nhánh `main` (hoặc chạy thủ công workflow **Deploy to Hugging Face Spaces** trong tab **Actions**). Nếu thiếu `HF_TOKEN` hoặc `HF_SPACE`, workflow sẽ tự bỏ qua kèm notice mà không báo lỗi. Lưu ý: workflow dùng `git push --force`, nên Space trên Hugging Face là **bản mirror của nhánh `main` trên GitHub** — không chỉnh sửa file trực tiếp trên Hugging Face vì lần push sau sẽ ghi đè.
8. **URL nên chia sẻ**: dùng link trực tiếp `https://<space-subdomain>.hf.space` (không dùng link bọc `huggingface.co/spaces/...`) để giao diện gọn, không dính thanh ngoài của HF và giữ đúng `?trip=` / OAuth redirect.
