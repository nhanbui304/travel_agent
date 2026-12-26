# Open places

Names, kinds and positions of places in 92 towns of Việt Nam, made by `scripts/open_places.py` from release 2026-12-16.0 of [Overture Maps](https://overturemaps.org). Each row is name, kind, latitude, longitude, address.

- `*.overture.json.gz`: places from Overture Maps Foundation, under [CDLA-Permissive-2.0](https://cdla.dev/permissive-2-0/). Some come from Foursquare under Apache-2.0.
- `*.stays.json.gz`: hotels, homestays and the like, made by `scripts/open_stays.py` from the same places. Each row is name, kind, latitude, longitude, address, phone. Nearly all come from Meta, the others mostly from Microsoft and from AllThePlaces (CC0).
- `*.osm.json.gz`: © OpenStreetMap contributors and Overture Maps Foundation, under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). A copy that you change and share stays under that license.
- `*.famous.json.gz`: well-known sights of each town in order of fame, made by `scripts/famous_sights.py` with positions resolved from the open data above and OpenStreetMap Nominatim (ODbL), and a few from Wikidata (CC0).
