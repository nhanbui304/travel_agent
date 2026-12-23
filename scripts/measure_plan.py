"""Time how long planning a trip takes, step by step, without spending SerpAPI credits.

Google Maps is replaced by a stand-in that finds nothing, so places come from the saved
catalog and the app's open data only. Nothing is saved. It does use the Tavily, LLM and routing keys.

	python scripts/measure_plan.py --destination "Vũng Tàu" --days 3
"""

import argparse
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from travel_agent.config.settings import Settings
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.places_store import SupabasePlacesStore
from travel_agent.workflows import travel_graph
from travel_agent.workflows.travel_workflow import TravelWorkflow


class OfflineMaps(MapsSearchService):
	def search_places(self, *args, **kwargs) -> list:
		return []


class ReadOnlyPlaces:
	def __init__(self, store: SupabasePlacesStore) -> None:
		self.fresh_places = store.fresh_places

	def upsert(self, places) -> None:
		pass

	def add_mentions(self, *args, **kwargs) -> None:
		pass


def main() -> None:
	parser = argparse.ArgumentParser()
	parser.add_argument("--destination", default="Vũng Tàu")
	parser.add_argument("--days", type=int, default=3)
	args = parser.parse_args()
	sys.stdout.reconfigure(encoding="utf-8")

	cfg = Settings.load()
	travel_graph.MapsSearchService = OfflineMaps
	cfg = replace(
		cfg,
		tavily_api_key=cfg.trial_tavily_api_key,
		llm_api_key=cfg.trial_llm_api_key,
		llm_model=cfg.trial_llm_model,
		llm_base_url=cfg.trial_llm_base_url,
		# Not a real key: it only keeps the catalog step switched on.
		serpapi_api_key="offline",
		trial_serpapi_api_key="",
	)
	places = ReadOnlyPlaces(SupabasePlacesStore(cfg.supabase_url, cfg.supabase_key))
	started = last = time.perf_counter()

	def on_step(name: str) -> None:
		nonlocal last
		now = time.perf_counter()
		print(f"  {name}: {now - last:.1f}s", flush=True)
		last = now

	print(f"{args.destination}, {args.days} ngày", flush=True)
	itinerary = TravelWorkflow(cfg, places_store=places).generate(
		args.destination, args.days, date.today() + timedelta(days=14), False, False, "", 2, on_step=on_step
	)
	stops = [stop for day in itinerary.days for stop in day.activities]
	placed = sum(stop.lat is not None for stop in stops)
	print(f"  tổng: {time.perf_counter() - started:.1f}s, {len(stops)} điểm, {placed} có vị trí, ghi chú: {itinerary.notices}")


if __name__ == "__main__":
	main()
