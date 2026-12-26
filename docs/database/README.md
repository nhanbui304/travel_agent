# Database

The tables and functions the app needs in Supabase. For a new project, open the SQL Editor and run the files one by one in the order of their numbers: later files change or refer to tables of earlier ones.

| File | What it sets up |
|---|---|
| [01_places.sql](01_places.sql) | The shared place catalogue |
| [02_trips.sql](02_trips.sql) | Saved trips and their messages |
| [03_chat.sql](03_chat.sql) | Buttons in messages, and which meals a place is good for |
| [04_quota.sql](04_quota.sql) | Free plans a week |
| [05_usage.sql](05_usage.sql) | Free use a day, and SerpAPI searches a month |
| [06_sharing.sql](06_sharing.sql) | Who may open or edit a trip, version numbers, undo, live updates |
| [07_jobs.sql](07_jobs.sql) | Trips being planned |
| [08_place_details.sql](08_place_details.sql) | Photos, reviews and opening hours of a place |
| [09_trip_extras.sql](09_trip_extras.sql) | Bookings, costs and packing lists |
| [10_favourites.sql](10_favourites.sql) | Places people saved |

Only the server reads and writes these tables, with the service key. Why is in the [design decisions](../design.md#the-browser-never-touches-the-database-directly).
