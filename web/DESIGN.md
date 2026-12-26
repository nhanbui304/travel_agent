---
name: Đi đây đi đó
description: Day-by-day travel itineraries that read like road signs.
colors:
  surface: "#F4F7F8"
  ink: "#14202B"
  ink-soft: "#52616D"
  border: "#D3DCE2"
  field-border: "#8D9BA6"
  sign-blue: "#0B4F9E"
  sign-blue-deep: "#083C7A"
  road-paint: "#F6C21C"
  asphalt: "#3B4853"
  error: "#A3201A"
  warning: "#8A4306"
  good: "#0E7A4B"
  map-land: "#FBFCFC"
  map-sea: "#D3E0E6"
  hover: "#E6ECF0"
  image-blank: "#DCE4E9"
  day-1: "#C8202B"
  day-2: "#0B4F9E"
  day-3: "#0E7A4B"
  day-4: "#6B3FA0"
  day-5: "#B4500A"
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
    backgroundColor: "{colors.sign-blue}"
    textColor: "#FFFFFF"
    rounded: "{rounded.control}"
    padding: "4px 13px"
    height: "40px"
  button-solid-hover:
    backgroundColor: "{colors.sign-blue-deep}"
  button-quiet:
    backgroundColor: "#FFFFFF"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "4px 13px"
    height: "40px"
  day-tab:
    backgroundColor: "#FFFFFF"
    rounded: "9px"
    height: "46px"
---

# Design System: Đi đây đi đó

Colors and fonts are declared in `app/globals.css` and `app/layout.tsx`. Styles for the itinerary page are in `app/trip.css`, and those for the home page and the other light-map pages are in `app/home.css`.

## Overview

**Creative North Star: "The road sign"**

The app uses a single shape: the road sign. It has a colored face, rounded corners, a white painted line just inside the edge, and a point when it needs to point at something. Stop numbers, pins, day tabs, city names and the logo are all this sign. A day is an asphalt road with painted lines, and the stops stand along it.

Everything else stays quiet: light background, dark readable text, few shadows. The map camera is the one place allowed to be bold. It flies when the day changes, and descends from the country map when a trip opens.

## Colors

The colors come from road signs and road surfaces.

- **Sign blue** (`--sign`): primary buttons, links, logo. Hover moves to `--sign-deep`.
- **Road paint yellow** (`--paint`): whatever is selected, in progress, or about to receive a drop. Text on yellow is always `--ink`.
- **Day colors** (`--day`): red, blue, green, purple, orange, repeating from the sixth day. The list is in `lib/trip.ts`; components only read `--day`.
- **Asphalt** (`--asphalt`): the road and the "Cả chuyến" (whole trip) tab.
- **Map sea & land** (`--land` `#D3E0E6`, far-out land `#FBFCFC`, Việt Nam `#F6C21C`): the light Asia map on the home page, waiting/error scenes, my trips and far-out trip views. Dark ink (`--ink`) and soft asphalt (`--asphalt`) text sit directly over this surface; from zoom 9 on, the map transitions to the detailed itinerary palette (`#EDF1F0` land, `#A6D0EC` water).
- **Error, warning, good** (`--wrong`, `--warn`, `--good`): always shown together with text.
- **Hover and image placeholder** (`--hover`, `--blank`).

**Light and dark.** The choice is under "Aa" (Theo máy, Sáng, Tối; the device decides until one is chosen), with a one-click button in the site heading on wider screens. `lib/look.ts` puts `data-dark` on `<html>`, `app/globals.css` holds both palettes, and `lib/mapLook.ts` repaints the map. The list at the top of this file is the light one. Signs, days and Việt Nam keep their colours in the dark; what lies around them turns to asphalt. When writing CSS:

- A surface is `--card`, never `#fff`. `#fff` is only for what is painted on a sign.
- Blue words are `--link`; `--sign` is the blue behind white words. Words in a day's colour mix in `--day-light`.
- What is written on yellow or on a white sign is `--dark`, which never changes.
- Text in `--card` goes on `--ink`, `--good` and `--warn`, which turn light in the dark.

**The Red Is A Day Rule.** Bright red is the color of day 1. Don't use it for primary buttons, and don't put large red areas next to yellow.

## Typography

**Barlow Condensed** (`--sign-font`) is for anything that would appear on a sign: headings, place names, times, distances, stop numbers. **Barlow** (`--font`) is for sentences, buttons and inputs.

- **Display** (700, 56 to 124px): only on the home page's opening screen.
- **Headline** (700, 48px, 36px on phones): the trip name.
- **Title** (700, 26px; meals 600, 21px): the place name, always the largest text in a stop.
- **Body** (400, 16px), secondary lines 15px.
- **Label** (600, 15px): buttons.

Only Barlow 400, 500, 600 and Barlow Condensed 500, 600, 700 are loaded. Every extra weight is another font file on every page.

**The Dot Below Rule.** Text cut with `line-clamp` needs padding below it, otherwise the dots under ạ, ợ and ị disappear.

## Layout

- **Itinerary page, wide screens:** itinerary on the left at `clamp(380px, 40vw, 488px)`, map in the remaining space.
- **Itinerary page, phones held upright:** the itinerary is a sheet over the map with three stops. This applies up to 820px wide when the screen is at least 521px tall, or below 600px wide. The condition is in both `app/trip.css` and `isPhone()` in `lib/useSheet.ts`; change them together.
- **Itinerary page, short screens** (phones on their side, 200% zoom): still two columns, and the whole left column scrolls.
- **Home page, waiting screen, error pages:** `Scene` or `.hero`, with the dark `--ink` heading, transparent light-surface top bar and white card over the light Asia map.
- **Other pages** become one column at 820px (the keys page at 899px).
- Below 820px, touch targets are at least 44x44px. Frequently used buttons sit in the lower half of the screen.

## Elevation & Depth

Flat is the default. Shadows are only for things that really sit on top of something else: cards on the map, menus, dialogs, the open card, the card being dragged. Shadows always fall downward, are soft, and are mixed from the ink color (`rgb(20 32 43 / …)`).

## Shapes

- `.plate`: a square with corners rounded to 22% of its side and a white painted line inside. Resize with `--size`, recolor with `--day`. Meals (`.is-meal`) invert it: white face, with the border and number in the day color.
- The point is drawn with `clip-path` on `::after`. It points down only on pins and the selected tab, and right only when leading into a trip.
- Corner radius: buttons and inputs 8px, cards 12px, large panels 14px, the sheet 18px.

## Components

- **Buttons** (`.solid`, `.quiet`, `.link`): one `.solid` button per area. Deleting uses `.quiet.danger`. Links that look like buttons share the same classes.
- **Sign-in** (`SignInButton`): for pages that need an account. Includes the message shown when Google's page can't be opened.
- **Single-message pages** (`Scene`): errors, blocked access, signed out, waiting. There is always at least one way forward.
- **Itinerary stop** (`StopRow`): name, time, photo, then rating and price. The whole card is clickable. Drag it by the handle or move it from the menu.
- **Other places** (`Suggestions`): a panel on the right, toggled by a button, that takes the map's place. It never opens together with the assistant. While a card is dragged to the itinerary the whole day turns yellow, and on drop `AddOption` asks whether to pick a time automatically. On phones it is a sheet over the itinerary and uses only the add button.
- **Home chat** (`HomeChat` on the home page): one chat box first with two faint example prompts ("Đi Hà Giang 4 ngày", "Quy Nhơn cuối tuần này") that only fill the input and disappear once the conversation begins. The assistant asks only for missing fields, offers city buttons when a country is too big, and renders a road-sign summary card once complete where each row (Nơi đến, Số ngày, Ngày đi, Đi bằng, Nhịp đi, and Giờ bay when known) edits in place without network calls. The manual form is folded behind "Tự điền từng ô" ("Ẩn các ô" when open) and shares one draft with the chat and card; "Gửi ảnh lịch trình" opens the tour photo form, and dropping or pasting a picture anywhere still opens it. On phones, starting the chat hides the map and shrinks the heading so the log and sticky input have room.
- **Pins** (`TripMap`): hovering raises the pin with its photo and name, and highlights it in the list. Hovering never moves the map.
- **Map bounds** (`tripArea`): the map can only be dragged around the trip, plus about 80 km on each side. When no pin is in view, the "Về chuyến đi" (back to the trip) button appears. The camera always looks straight down, never tilted.
- **Asia map** (`CountryMap`): light land `#FBFCFC`, sea `#D3E0E6`, Việt Nam `#F6C21C`, dark labels, showing Asia (India to Japan and Bali) with road-sign city markers (fewer on phones), wide-screen direction signs ("London 9.200 km", "Paris 9.200 km"), and always-labelled Quần đảo Hoàng Sa and Quần đảo Trường Sa. Choosing a known city zooms in with a red sign.
- **Menus** and **dialogs** (`.share`): on phones, dialogs slide up from the bottom edge. Closing one returns keyboard focus to where it was.
- **Keyboard focus:** a 3px yellow outline with a dark inner edge, visible on both light and blue backgrounds.
- **Motion:** the `--settle` curve. With `prefers-reduced-motion`, go straight to the result.
- **Sound** (`lib/sound.ts`): off by default, and never the only way to announce something.

## Do's and Don'ts

### Do:
- **Do** write short Vietnamese that says what a thing does. Error messages say what happened and what to do next.
- **Do** keep trips tidy when photos, times, coordinates or ratings are missing, and say that they are missing.
- **Do** show the itinerary first and load the map after. The page still works when the map fails.
- **Do** draw icons in `components/icons.tsx`, and only when the icon means something.

### Don't:
- **Don't** use milestones, passports, compasses or paper planes.
- **Don't** use decorative gradients, frosted glass, emoji, small labels above headings, or grids of identical cards.
- **Don't** draw lines between stops on the map.
- **Don't** make up percentages, time remaining, ratings or cover photos.
- **Don't** play sounds on hover, and no background music.
