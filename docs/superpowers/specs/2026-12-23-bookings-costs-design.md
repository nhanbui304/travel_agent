# Bookings, tickets and expected cost of a trip

Date: 2026-12-23. Status: approved and built, together with finding rooms and flights.

First of five parts agreed on 2026-12-23: **bookings and costs**, map filters, favourites, packing list, free limits. Each gets its own design.

**[proposed]** marks choices Claude made that were not settled separately in the discussion.

## Why

Everything about a trip should be in one place, whether the AI planned it or the user did by hand. Today the itinerary knows where to go and when, but the flight, the hotel, the reserved table and the money live somewhere else. TREK (demo.liketrek.com) keeps them with the trip; that is what the user liked. No code is copied from it (AGPL).

## Desired results

1. A booking of any kind is entered once and can be found again in seconds: in a list, and in the day it belongs to.
2. The trip shows an expected total per person that does not pretend to be complete.
3. People who may only view a trip never receive booking details.

## Out of scope this time

- Who paid and who owes whom.
- Uploading files such as PDF tickets. A link can be saved.
- Reading bookings from emails or photos.
- Moving stops because of a booking. The user adjusts the day.
- Pins on the map for bookings other than a room, and lines in the `.ics` file. **[proposed]**
- Telling the assistant about bookings. It may suggest dinner at an hour that is already booked. **[proposed]**
- A guide step about the new tabs. **[proposed]**

## Approaches considered

**Where it goes on the page**

| Option | Gains | Costs |
|---|---|---|
| **Tabs in the itinerary panel, next to the map (chosen by the user)** | The map stays in view, phones work the same way, the packing list later becomes a fourth tab | The panel is narrow, so bookings are a list that opens for details |
| Full-width pages like TREK | Every detail visible at once | No map, a separate phone layout, the most work |
| Everything inside the days | Simplest | A code has to be looked for day by day, and the packing list has no place |

From the third option we keep one thing: a booking also shows in its day.

**Where it is stored [proposed]**

| Option | Gains | Costs |
|---|---|---|
| Inside the itinerary | Undo and live updates work at once | Codes would go to viewers, into copies and to the AI unless every path removes them |
| **A table of its own (chosen)** | Private by default: nothing that handles the itinerary ever sees a code | No undo, a small addition for live updates, one SQL file to run |

## The page

```
┌ Singapore ─────────────────────┐
│ [Lịch trình]  Đặt chỗ  Chi phí │
│ Cả chuyến │ Ngày 1 │ Ngày 2    │
│ Ở Hotel Gracery, nhận 15:00    │
│ 09:20  VN655, SGN đến SIN      │   booking, no number
│ 12:00  1 Lau Pa Sat  Đã đặt    │   stop with a booking
├────────────────────────────────┤
│ Dự kiến ~3,2tr/người           │
└────────────────────────────────┘
```

- Three tabs above the day tabs: **Lịch trình**, **Đặt chỗ**, **Chi phí**. The day tabs show only in Lịch trình. The map does not change when a tab does.
- People who may only view the trip get no tabs and see the page as it is today, including the estimated price of each stop, which was always visible.
- The sample trip shows the tabs. Đặt chỗ and Chi phí invite the visitor to save the trip as their own first, and there is no line with the total. **[proposed]**
- On a phone the tabs are part of the sheet. In its lowest position the title, the tabs and the day tabs must still be visible.
- The look follows the road-sign theme. No emoji.

### Đặt chỗ

A list in order of date and time, grouped by date, those without a date last. Each row shows the kind (icon and name), the title, the time and the code. Opening a row shows the rest, a button to copy the code, the link, **Sửa** and **Xóa**. Deleting asks once more in the same place, because it cannot be undone.

Empty list: one line saying what can be kept here, and **Thêm đặt chỗ**.

Form fields. Only the kind and the title are required.

| Field | Notes |
|---|---|
| Kind | Máy bay, Tàu xe, Chỗ ở, Nhà hàng, Vé tham quan, Khác |
| Title | "VN655", "Hotel Gracery" |
| From, to | Only Máy bay and Tàu xe |
| Start date and time, end date and time | Chỗ ở calls them Nhận phòng and Trả phòng. Local time as printed on the ticket, never converted |
| Address | Not for Máy bay and Tàu xe |
| Code | |
| Price | In the trip's currency or in VND (no choice on a trip in Vietnam); "cả nhóm" (default) or "mỗi người" |
| Stop in the itinerary | Optional; lists the stops of the start date. Not for Máy bay, Tàu xe and Chỗ ở |
| Link | `https://` or `http://` only |
| Note | With the hint not to write card or passport numbers here **[proposed]** |

### In a day

- Day *n* is the trip's start date plus *n* − 1. A booking outside the trip's dates, such as a flight the evening before, is only in the list, marked "Ngoài ngày của chuyến".
- **Chỗ ở** is a line under the day's title: "Nhận phòng 15:00" on the first day, "Ở …" on the days between, "Trả phòng 11:00" on the last.
- **A booking linked to a stop** shows "Đã đặt" on that stop, with the booking's time if it differs from the stop's. When the stop was moved to another day, the mark says which day is booked, "Đã đặt 6/1, 18:30", and is coloured as a warning.
- **Any other booking** is a line among the stops, before the first stop that starts later. It has no number, cannot be dragged and does not count as a point on the way, so distances and times stay as they are. Without a time it stands under the day's title. One that ends on a later date also shows on the day it ends, at its end time.
- Clicking any of these opens the booking in Đặt chỗ.
- A link to a stop that no longer exists is ignored, and the booking shows as an ordinary line. Undoing the removal brings the link back.

### Chi phí

- At the top: the expected total per person, the total for the group, and the number of people with minus and plus (1 to 50). It starts at 2, which every trip already has saved.
- Then the parts: stops by day, Đi lại, Chỗ ở, Nhà hàng và vé, Khoản khác. Under Khoản khác, **Thêm khoản** adds a line with a name, a price, "cả nhóm" or "mỗi người", and a note, for things like taxis or shopping.
- What is missing is said by name: "Chưa có giá: Lau Pa Sat, Merlion Park và 3 điểm khác". A name leads to that stop or booking.
- One fixed line: "Giá các điểm là ước tính. Xăng xe, taxi chỉ tính khi bạn thêm vào."
- The bottom of Lịch trình shows "Dự kiến ~3,2tr/người" and opens Chi phí. On a phone it stands at the end of the list instead, to leave room. It is left out while no price is known.

**How the total is worked out**

1. Prices of stops are per person: the middle of the range, or the one end that is known. Zero means free, which is a known price.
2. A stop with a linked booking that has a price does not count; the booking does. Otherwise a reserved dinner would be counted twice.
3. A price for the group is divided by the number of people. The group total is the total per person times the number of people.
4. Everything is shown in VND, at the rate saved with the trip, the same one the stops use. For trips abroad the total also stands in the local currency. Without a saved rate, the sums stand side by side per currency and nothing is converted.
5. The total has "~" and is rounded to 10.000đ, because it contains estimates. A price that was typed in is shown exactly.

## Privacy

- The owner and people who may edit can read and change bookings. Everybody else gets a 403 from the server; the page hiding the tabs is not the protection.
- With "Ai có link đều chỉnh sửa được", anybody signed in with the link can see the codes. The share window says so next to that choice, and next to the role Chỉnh sửa: "Người chỉnh sửa thấy cả mã đặt chỗ và giá."
- "Sao chép chuyến" does not copy bookings.
- Bookings are not sent to the AI, not written to logs and not part of the live-update message.
- Deleting a trip deletes them.

## Server

New table `trip_extras`, in `docs/supabase_trip_extras.sql`, which is run once and may safely be run again. Only the service key can reach it, like the other tables.

- Changing the kind of a booking drops the fields the new kind does not have.
- One row per item: id, trip id (deleted with the trip), kind, and the rest as JSON, checked by the API: title, from, to, start and end date and time, address, position of a room, code, amount (two decimals), currency, per person or not, stop id, link, note, and `pending` for something chosen but not booked yet.
- The packing list is kept in the same table, as rows of kind `packing`.
- A line added in Chi phí is a row of kind `expense`. It never shows in Đặt chỗ or in a day.
- A trigger announces a change on the trip's existing live channel, saying only that bookings changed.

| Request | Does |
|---|---|
| `GET /api/trips/{id}/extras` | All rows and the number of people |
| `POST /api/trips/{id}/extras` | Add up to 60 at once, answers with them |
| `PUT /api/trips/{id}/extras/{item}` | Replace one |
| `DELETE /api/trips/{id}/extras/{item}` | Delete one |
| `PUT /api/trips/{id}/people` | Change the number of people, kept as `adults` in the trip's request |

Rules checked by the server: at most 300 rows per trip; amount from 0 to 1.000.000.000; currency is VND or the trip's; end is not before start; a booking is only found under its own trip; texts have a maximum length.

## Finding a room or a flight

Added on 2026-12-23. The search existed only in the LangGraph test workflow; the web app now uses the same `TravelSearchService`.

- It lives in **Đặt chỗ**, because what is found becomes a booking there. The itinerary is not touched.
- **Tìm chỗ ở** asks for dates (those of the trip), people and optionally a part of the city. The map shows the whole trip and a price at every room found, so one sees how far each is from the stops. The list can be ordered by distance to the stops, price or rating.
- **Tìm vé máy bay** starts with the airport nearest to the trip and the one used last time. A return trip is chosen in two steps, there and back, because Google sells it that way. The price is for both ways and everybody; it is kept on the flight there.
- **Đưa vào chuyến** saves it as "Chưa đặt", with a link. The app never books or pays. It counts in the expected cost.
- Every search costs a SerpAPI credit (a return trip costs two), so results stay for as long as the page is open, and links to Google Hotels and Google Flights are always there and free.

| Request | Does |
|---|---|
| `POST /api/trips/{id}/stays` | Rooms for a stay of 1 to 30 nights |
| `POST /api/trips/{id}/flights` | Flights there, or with the token of one of them the flights back |

Only for people who may edit the trip. Failures say nothing about the reason, because it can hold the key.

## When something goes wrong

- The table does not exist yet, or the database does not answer: the itinerary works as always, and the two tabs say "Chưa tải được đặt chỗ" with **Thử lại**. The line with the total is left out, because it would be too low.
- Saving fails: the form stays open with what was typed.
- Two people change the same booking: the last one to save wins. Changing one that was just deleted says "Đặt chỗ này vừa bị xóa".
- Someone else changes a booking: open pages load the list again. Without a live connection they look every 15 seconds, as they do for the itinerary. An open form keeps what is being typed.
- A changed number of people reaches other open pages the next time they load the bookings.

## Tests

- **Server:** each request as owner, editor, viewer, stranger and signed out; a booking of another trip; the limits above; copying a trip leaves bookings behind; reading a trip as a viewer contains no booking field.
- **Total:** a range, one known end, free, missing price, linked booking with and without price, group and per person, foreign currency with and without a rate, one person.
- **Day:** first, middle and last night; before the first stop, between two, after the last; no time; outside the trip; overnight flight; link to a removed stop; linked stop moved to another day.
- **Page:** viewers get no tabs; a failed save keeps the form; delete asks first; the itinerary still opens when bookings cannot be loaded.
- **By eye:** desktop and phone, including the lowest position of the sheet, on a stand-in server. No SerpAPI searches are needed for any of this.

## Left to the builder

File names, component boundaries, icons, exact spacing, maximum text lengths, and how the total and the placing in days are split into functions. They should be plain functions, so they can be tested without a page.
