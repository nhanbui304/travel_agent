# Wide pages for bookings, costs and packing: plan

**Goal:** Đặt chỗ, Chi phí and Đồ mang fill the window, with a table per day, bookings by kind or day, and packing groups side by side.

**Spec:** [2026-12-23-wide-trip-tabs-design.md](../specs/2026-12-23-wide-trip-tabs-design.md). The user approved it and asked to build it in one go.

**Constraints:** plain CSS, no new libraries, Vietnamese texts, no emoji, 44px targets on phones, no live SerpAPI calls, one commit per task, nothing pushed.

## Decisions made while planning

- Bookings and packing groups are **columns**: one column per kind (or date, or group), cards below each other in it. Rows of cards would leave a trip with one hotel and one flight as a single column again. Details open inside the column.
- Rows and day totals are rounded to 1.000đ, so that they visibly add up; only the totals of the trip are rounded to 10.000đ.
- The panel is widened with CSS and a `data-wide` mark on the page. The list of other places stays mounted but hidden, so the map does not move.

## Tasks

1. **Costs by day and kind.** `lib/extras.ts`: `tripCost(trip, items, people)` returns `{ total, tables, kinds, missing, known }`. `CostTable = { day?, rows, sum, missing }` (no `day`: the whole trip), `CostRow = { id, kind, name, time?, stop?, item?, sum? }`. `Expense` in `api/extras.py` accepts `start_date`. Tests in `extras.test.ts` and `test_api_extras.py`.
2. **Wide panel.** `TripEditor.tsx` sets `data-wide` when one of the three tabs of a saved trip is open and no room is being looked for. Test in `TripExtras.test.tsx`.
3. **Chi phí.** `Costs.tsx`: the tables, the side column, **Ngày** in the form.
4. **Đặt chỗ.** `groupBookings(trip, items, by)` with `by: "kind" | "day"`; the choice is kept as `bookings-by`.
5. **Đồ mang.** Columns, Tất cả / Chưa xếp.
6. **Checks.** The whole suite, the build, and a look at 1600, 1280, 1024 and a phone, with a full list and in the biggest serif lettering.

## Likely to go wrong

- A booking for a stop that is gone, or outside the trip's dates, must still be counted once.
- Two priced bookings for one stop.
- A trip abroad without a rate: no bars, amounts side by side.
- Ticking the last thing under Chưa xếp must not lose the keyboard's place.
- A day without stops, and a trip without a start date.
