# Wide pages for bookings, costs and packing

Date: 2026-12-23. Status: approved and built. Where it was built differently: bookings and packing groups stand in columns, a booking opens inside its column, the content is at most 1600px wide, and the side of Chi phí goes above the tables below about 1100px.

Changes how three tabs from [bookings and costs](2026-12-23-bookings-costs-design.md) look. What they store and who may see them stays the same, except for one optional field.

**[proposed]** marks choices Claude made that were not settled separately in the discussion.

## Why

Đặt chỗ, Chi phí and Đồ mang are one narrow column next to the map, read from top to bottom. The user finds that tiring and wants them big and easy to take in, like TREK: what each activity costs and what each day adds up to in a table, bookings by kind or by day, things to pack by category. No code is copied from TREK (AGPL).

## Desired results

1. Each activity's price and each day's total can be read without opening anything.
2. One sees at a glance which kinds of bookings are there and which are still to be booked.
3. A full packing list fits on one laptop screen, or nearly.

## Out of scope this time

- Who paid and who owes whom, a budget limit, exporting to a file.
- A timeline of bookings, file uploads, weights and bags.
- Dragging bookings or things between groups.
- The look of Lịch trình.

## Approaches considered

| Option | Gains | Costs |
|---|---|---|
| **Wide page over the map (chosen by the user)** | Room for a real table and several columns, closest to TREK | The map is out of sight until one goes back to Lịch trình |
| Half the screen | The map stays | The table is cramped, one or two columns of cards |
| The narrow panel, only regrouped | Least work | Still one column, which is the complaint |

How it is built **[proposed]**: the same panel grows over the map. A separate route per tab would load the trip again and lose what was typed or found; growing the panel keeps the live updates, undo and forms that work today.

## The page

- Choosing one of the three tabs widens the left panel to the whole window, with the usual margin. **Lịch trình** makes it narrow again, at the width the user had set, with the map where it was.
- The heading, tabs and account buttons stay at the top left, so nothing jumps under the pointer. The content is at most 1280px wide.
- The list of other places, the map buttons and the edge for resizing are hidden meanwhile. The assistant's button stays, and the page leaves room so it never covers the last row.
- **Tìm chỗ ở** goes back to the narrow panel with the map, because prices on the map are the point of it. Closing it returns to the wide page. **Tìm vé máy bay** and the booking form stay on the wide page, in a column of readable width. **[proposed]**
- Choosing an activity leads to that stop in Lịch trình, as today.
- The sample trip, where these tabs only invite to save, keeps the narrow panel. **[proposed]**
- Phones keep the sheet over the map: the same content in one column. Between a phone and 1000px the side column of Chi phí moves to the top. **[proposed]**
- Text size and lettering chosen under Aa apply. Nothing may be cut off at "Rất lớn".

## Chi phí

```
┌────────────────────────────────────────────┬─────────────────────┐
│ Ngày 1, Chủ Nhật 20/12                     │ ~3.200.000đ         │
│ Hoạt động        Loại       Mỗi người  Nhóm│ mỗi người           │
│ 09:00 Bạch Dinh  Tham quan    15.000đ   30k│ ~6.400.000đ cả nhóm │
│ 12:00 Cơm Niêu   Ăn uống    ~115.000đ  230k│ −  2 người  +       │
│ 15:00 Bãi Trước  Tham quan  Chưa rõ giá    │                     │
│ Tổng ngày 1                 ~130.000đ  260k│ Theo loại           │
├────────────────────────────────────────────┤ Ăn uống   ████ 900k │
│ Ngày 2 …                                   │ Chỗ ở     ███  800k │
├────────────────────────────────────────────┤ Tham quan █    200k │
│ Chung cả chuyến                            │                     │
│ Hotel Gracery    Chỗ ở      800.000đ  1,6tr│ 1 mục chưa rõ giá   │
│ [Thêm khoản]                               │                     │
└────────────────────────────────────────────┴─────────────────────┘
```

(Amounts are shortened here to fit; the page writes them in full.)

- One table per day, in the order of the plan, then **Chung cả chuyến**. Real table markup, figures aligned right.
- Every stop has a row, also one without a price. It says "Chưa rõ giá", free ones say "Miễn phí", and the day's total then adds "chưa gồm 1 mục chưa rõ giá". This replaces the list "Chưa có giá: …".
- **Which day a booking counts for:** a booking linked to a stop replaces the price in that stop's row, on the stop's day, and the row says "Đã đặt" or "Định đặt". Without a price of its own it only adds that word, and the estimate stays. Several priced bookings for one stop each get a row. Any other booking stands on its start date. Rooms, bookings without a date and those outside the trip's dates are under Chung cả chuyến; a room is not divided over its nights. **[proposed]**
- **Thêm khoản** gets an optional **Ngày**, so a taxi on day 2 is part of day 2. This is the only new data: the server accepts `start_date` for an expense. Without it, it is under Chung cả chuyến, like every cost added before. **[proposed]**
- Kinds: Ăn uống, Tham quan, Đi lại, Chỗ ở, Khác. Cafes count as Ăn uống. The bars on the right are ordered by amount, all in one colour, each with its name and amount.
- With one person the column for the group is left out.
- Prices are worked out as before: the middle of a range, booked prices exact, estimates with "~", sums rounded to 10.000đ. The days and Chung cả chuyến together are the total of the trip; where rounding makes them differ by a little, the total is the one worked out from unrounded amounts.
- A trip abroad shows dong in the table and the local currency under the totals. Without a rate, amounts stay in their own currency and the bars are left out.
- Clicking a stop opens it in Lịch trình, a booking opens it in Đặt chỗ, an added cost opens its form in place.
- On a phone each row has the name and kind on the left and the price per person on the right; the group amount is only in the totals.

## Đặt chỗ

```
 [Theo loại] Theo ngày        [Tìm chỗ ở] [Tìm vé máy bay] [Tự ghi vào]
 Máy bay  2                          Chỗ ở  1
 ┌─────────────────┐ ┌─────────────┐ ┌─────────────────┐
 │ VN655   ABC123  │ │ VN654       │ │ Hotel Gracery   │
 │ SGN đến SIN     │ │ SIN đến SGN │ │ 5/1 đến 8/1     │
 │ 5/1, 09:20      │ │ Chưa đặt    │ │ Đã đặt          │
 └─────────────────┘ └─────────────┘ └─────────────────┘
```

- **Theo loại** is first; **Theo ngày** groups by date as today. The choice is kept in this browser.
- By kind: Máy bay, Tàu xe, Chỗ ở, Nhà hàng, Vé tham quan, Khác, only those that have something, each with its icon and count. Within a kind they are ordered by date.
- A card shows without a click: title, route or address, date and time, code, price, and "Đã đặt" or "Chưa đặt" in words, not only in colour. Cards stand two to four in a row.
- Clicking a card opens its details in place across the full row, with the buttons of today: Mở link, Chép mã, Sửa, Xóa (asks again).
- Nothing booked yet: the line of today and the three buttons.

## Đồ mang

- One card per group, two to four columns, each as high as its content. The card's heading has the name and "3/7".
- At the top: "Còn 12 món chưa bỏ vào vali" with the road that fills up, and a choice **Tất cả / Chưa xếp**. With Chưa xếp, ticked things leave the list. **[proposed]**
- Each card ends with the field to add a thing; after the last card stands the field for a new group.
- Ticking, removing and **Lấy lại** work as today.

## Accessibility and motion

- The panel grows in about 0.3s, at once with reduced motion. Changing between the three wide tabs has no such movement.
- Focus stays on the chosen tab. Tables have headings and a caption with the day.
- Controls are at least 44px high on phones.

## Checks

- Tests: costs by day and kind add up to `tripCost`'s total, for linked, undated, abroad and unknown prices; an expense with a day; both groupings of bookings; the wide panel opens, narrows for Tìm chỗ ở and comes back; Chưa xếp.
- Looked at in 1600, 1280, 1024 and phone width, with an empty, a usual and a full trip, and once in "Rất lớn" with "Có chân".
- No live SerpAPI calls while testing.

## Left to the builder

File layout, class names, exact spacing and column breakpoints, within the road-sign look: plain CSS, no new libraries, no emoji.
