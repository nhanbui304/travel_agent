---
name: Đi đây đi đó
description: Lịch trình du lịch theo ngày, đọc như biển chỉ đường.
colors:
  nen-sang: "#F4F7F8"
  muc: "#14202B"
  muc-phu: "#52616D"
  vien: "#D3DCE2"
  vien-o-nhap: "#8D9BA6"
  xanh-bien-bao: "#0B4F9E"
  xanh-bien-bao-dam: "#083C7A"
  vang-son-duong: "#F6C21C"
  nhua-duong: "#3B4853"
  loi: "#A3201A"
  can-chu-y: "#8A4306"
  tot: "#0E7A4B"
  nen-ban-do: "#165CAE"
  re-chuot: "#E6ECF0"
  cho-anh: "#DCE4E9"
  ngay-1: "#C8202B"
  ngay-2: "#0B4F9E"
  ngay-3: "#0E7A4B"
  ngay-4: "#6B3FA0"
  ngay-5: "#B4500A"
typography:
  display:
    fontFamily: "Barlow Condensed, Arial Narrow, sans-serif"
    fontSize: "clamp(56px, 8.4vw, 124px)"
    fontWeight: 700
    lineHeight: 1.02
    letterSpacing: "-0.015em"
  headline:
    fontFamily: "Barlow Condensed, Arial Narrow, sans-serif"
    fontSize: "48px"
    fontWeight: 700
    lineHeight: 1.04
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Barlow Condensed, Arial Narrow, sans-serif"
    fontSize: "26px"
    fontWeight: 700
    lineHeight: 1.14
  body:
    fontFamily: "Barlow, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Barlow, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
rounded:
  control: "8px"
  card: "12px"
  panel: "14px"
  sheet: "18px"
components:
  button-solid:
    backgroundColor: "{colors.xanh-bien-bao}"
    textColor: "#FFFFFF"
    rounded: "{rounded.control}"
    padding: "4px 13px"
    height: "40px"
  button-solid-hover:
    backgroundColor: "{colors.xanh-bien-bao-dam}"
  button-quiet:
    backgroundColor: "#FFFFFF"
    textColor: "{colors.muc}"
    rounded: "{rounded.control}"
    padding: "4px 13px"
    height: "40px"
  day-tab:
    backgroundColor: "#FFFFFF"
    rounded: "9px"
    height: "46px"
---

# Design System: Đi đây đi đó

Màu và font khai báo trong `app/globals.css` và `app/layout.tsx`. Style riêng của trang lịch nằm ở `app/trip.css`, của trang chủ và các trang nền xanh ở `app/home.css`.

## Overview

**Creative North Star: "Biển chỉ đường"**

App dùng đúng một hình: tấm biển giao thông. Nền màu, góc bo, một đường sơn trắng chạy sát mép trong, và mũi nhọn khi cần chỉ vào chỗ nào đó. Số thứ tự, ghim, tab ngày, tên thành phố và logo đều là tấm biển này. Một ngày là con đường nhựa có vạch sơn, các điểm đứng dọc theo đường.

Phần còn lại giữ yên tĩnh: nền sáng, chữ đậm rõ, ít bóng đổ. Chỗ được phép táo bạo là camera bản đồ. Nó bay khi đổi ngày, và hạ xuống từ bản đồ cả nước khi mở một chuyến.

## Colors

Màu lấy từ biển báo và mặt đường.

- **Xanh biển báo** (`--sign`): nút chính, liên kết, logo. Rê chuột thì sang `--sign-deep`.
- **Vàng sơn đường** (`--paint`): thứ đang được chọn, đang làm, hoặc chỗ sắp thả. Chữ trên nền vàng luôn là `--ink`.
- **Màu ngày** (`--day`): đỏ, xanh, lục, tím, cam, lặp lại từ ngày thứ sáu. Danh sách nằm trong `lib/trip.ts`; component chỉ đọc `--day`.
- **Nhựa đường** (`--asphalt`): con đường và tab "Cả chuyến".
- **Nền bản đồ** (`--land`): xanh của bản đồ cả nước. Dùng làm nền chờ để không chớp trắng.
- **Lỗi, cần chú ý, tốt** (`--wrong`, `--warn`, `--good`): luôn đi kèm chữ.
- **Rê chuột, chỗ chờ ảnh** (`--hover`, `--blank`).

**The Red Is A Day Rule.** Đỏ tươi là màu của ngày 1. Không dùng cho nút chính, và không đặt mảng đỏ lớn cạnh vàng.

## Typography

**Barlow Condensed** (`--sign-font`) cho những gì sẽ nằm trên biển: tiêu đề, tên địa điểm, giờ, số km, số thứ tự. **Barlow** (`--font`) cho câu đọc, nút và ô nhập.

- **Display** (700, 56 đến 124px): chỉ ở màn đầu trang chủ.
- **Headline** (700, 48px, điện thoại 36px): tên chuyến.
- **Title** (700, 26px; bữa ăn 600, 21px): tên địa điểm, luôn là chữ lớn nhất trong một điểm.
- **Body** (400, 16px), dòng phụ 15px.
- **Label** (600, 15px): nút.

Chỉ tải Barlow 400, 500, 600 và Barlow Condensed 500, 600, 700. Thêm độ đậm mới là thêm file font cho mọi trang.

**The Dot Below Rule.** Chữ bị cắt bằng `line-clamp` phải có đệm dưới, nếu không dấu nặng của ạ, ợ, ị bị mất.

## Layout

- **Trang lịch, màn rộng:** lịch bên trái rộng `clamp(380px, 40vw, 488px)`, bản đồ chiếm phần còn lại.
- **Trang lịch, điện thoại cầm dọc:** lịch là tấm kéo có ba nấc trên bản đồ. Áp dụng khi rộng tối đa 820px và cao từ 521px, hoặc rộng dưới 600px. Điều kiện này nằm ở cả `app/trip.css` và `isPhone()` trong `lib/useSheet.ts`, sửa thì sửa cả hai.
- **Trang lịch, màn thấp** (điện thoại xoay ngang, phóng to 200%): vẫn hai cột, cả cột trái cuộn.
- **Trang chủ, màn chờ, trang báo lỗi:** `Scene` hoặc `.hero`, tiêu đề và thẻ trắng nằm trên bản đồ cả nước.
- **Các trang khác** chuyển thành một cột ở 820px (Key riêng ở 899px).
- Dưới 820px, chỗ bấm tối thiểu 44x44px. Nút hay dùng nằm nửa dưới màn hình.

## Elevation & Depth

Mặt phẳng là mặc định. Bóng chỉ dành cho thứ thật sự nằm đè lên thứ khác: thẻ trên bản đồ, menu, hộp thoại, thẻ đang mở, thẻ đang kéo. Bóng luôn lệch xuống và mờ, pha từ màu mực (`rgb(20 32 43 / …)`).

## Shapes

- `.plate`: hình vuông, bo 22% cạnh, đường sơn trắng bên trong. Đổi cỡ bằng `--size`, đổi màu bằng `--day`. Bữa ăn (`.is-meal`) đảo màu: nền trắng, viền và số theo màu ngày.
- Mũi nhọn vẽ bằng `clip-path` ở `::after`. Chỉ xuống khi là ghim hoặc tab đang chọn, chỉ sang phải khi dẫn vào một chuyến.
- Bo góc: nút và ô nhập 8px, thẻ 12px, khung lớn 14px, tấm kéo 18px.

## Components

- **Nút** (`.solid`, `.quiet`, `.link`): mỗi vùng một nút `.solid`. Xóa dùng `.quiet.danger`. Liên kết dạng nút dùng chung class.
- **Đăng nhập** (`SignInButton`): dùng cho trang cần tài khoản, có sẵn câu báo khi không mở được trang của Google.
- **Trang chỉ nói một việc** (`Scene`): lỗi, bị chặn, chưa đăng nhập, màn chờ. Luôn có ít nhất một lối đi tiếp.
- **Điểm trong lịch** (`StopRow`): tên, giờ, ảnh, rồi đánh giá và giá. Cả thẻ bấm được. Kéo bằng tay nắm hoặc dời bằng menu.
- **Địa điểm khác** (`Suggestions`): khung bên phải, ẩn hiện bằng nút, lấy chỗ của bản đồ. Không mở cùng lúc với trợ lý. Kéo thẻ sang lịch thì cả ngày sáng vàng, thả ra `AddOption` hỏi có tự sắp giờ không. Điện thoại: tấm phủ lên lịch, chỉ dùng nút Thêm.
- **Hai cách bắt đầu** (`.ways` ở trang chủ): nhập điểm đến hoặc gửi ảnh lịch trình, ngang hàng nhau. Thả hoặc dán ảnh ở đâu trên trang cũng được.
- **Ghim** (`TripMap`): trỏ vào thì nổi lên kèm ảnh và tên, danh sách sáng theo. Trỏ không làm bản đồ di chuyển.
- **Phạm vi bản đồ** (`tripArea`): chỉ kéo được quanh chuyến đi, thêm khoảng 80 km mỗi phía. Mất hết ghim khỏi tầm nhìn thì hiện nút "Về chuyến đi". Camera luôn nhìn thẳng, không nghiêng.
- **Bản đồ cả nước** (`CountryMap`): luôn có nhãn Quần đảo Hoàng Sa và Quần đảo Trường Sa.
- **Menu**, **hộp thoại** (`.share`): trên điện thoại hộp thoại trượt lên từ cạnh dưới. Đóng thì bàn phím về chỗ cũ.
- **Focus bàn phím:** viền vàng 3px có mép tối bên trong, để thấy được cả trên nền sáng lẫn nền xanh.
- **Chuyển động:** đường cong `--settle`. `prefers-reduced-motion` thì tới thẳng kết quả.
- **Tiếng** (`lib/sound.ts`): mặc định tắt, không bao giờ là cách duy nhất để báo một việc.

## Do's and Don'ts

### Do:
- **Do** viết tiếng Việt ngắn, nói thẳng công dụng. Câu báo lỗi nói chuyện gì xảy ra và làm gì tiếp.
- **Do** để chuyến thiếu ảnh, giờ, tọa độ hoặc đánh giá vẫn gọn; thiếu thì nói là thiếu.
- **Do** để lịch hiện trước, bản đồ tải sau. Trang vẫn dùng được khi bản đồ hỏng.
- **Do** vẽ icon trong `components/icons.tsx`, và chỉ khi icon có nghĩa.

### Don't:
- **Don't** dùng hình cột cây số, hộ chiếu, la bàn hay máy bay giấy.
- **Don't** dùng gradient trang trí, kính mờ, emoji, nhãn nhỏ phía trên tiêu đề, hay lưới thẻ giống hệt nhau.
- **Don't** vẽ đường nối các điểm trên bản đồ.
- **Don't** bịa phần trăm, thời gian còn lại, đánh giá hay ảnh bìa.
- **Don't** kêu khi rê chuột, và không có nhạc nền.
