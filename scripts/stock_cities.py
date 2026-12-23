"""Fills the store with rated places of the towns in open_places.py, so that planning there needs no SerpAPI searches.

Without --run it only says how many searches it would take, which is free:
	python scripts/stock_cities.py
	python scripts/stock_cities.py --run "Sa Pa" "Phú Quốc"

A town takes up to 3 searches of the SerpAPI credits, and none for the kinds of places it already has enough of.
They also count for the app's own monthly limit.
"""

import argparse
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).parents[1] / "src"), str(Path(__file__).parent)]

from open_places import TOWNS  # noqa: E402

from travel_agent.api.deps import get_places_store  # noqa: E402
from travel_agent.config.settings import Settings  # noqa: E402
from travel_agent.services.maps_search_service import MapsSearchService  # noqa: E402
from travel_agent.services.place_search import _MIN_FRESH_PLACES, CATALOG_CATEGORIES, stock_catalog  # noqa: E402


def main() -> None:
	parser = argparse.ArgumentParser()
	parser.add_argument("towns", nargs="*", help="all of them when none is named")
	parser.add_argument("--run", action="store_true", help="really search, which uses SerpAPI credits")
	args = parser.parse_args()
	if unknown := set(args.towns) - set(TOWNS):
		parser.error(f"not in open_places.py: {', '.join(sorted(unknown))}")

	store = get_places_store()
	maps = MapsSearchService(Settings.load().serpapi_api_key)
	total = 0
	for town in args.towns or TOWNS:
		missing = [kind for kind in CATALOG_CATEGORIES if len(store.fresh_places(town, kind)) < _MIN_FRESH_PLACES]
		total += len(missing)
		if not missing:
			print(f"{town}: enough")
		elif args.run:
			print(f"{town}: {len(stock_catalog(store, maps, town))} places", flush=True)
		else:
			print(f"{town}: {len(missing)} searches")
	print(f"{total} searches {'used' if args.run else 'needed'}")


if __name__ == "__main__":
	main()
