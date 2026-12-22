# New web app: edit itineraries by hand, share like Google Docs

Date: 2026-12-22. Status: awaiting approval. No code yet.

**[proposed]** marks choices Claude made that were not settled separately in the discussion.

## Why

- Users can only change an itinerary through the assistant, or by adding and removing stops. They need to edit it themselves and know whether a change makes sense.
- The Streamlit interface looks bad: the chat panel pushes content around, the chat button and panel are in different corners, the Đà Lạt / Hội An suggestions are unnecessary, and "Tải lịch tour" (Upload tour schedule) doesn't explain how to use it.

## Desired results

1. Drag, drop and edit any stop, with times recalculated and a verdict on whether the change is a good idea, with reasons.
2. Share trips like Google Docs.
3. Visitors can try the app without signing in.
4. Changing pages, opening chat or switching days doesn't rerun the page.

## Out of scope this time

- Home page effects (dotted map, flight paths): start with a simple home page and redesign it later.
- Seeing which stop someone else is dragging, version history, comments.
- Splitting costs, packing lists, PDF export, booking, journals, offline use.
- Flight and hotel search: experimental in the old version, not carried over. **[proposed]**

## Options considered

| Option | Gains | Costs |
|---|---|---|
| Keep Streamlit | Least work | Any action may rerun the page, and shared edits only update after a few seconds |
| **Next.js + Python, both on Vercel (chosen)** | Smooth, one place to deploy, keeps the Python planner | Rewrite the interface; each run is limited to 300 seconds |
| Next.js on Vercel, Python on another server | No 300-second limit | One more place to manage, and free tiers often sleep when idle |

If measurements show that planning may exceed 300 seconds, split it into several steps before considering the third option.

Measured: the Python libraries without Streamlit take about 96 MB, and Vercel allows 500 MB. Outside `ui/`, only `config/settings.py` uses Streamlit.

## Pages

- **Home:** destination, number of days, start date, pace, transport and a "Lập lịch" (Plan) button; a "Dùng thử" (Try it) button; a section for people who already have a tour company's schedule. No Đà Lạt / Hội An suggestions.
- **My trips:** trips I created and trips I was invited to. Requires sign-in.
- **Itinerary:** list of days on the left, map on the right. Keep what exists: GTA-style day changes, expandable details, place search, `.ics` download.

**Tour schedule section:** a drop area for photos and a text box, right on the page. It explains: have a schedule from a tour company? Send a photo (png, jpg, webp, up to 4 MB) or paste the text, and the app turns it into an itinerary with a map that you can edit. The old version allowed 5 MB; this drops to 4 MB because Vercel accepts at most 4.5 MB per request.

**Chat:** a floating Facebook-style window, with the button and panel in the same bottom-right corner, on top of the page and never pushing content. It can be minimized. On phones it opens almost full screen. It is only on the itinerary page **[proposed]**, because creating a trip already has a form.

## Editing the itinerary

**On each stop:** drag within a day or to another day, start time, length of stay, notes, price, swap the place, lock the time, remove. Custom stops that aren't on Google can be added; to show one on the map, mark its position. Phones also get a "Chuyển sang ngày…" (Move to day…) action. Drag and drop must work with the keyboard.

**Recalculating times:** change as little as possible, the way the app already shifts times.
- A stop that was just dropped starts when the previous one ends plus travel time.
- Later stops are only pushed later when they overlap, never pulled earlier.
- Stops with locked times never move. If one can't be reached in time, warn.
- When the user changes a stop's time, that time is kept and later stops are recalculated.

**Verdict after an edit:** apply it right away, then show a card with the conclusion, reasons with numbers, and the "Hoàn tác" (Undo) and "Hỏi trợ lý" (Ask the assistant) buttons.
- Reasons come from: travel minutes before and after, opening hours, meals outside their time window, missing a locked stop, days ending too late.
- **Good idea:** saves 5 or more minutes of travel and causes no problems. **[proposed]**
- **Not recommended:** causes a problem, or adds 15 or more minutes of travel. **[proposed]**
- **Fine:** everything else.
- For "Not recommended", the app tries every position in that day and suggests the best one with a button to apply it.
- The verdict doesn't use AI. When opening hours are missing, say they are unknown instead of guessing.
- When a route can't be fetched, estimate it from the distance and label it as an estimate.

**Reordering a day automatically:** preview the new order and the minutes saved. Locked stops and meals keep their places.

**Weather:** daily temperature and chance of rain from Open-Meteo, no key needed. Show nothing for dates too far ahead to have a forecast. The free tier is for non-commercial use only and requires attribution.

## Google Docs style sharing

The "Chia sẻ" (Share) button opens a dialog:
- **Invite by email:** view or edit access, which takes effect when that person signs in with the same email. The app sends no mail; the owner sends the link. **[proposed]**
- **General access:** restricted / anyone with the link can view / anyone with the link can edit. The default is "anyone with the link can view".
- The owner can change or revoke access at any time.

| Who opens it | View | Edit | Change access, delete |
|---|---|---|---|
| Owner | yes | yes | yes |
| Person with edit access, signed in | yes | yes | no |
| Person with view access | yes | no, but can make a copy to edit | no |
| Stranger, when restricted | no | no | no |

- Editing and copying always require signing in with Google.
- Every change saves automatically, showing "Đang lưu" (Saving) and then "Đã lưu" (Saved).
- **Several people at once:** when someone else saves, my screen updates within a few seconds, and avatars show who is viewing.
- **No overwriting:** each save sends one change with a version number. If the version is old, the server reapplies the change to the latest version; if that isn't possible (the stop was deleted, for example), it says so and keeps the other person's version.
- **Undo:** only while nobody has made another edit after that change. **[proposed]**
- Old trips have no recorded creator: anyone with the link can view and copy them, and nobody can edit the original.

## Trying the app

- "Dùng thử" opens a sample trip to Vũng Tàu without signing in. Edits are stored in each person's browser, with a button to start over.
- Photos, reviews and opening hours are stored in the sample trip. Place search only looks in the saved catalogue. **The trial version never calls SerpAPI or AI.**
- Planning, chat, saving and sharing ask the user to sign in and use the existing free quota (5 a week).

## Technical notes

- Next.js (TypeScript) for the interface and FastAPI wrapping the existing Python services, in one Vercel project. The map stays MapLibre with OpenFreeMap.
- Supabase for data, Google sign-in (Supabase Auth) and change notifications (Realtime). Realtime only says that there is a new version; content is always loaded through the API, which checks permissions.
- All permissions are checked on the server. The browser never holds the Supabase admin key.
- New data: a fixed id for each stop, notes, time locks, a trip version number, general access, a members table. Length of stay uses the existing end time.
- Recalculating times and the verdict are a stateless API, shared by real trips and the trial version.
- Travel times between pairs of stops are saved, to avoid calling again on every drag.
- Old trips and old `?trip=` links must still open after the move.

## Testing and SerpAPI quota

The SerpAPI quota is nearly used up:
- Automated tests block all network calls to SerpAPI and use recorded data only.
- Browser checks use saved trips.
- Make one real call at the end for place search and one for place details, and ask first.
- Briefs sent to agy must state all of this.

Tests are required for: shifting and locking times, the verdict, the access table above, two people saving at once, and the trial version never calling SerpAPI.

## Order of work

1. Foundation: API, sign-in, read-only itinerary page, measuring planning time.
2. Editing: drag and drop, recalculating times, verdict, undo.
3. Sharing, permissions, updates when several people have a trip open.
4. Simple home page, tour schedules, My trips, trial version.
5. Floating chat, weather, automatic day ordering, personal keys, `.ics`.
6. Full switch: the Streamlit version runs in parallel until step 5 is done.

Each step: agy writes the code, neon high reviews it, Claude checks it, then ask before pushing.

## What the project owner has to do

- Create a Vercel project and connect it to the GitHub repo.
- Turn on Google sign-in in Supabase and add the new web address in Google Cloud.
- Run the new SQL file in Supabase.
- Enter the keys in Vercel's settings.
