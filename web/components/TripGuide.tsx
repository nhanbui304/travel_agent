import { calendarWord } from "@/lib/googleCalendar";
import { guideDone } from "@/lib/guide";
import { AWAY, HALF, isPhone, type SheetStop } from "@/lib/useSheet";
import Guide, { type GuideStop } from "./Guide";

type Props = {
  /** The sample trip, which lives only in this browser. */
  sample: boolean;
  readOnly: boolean;
  /** One day, or the whole trip. */
  onShow: (whole: boolean) => void;
  /** How high the plan stands on a phone. */
  onSheet: (stop: SheetStop) => void;
  onClose: () => void;
};

/** What the guide says about the trip page. */
export default function TripGuide({ sample, readOnly, onShow, onSheet, onClose }: Props) {
  const phone = isPhone();
  const plan = () => {
    onShow(false);
    onSheet(HALF);
  };
  const map = () => {
    onShow(true);
    onSheet(AWAY);
  };
  const editing: GuideStop[] = [
    {
      at: ".stop .stop-head",
      title: "Kéo để đổi thứ tự",
      text: "Nắm ba gạch rồi kéo lên hoặc xuống, app tính lại giờ cho cả ngày. Thả lên một ngày ở trên thì điểm dời sang ngày đó.",
      hand: { does: "drag", at: ".stop .grip" },
      arrive: plan,
    },
    {
      at: ".day-actions",
      title: "Thêm điểm của bạn",
      text: "Tìm theo tên hoặc chấm một chỗ trên bản đồ. Đi lòng vòng quá thì bấm “Sắp lại ngày” hoặc “Sắp lại cả chuyến” để app tìm đường gọn hơn. Hôm đi mà trễ thì bấm “Đang trễ”, app dồn lại phần còn lại của ngày.",
      arrive: plan,
    },
    {
      at: ".part-tabs",
      title: "Vé, tiền và vali",
      text: "Đặt chỗ giữ vé và phòng, tìm giá ngay tại đó. Chi phí cộng ra số tiền mỗi người. Đồ mang nhắc bạn xếp vali.",
      arrive: plan,
    },
  ];
  const stops: GuideStop[] = [
    {
      at: ".day-tabs",
      title: "Mỗi ngày một màu",
      text: "Bấm vào ngày nào, lịch và bản đồ chuyển sang ngày đó. Bấm tên một điểm để xem giờ mở cửa và đánh giá.",
      hand: { does: "tap", at: ".day-tabs button:nth-child(3), .day-tabs button:last-child" },
      arrive: plan,
    },
    ...(readOnly ? [] : editing),
    {
      at: ".map-view",
      above: phone ? ".trip-side" : undefined,
      title: "Cả chuyến trên bản đồ",
      text: "Số trên ghim là thứ tự trong ngày. Bấm ghim để mở điểm đó trong lịch, bấm " + (phone ? "“Địa điểm”" : "hàng nút nhỏ ở trên") + " để tìm quán ăn, chỗ chụp hình, khách sạn hay siêu thị quanh đó.",
      arrive: map,
    },
    {
      at: phone ? ".kind-pick" : ".extras-open",
      title: "Còn chỗ khác để ghé",
      text: readOnly
        ? "Những nơi đáng ghé mà chưa có trong lịch nằm ở đây."
        : `Những nơi đáng ghé mà chưa có trong lịch${phone ? " nằm trong “Gợi ý khác”" : ""}. Bấm Thêm${phone ? "" : " hoặc kéo sang lịch"}, app tự tìm giờ hợp.`,
      arrive: plan,
    },
    ...(readOnly
      ? []
      : [
          {
            at: ".chat-open",
            title: "Cần gì cứ nhắn trợ lý",
            text: `Nhờ tìm quán, hỏi về một chỗ, sửa lịch bằng lời, hoặc gửi ảnh lịch trình để đối chiếu.${sample ? " Dùng được sau khi bạn lưu chuyến." : ""}`,
            says: "Tìm quán gà nướng gần đây",
            arrive: plan,
          },
        ]),
    {
      at: ".trip-bar",
      title: sample ? "Lưu lại rồi mang theo" : "Mang lịch đi cùng",
      text: sample
        ? `Lưu chuyến để mở trên máy khác và rủ bạn bè cùng sửa. ${phone ? "Trong ba chấm, " : ""}“${calendarWord()}” đưa các điểm vào lịch trên điện thoại.`
        : `${phone ? "Trong ba chấm, " : ""}“${calendarWord()}” đưa các điểm vào lịch trên điện thoại.${readOnly ? "" : " “Chia sẻ” để bạn bè cùng xem hoặc cùng sửa."}`,
      arrive: plan,
    },
  ];

  return (
    <Guide
      welcome={{
        title: "Đi một vòng cho quen đường nhé?",
        text: "Khoảng một phút, xe dừng ở những chỗ bạn sẽ dùng nhiều nhất.",
      }}
      stops={stops}
      goodbye={{
        title: "Tới nơi rồi",
        text: "Muốn đi lại vòng này, bấm " + (phone ? "ba chấm rồi “Hướng dẫn”." : "dấu hỏi trên bản đồ."),
        ...(sample
          ? { go: { label: "Lập chuyến của tôi", href: "/" }, stay: "Xem tiếp chuyến mẫu" }
          : { stay: "Vào lịch" }),
      }}
      onClose={() => {
        guideDone();
        onClose();
      }}
    />
  );
}
