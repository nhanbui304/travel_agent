# Design decisions

Why the main choices were made. How each step runs is in [workflow.md](workflow.md), and the interface is covered in [web/DESIGN.md](../web/DESIGN.md).

## Next.js and FastAPI on one domain

The app started out in Streamlit, which reruns the whole page after every action. That got in the way of drag and drop, the map and several people editing at once. The current version moves the interface to Next.js and keeps the planning code in Python behind FastAPI.

Vercel runs both from one repo ([vercel.json](../vercel.json)). The web app calls `/api/...` on its own domain, so no CORS setup is needed.

## The browser never touches the database directly

The Supabase tables use row level security, and only the server can read and write them, with `SUPABASE_SERVICE_KEY`. The browser uses Supabase only to sign in and to hear that a trip has changed. Trip content always goes through the API, which checks view and edit rights.

## Planning as several short calls

Planning a trip can take longer than Vercel's 300-second limit. Instead of adding a separate queue, the browser calls one step at a time and Supabase keeps the progress. The trade-off is that planning only moves forward while a page is open.

## Version numbers instead of locks

Each trip has a version number. The page sends only the operation. The API applies it to the latest version and saves if the version number hasn't changed; if it has, the API tries again. This is simpler than Google Docs style concurrent editing, and enough for a group of friends working on one itinerary.

## The AI returns structured data, and code checks it

The AI returns JSON that follows a Pydantic model. Coordinates, ratings and opening hours come from the place catalogue, never from the AI. Code works out times and distances, so editing by hand and editing through the assistant give the same result.

The assistant only proposes changes. The itinerary changes when the user accepts.

## A shared place catalogue

SerpAPI has a monthly quota, so every place found is saved to Supabase and reused for everyone. Photos and reviews are also fetched only once per place. Fetching new ones is off by default (`LIVE_PLACE_DETAILS`), so many places have a star rating but no written reviews. The app says so and links to Google Maps.

## Personal keys are not stored on the server

Keys that users enter stay in their browser and are sent with each request. The AI provider's address is fixed, so nobody can make the server send requests elsewhere.

## A sample trip without an account

`/demo` uses bundled data and never calls the AI or SerpAPI. Edits stay in the browser.

## Code layout

- `web/app`, `web/components`, `web/lib`: pages, interface components, and logic that doesn't depend on the interface.
- `api/`: receives requests, checks sign-in and permissions.
- `workflows/`: the planning steps.
- `services/`: search, places, routes, itinerary editing, storage.
- `models/`, `prompts/`: data types and AI prompts.

## Current limits

- Plans trips in Vietnam only, one city per trip.
- No flight or hotel search on the web yet.
- Old trips are not deleted automatically.
- Weather uses Open-Meteo's free tier, which is for non-commercial use only.
