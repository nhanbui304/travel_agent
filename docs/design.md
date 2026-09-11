# Design decisions

Tài liệu này giải thích các lựa chọn thiết kế chính của AI Travel Planner và phạm vi hiện tại của project.

## Mục tiêu thiết kế

Project hướng tới một trợ lý lập kế hoạch du lịch có thể chạy local dễ dàng, tạo itinerary thực dụng bằng tiếng Việt và cung cấp đầu ra có thể dùng ngay trong ứng dụng calendar. Kiến trúc ưu tiên các module nhỏ, có thể kiểm thử độc lập và thay thế provider khi cần.

## Vì sao dùng LangGraph

Workflow có nhiều bước phụ thuộc tuần tự và có hai nhánh tùy chọn là flight và hotel. LangGraph phù hợp vì biểu diễn được:

- thứ tự `research -> fetch_sources -> plan_itinerary`;
- nhánh điều kiện theo lựa chọn của người dùng;
- state chung giữa các node;
- khả năng quan sát từng node khi chạy LangGraph local;
- khả năng mở rộng thêm retry, checkpoint hoặc human-in-the-loop sau này.

Streamlit vẫn là UI chính vì phù hợp với một ứng dụng Python nhỏ và cho phép lặp nhanh trên form, session state và file download. LangGraph không thay thế UI; nó giữ trách nhiệm điều phối workflow.

## Vì sao tách Researcher và Planner

Researcher và Planner có hai trách nhiệm khác nhau:

- **Researcher** tìm dữ liệu, nguồn tham khảo và thông tin có thể kiểm chứng.
- **Planner** biến dữ liệu đó thành lịch trình theo số ngày, giờ và sở thích người dùng.

Tách hai agent giúp prompt ngắn gọn hơn, dễ debug hơn và cho phép thay đổi cách nghiên cứu mà không làm thay đổi quy tắc tạo itinerary.

## Vì sao dùng SerpAPI

SerpAPI cung cấp một lớp truy cập thống nhất cho tìm kiếm web, chuyến bay và khách sạn. Project dùng nó cho dữ liệu bên ngoài thay vì để LLM tự suy đoán thông tin hiện tại. Kết quả vẫn được xem là dữ liệu tham khảo; Planner được yêu cầu giữ URL nguồn và không bịa thông tin availability.

Flight và hotel là optional để đường chạy cơ bản chỉ cần nghiên cứu điểm đến. Điều này giảm chi phí, thời gian chờ và số API call khi người dùng chỉ muốn itinerary.

## Vì sao fetch thêm nội dung web

Snippet từ công cụ tìm kiếm thường ngắn. Bước `fetch_sources` lấy nội dung chính từ một số URL công khai bằng `trafilatura` để Planner có thêm ngữ cảnh cụ thể.

Bước này có giới hạn có chủ ý:

- tối đa 5 URL;
- timeout 10 giây mỗi URL;
- chỉ HTTP/HTTPS;
- bỏ qua localhost và IP private;
- lỗi từng trang không làm mất toàn bộ kết quả nghiên cứu.

Các giới hạn này giữ context và thời gian chạy trong mức kiểm soát. Nếu deploy public, cần bổ sung SSRF protection, domain allowlist, cache và giới hạn request theo user.

## Vì sao output hiện tại là Markdown-like text

Planner hiện được hướng dẫn trả về heading ngày và dòng hoạt động có giờ, sau đó `itinerary_service.py` parse thành model `Itinerary`. Cách này dễ đọc khi debug và tương thích với output của nhiều LLM.

Đây là lựa chọn thực dụng cho phiên bản hiện tại, nhưng có giới hạn: text parser khó bảo đảm tuyệt đối schema, không trùng địa điểm và không chồng thời gian. Hướng nâng cấp phù hợp là yêu cầu structured output bằng JSON/Pydantic rồi validate trước khi xuất calendar.

## Vì sao ICS dùng mỗi hoạt động một event

Một event cho từng hoạt động giúp người dùng:

- xem lịch theo timeline;
- chỉnh sửa hoặc xóa từng hoạt động;
- đồng bộ tốt hơn với Google Calendar, Apple Calendar và Outlook.

Nếu hoạt động có giờ, thời gian kết thúc lấy theo hoạt động kế tiếp; hoạt động cuối mặc định dài một giờ. Ngày không có giờ được dùng một event cả ngày để không làm mất thông tin itinerary.

## Google Calendar chỉ dành cho local

OAuth hiện tại dùng `InstalledAppFlow` và lưu `token.json`, phù hợp với một user chạy local. Cách này không phù hợp khi public vì token không được tách theo user và redirect dùng local server.

Khi cần deploy public, thiết kế nên chuyển sang OAuth Web Application với redirect URI public, token storage riêng cho từng user, refresh token an toàn và cơ chế xóa/revoke quyền. Trong lúc đó, file `.ics` là phương án export an toàn và đơn giản hơn.

## Cấu hình LLM

Agent dùng `OpenAIChat` với `LLM_BASE_URL`, nên không khóa cứng vào một nhà cung cấp. OpenRouter là cấu hình mặc định; Ollama được giữ như lựa chọn local.

Provider abstraction, retry/fallback model và structured output chưa được tách thành module riêng trong phiên bản hiện tại. Đây là các bước tiếp theo khi cần tăng độ ổn định trong môi trường public.

## Ranh giới module

- `agents/`: khai báo agent và model.
- `workflows/`: graph và điều phối state.
- `services/`: tìm kiếm, fetch web, parser và calendar integration.
- `models/`: các model dữ liệu dùng giữa các lớp.
- `ui/`: form, session state và Streamlit rendering.
- `prompts/`: prompt riêng cho research và planning.

Ranh giới này giữ logic nghiệp vụ khỏi Streamlit và giúp test service/workflow mà không cần mở trình duyệt.

## Trade-offs hiện tại

Project ưu tiên khả năng chạy được và dễ đọc hơn các yêu cầu production như queue, database, auth và distributed tracing. Vì vậy:

- state chỉ tồn tại trong lần chạy/session hiện tại;
- chưa có cache research hoặc fetch web;
- retry provider còn hạn chế;
- chưa có rate limiting hoặc authentication cho public app;
- Google OAuth chưa hỗ trợ multi-user public.

Những giới hạn này nên được xử lý trước khi dùng app ở quy mô lớn hoặc với dữ liệu người dùng nhạy cảm.
