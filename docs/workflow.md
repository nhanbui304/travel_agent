# Planning workflow

How the app turns a request, or a photo of a tour schedule, into a trip on [didaydido.vercel.app](https://didaydido.vercel.app).

## One step per call

Vercel lets each API call run for at most 300 seconds, so planning is split into steps. Progress is kept in the `trip_jobs` table in Supabase.

```mermaid
sequenceDiagram
    participant W as Browser
    participant A as API
    participant D as Supabase
    W->>A: POST /api/jobs or /api/jobs/tour
    A->>D: create job
    A-->>W: job id
    loop until done or failed
        W->>A: POST /api/jobs/{id}/run
        A->>D: claim the next step
        A->>D: save the step's result
        A-->>W: current step
    end
    A->>D: save the trip
    W->>W: open /trip/{id}
```

- If the page is closed partway, opening `/new/<id>` again continues the job.
- Each step is held for 320 seconds, so two tabs don't run the same one.
- A failed step is retried a few times. If it still fails, the job stops and the free plan is refunded.

Code: `api/jobs.py`, `services/trip_jobs.py`, `workflows/trip_steps.py`.

## Planning from a city

```mermaid
flowchart LR
    research --> collect_places --> plan_itinerary --> optimize_routes --> trip[Save the trip]
```

| Step | What it does |
|---|---|
| `research` | Finds travel articles with Tavily, and the AI extracts places and tips. If the AI fails here, planning continues from the place catalogue |
| `collect_places` | In Việt Nam, starts from the saved catalogue, bundled famous sights (`data/open_places/*.famous.json.gz`), and open data to match researched names without Google. Only kinds still under 10 positioned places call SerpAPI once and save the batch for the next trip (normally 2 calls for a new town, 0 the next time). Abroad, keeps the category search plus per-name lookups |
| `plan_itinerary` | The AI picks places and arranges them by day, returning JSON in a fixed format. The app checks and fixes the draft, then resolves any off-list stops (in Việt Nam: open data first, then Google for at most 3 remaining names). Places over 15 km out stay suggestions, but where fewer good sights are near than the days need, famous ones up to 40 km out are planned too, one direction a day |
| `optimize_routes` | Gets distances and travel times from OpenRouteService, or estimates them from the distance when it isn't available |

## Planning from a tour schedule

`POST /api/jobs/tour` reads the photo or text during the first call, so the photo is never stored. Only one step follows, `stops`:

1. Find each stop in the catalogue, or on Google Maps through SerpAPI if it isn't there.
2. Switch to the place's real name and work out the routes.
3. Point out closed places and days that end too late. The tour's own times are kept.
4. Add other places in the city as suggestions.

Each stop missing from the catalogue costs one SerpAPI search.

## Editing a trip

The itinerary page sends each operation to `POST /api/trips/{id}/edit` with the version it is showing. The API always applies the operation to the latest version, so nobody overwrites anyone else. If someone else has just changed or removed the stop, the API says so and the user can look again. `services/plan_edit.py` recalculates times and routes for the day that changed.

When a place is added without a position, the app tries every slot in the day and picks the one that adds the least travel and fits the opening hours best.

The sample trip at `/demo` uses `POST /api/plan/edit`, which calculates the same way but saves nothing on the server.

## Running the whole flow in LangGraph Studio

`workflows/travel_graph.py` joins the steps above into one LangGraph graph, which is handy for looking at each step's output:

```powershell
langgraph dev
```

```json
{
  "destination": "Hà Nội",
  "num_days": 3,
  "start_date": "2027-01-15"
}
```

The graph also has two branches for finding flights and hotels (`include_flights`, `include_hotels`). The web app doesn't use them yet.

`scripts/measure_plan.py` times each step without using any SerpAPI searches.
