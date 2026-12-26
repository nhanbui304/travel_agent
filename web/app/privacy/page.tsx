import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Quyền riêng tư",
  description: "App Đi đây đi đó lưu gì, gửi gì cho ai, và cách xóa.",
};

/** Where people can write to. Without it the page leaves the contact out. */
const CONTACT = process.env.NEXT_PUBLIC_CONTACT_EMAIL;

// What this page says has to match the code: change both together.
export default function PrivacyPage() {
  return (
    <main className="mine policy">
      <h1>Quyền riêng tư</h1>
      <p>
        Đi đây đi đó giúp bạn lập lịch trình du lịch. Trang này ghi app lưu gì, gửi gì cho ai và cách xóa. App không bán dữ liệu,
        không chạy quảng cáo và không gắn công cụ theo dõi. Cập nhật ngày 26/12/2026.
      </p>

      <section>
        <h2>App lưu gì trên máy chủ</h2>
        <ul>
          <li><b>Tài khoản:</b> khi bạn đăng nhập bằng Google, app nhận email, tên và ảnh đại diện. App không biết mật khẩu của bạn.</li>
          <li><b>Chuyến đi:</b> lịch trình, đặt chỗ, chi phí và đồ mang bạn nhập, cùng tối đa 20 bản cũ để hoàn tác.</li>
          <li><b>Tin nhắn với trợ lý trong chuyến:</b> lưu cùng chuyến, kèm email người gửi và dấu hiệu khi có gửi ảnh. Ai được sửa chuyến thì đọc được.</li>
          <li><b>Địa điểm yêu thích</b> của bạn.</li>
          <li><b>Số lượt dùng mỗi ngày và mỗi tuần</b> theo email, để tính lượt miễn phí. Số thư mời cũng được đếm theo email người gửi và người nhận, để chặn thư rác. Khi chưa đăng nhập, app đếm bằng mã tạo từ địa chỉ mạng, không lưu địa chỉ đó.</li>
          <li><b>Dữ liệu lúc lập lịch:</b> yêu cầu và kết quả từng bước, kèm email của bạn.</li>
        </ul>
        <p>App không lưu ảnh lịch trình bạn gửi (cả khi dựng lịch lẫn khi gửi cho trợ lý), tin nhắn ở ô chat trang chủ và key riêng.</p>
      </section>

      <section>
        <h2>App lưu gì trong trình duyệt</h2>
        <p>
          Phiên đăng nhập, key riêng, chuyến mẫu bạn đã sửa và lựa chọn giao diện nằm trong trình duyệt của bạn. Key riêng chỉ đi qua
          máy chủ lúc cần dùng, và bị xóa khi bạn đăng xuất.
        </p>
      </section>

      <section>
        <h2>Google Lịch</h2>
        <ul>
          <li>Chỉ khi bạn bấm “Thêm vào Google Lịch”, app mới xin quyền tạo lịch và sửa những lịch do chính app tạo. App không xem được các lịch khác của bạn.</li>
          <li>App dùng quyền này để tạo nhóm lịch cho chuyến, cập nhật khi bạn bấm lại và gỡ những mục không còn trong chuyến.</li>
          <li>Trình duyệt của bạn gọi thẳng Google. Quyền truy cập hết hạn sau khoảng một giờ, không gửi tới và không lưu trên máy chủ của app. Trình duyệt chỉ nhớ mã của nhóm lịch đã tạo.</li>
          <li>Dữ liệu Google Lịch không được chuyển cho ai, không dùng cho quảng cáo và không đưa cho AI.</li>
          <li>Bạn có thể xóa nhóm lịch trong Google Lịch và <a href="https://myaccount.google.com/connections" target="_blank" rel="noreferrer">gỡ quyền của app</a> bất cứ lúc nào.</li>
        </ul>
        <p lang="en">
          Đi đây đi đó’s use and transfer of information received from Google APIs adheres to the{" "}
          <a href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noreferrer">
            Google API Services User Data Policy
          </a>
          , including the Limited Use requirements.
        </p>
      </section>

      <section>
        <h2>App gửi gì cho dịch vụ khác</h2>
        <ul>
          <li><b>Google Gemini:</b> yêu cầu chuyến đi, lịch trình, tin nhắn với trợ lý và ảnh lịch trình bạn gửi, để AI đọc và trả lời. Với gói miễn phí, Google có thể dùng nội dung này để cải thiện sản phẩm, nên đừng ghi thông tin nhạy cảm.</li>
          <li><b>Tavily, SerpAPI, Google Maps, OpenStreetMap và HeiGIT:</b> tên nơi cần tìm (kể cả điểm trong ảnh bạn chọn tra thêm), tọa độ, ngày đi và số khách khi tra phòng hoặc vé, để tìm địa điểm, giá và đường đi.</li>
          <li><b>Open-Meteo và OpenFreeMap:</b> trình duyệt tải thời tiết và bản đồ từ đây, nên họ thấy địa chỉ mạng của bạn và vùng bạn xem.</li>
          <li><b>Gmail:</b> khi bạn mời ai đó bằng email, app có thể gửi họ một thư mời. Thư ghi email của bạn, tên chuyến, ngày đi và link. Thư đã gửi nằm trong hộp thư của app.</li>
          <li><b>Supabase và Vercel:</b> nơi app lưu dữ liệu và chạy trang web. Họ có thể ghi nhật ký truy cập, gồm địa chỉ mạng.</li>
        </ul>
        <p>App không gửi email hay tên của bạn cho các dịch vụ tìm kiếm và AI, trừ khi bạn tự viết vào tin nhắn. Các dịch vụ này có thể đặt máy chủ ngoài Việt Nam.</p>
      </section>

      <section>
        <h2>Ai xem được chuyến của bạn</h2>
        <p>
          Chuyến mới tạo thì ai có link cũng xem được. Bấm “Chia sẻ” trong chuyến để tắt, hoặc chọn từng người được xem hay sửa. Người
          cùng mở chuyến thấy tên bạn. Người được chia sẻ thấy email của chủ chuyến.
        </p>
      </section>

      <section>
        <h2>Lưu bao lâu và cách xóa</h2>
        <ul>
          <li>Chuyến được giữ cho tới khi bạn xóa. Xóa ở <Link href="/trips">Chuyến của tôi</Link> là mất luôn lịch trình, bản cũ, tin nhắn, đặt chỗ và chi phí của chuyến đó.</li>
          <li>Địa điểm yêu thích: bấm lại trái tim để xóa.</li>
          <li>Tài khoản, số lượt dùng và dữ liệu lúc lập lịch: app chưa có nút tự xóa.{CONTACT && " Bạn viết email cho chúng tôi để yêu cầu xóa."}</li>
        </ul>
      </section>

      {CONTACT && (
        <section>
          <h2>Liên hệ</h2>
          <p>
            Hỏi về dữ liệu hoặc muốn xóa: <a href={`mailto:${CONTACT}`}>{CONTACT}</a>. Hãy gửi từ email bạn dùng để đăng nhập.
          </p>
        </section>
      )}
    </main>
  );
}
