# Đi đây đi đó

A web app that plans trips in Vietnam and abroad. Enter a city, or send the photo of a tour schedule you saw on TikTok, and get a day-by-day itinerary with times, distances and a map that you can edit. The app itself is in Vietnamese; the name means "going here and there".

**Try it: [didaydido.vercel.app](https://didaydido.vercel.app)**. To look around first, open the [sample trip to Vũng Tàu](https://didaydido.vercel.app/demo). No sign-in needed.

[![Itinerary page of the sample trip to Vũng Tàu](docs/images/trip.jpg)](https://didaydido.vercel.app/demo)

## See it work

**Write one sentence, get a trip.** The wait for the plan is cut out here.

![Typing "3 days in Da Lat from next Friday, by motorbike", checking the summary and getting a day-by-day plan on a map](docs/images/plan.gif)

**Plan together.** Several people can edit one trip at the same time. Each sees who else has it open, and changes show up without reloading.

![Two phones with the same trip: An moves a stop and it moves on Bình's phone, then Bình moves another stop to day 2 and An's plan follows](docs/images/together.gif)

**Drag a suggested place into a day.** The app finds a time that fits and says how much travel it adds.

![Dragging a cafe from the panel on the right into day 1 of a trip](docs/images/add-place.gif)

**Ask the assistant for a place that is not in the list,** then add it with one click.

![Asking the assistant for a monastery and adding it to day 3](docs/images/assistant.gif)

**Send the photo of a tour schedule.** The app finds the stops and moves times that are too tight.

![A photo of a one-day schedule on the left, the plan with travel times and a map on the right](docs/images/tour-photo.jpg)

**Add the trip to Google Calendar** as a calendar of its own, or download a file for other calendars.

![The dialog that adds a trip to Google Calendar](docs/images/calendar.jpg)

**Light or dark,** by hand or following the device.

![The home page in light and in dark mode](docs/images/light-dark.jpg)

## Features

- **Plan together:** send a view-only or editable link, or invite people by email; they get a mail that leads to the trip. Everyone who can edit works on the same trip at once, changes show up right away, and two edits made at the same moment are both kept. Editing needs a Google sign-in; looking does not.
- **Plan from a city:** choose the number of days, start date, pace and transport. It usually takes 1 to 2 minutes, and you can close the page and pick up where it left off.
- **Trips abroad:** prices are in the local currency with the value in dong below. You can get around by metro, bus and on foot, with a Google Maps link for each leg. Enter your flight times to keep the first and last day light. Each trip covers one city. Type a big country such as Japan and the app offers its main cities.
- **Plan from a tour photo or text:** the app reads the stops, finds them on Google Maps, works out the routes, and points out places that are closed or days that end too late.
- **Plan it yourself:** start from an empty trip right away, add places by hand, and let the assistant suggest stops for what is still free of a day. Your own stops stay.
- **Edit by hand:** drag stops between days, change or lock times, swap a place, reorder a day to cut travel, and undo.
- **Add suggested places:** drag them from the panel on the right. The app finds a suitable time, or puts them at the end of the day.
- **Assistant:** ask it to change the itinerary, tell you about a place, or find places ("grilled chicken near the beach") that you add with one click. Nothing changes until you accept.
- **Bookings and tickets:** keep flights, trains, rooms, tables and tickets with their codes next to the plan. Only people who can edit the trip see them.
- **Find rooms and flights:** open Booking.com, Airbnb, Google Hotels, Google Flights or Traveloka with the place and dates filled in, then write down what you booked. Or look at the prices inside the app, with rooms on the trip map, and keep the one you choose.
- **Expected cost:** stops, tickets, rooms and your own lines add up to an amount per person.
- **Packing list:** starts from a list made for the destination, the weather and the way you travel. Tick things off as you pack.
- **Filter the map:** show only sights, places to eat or cafes, including those that are not in the plan yet.
- **Favourites:** save a place with a heart and it comes up again on your next trip there. Everybody sees which places in a city are loved, with a number from 3 people up and never with names.
- **Guide:** a short drive over the trip page shows new visitors what is where. It can be started again from the menu.
- **Calendar:** one click puts the trip into Google Calendar as a calendar of its own, and doing it again updates it. There is an `.ics` file for Apple Calendar and Outlook.
- **Daily weather** for the days of the trip.

### Countries

Vietnam, Singapore, Hong Kong, Macau, Thailand, Malaysia, Indonesia, the Philippines, Cambodia, Laos, Japan, South Korea, Taiwan, Australia, the United Kingdom, France, Italy, Germany, Spain, Switzerland, the United States and the UAE. Mainland China is not supported, because Google Maps has little data there. Metro and bus times are estimates from the distance; places far from the centre can take longer.

### Usage limits

Sign in with Google to plan a trip. For free, each account gets:

| What | How much |
|---|---|
| Plans made by AI | 2 a day, 5 a week (reset on Monday) |
| Questions to the assistant, day suggestions and tour schedules | 10 a day together |
| Searches for rooms and flights | 6 a day |
| Planning by hand, editing, bookings, costs, packing | No limit |

What fails because of the AI or Google doesn't count. The whole app also has a daily cap on plans and a monthly cap on Google searches; once that is reached, only places it has saved are used.

For unlimited plans and questions, enter your own [Gemini](https://aistudio.google.com/apikey) and [Tavily](https://app.tavily.com/home) keys on the [keys page](https://didaydido.vercel.app/keys). Seeing prices of rooms and flights inside the app with your own keys also needs a [SerpAPI](https://serpapi.com/manage-api-key) key. They stay in your browser and are sent with each request; the server doesn't store them.

## Workflow

![Two ways to start: enter a city and dates, or send a tour photo or text. The app finds real places, works out routes and times, and produces an itinerary with a map to edit, share or export.](docs/images/workflow.gif)

## Tech

| Part | Built with |
|---|---|
| Web (`web/`) | Next.js 16, React 19, MapLibre GL with OpenFreeMap tiles, dnd-kit |
| API (`src/travel_agent/`) | Python, FastAPI, LangGraph |
| Data and sign-in | Supabase (Postgres, Google OAuth, Realtime) |
| AI | Gemini through an OpenAI-compatible API, with a fallback model |
| Data sources | Tavily (travel articles), SerpAPI (Google Maps, Hotels and Flights), Overture Maps and OpenStreetMap (positions of places in Việt Nam, kept in the app), OpenRouteService (routes), Open-Meteo (weather), ExchangeRate-API (exchange rates) |
| Hosting | Vercel, with the web app and API on one domain |

More detail: [planning workflow](docs/workflow.md), [design decisions](docs/design.md), [database](docs/database/README.md), [design system](web/DESIGN.md).

## Credits

Place data © OpenStreetMap contributors and Overture Maps Foundation; see [its licenses](src/travel_agent/data/open_places/README.md).

This project is based on the original AI Travel Agent example from
[awesome-llm-apps](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/starter_ai_agents/ai_travel_agent).

The original project is distributed under the
[Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
This project contains substantial modifications and additional features.
