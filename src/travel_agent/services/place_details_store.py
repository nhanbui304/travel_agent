"""Keeps fetched place details, so each place costs SerpAPI credits only once."""

from datetime import datetime, timezone
from typing import Protocol


class PlaceDetailsStore(Protocol):
	def get(self, place_id: str) -> dict | None: ...

	def put(self, place_id: str, data: dict) -> None: ...


class InMemoryPlaceDetailsStore:
	def __init__(self) -> None:
		self._data: dict[str, dict] = {}

	def get(self, place_id: str) -> dict | None:
		return self._data.get(place_id)

	def put(self, place_id: str, data: dict) -> None:
		self._data[place_id] = data


class SupabasePlaceDetailsStore:
	"""PostgREST-backed store using docs/database/08_place_details.sql."""

	def __init__(self, url: str, key: str, timeout: float = 10.0, transport=None) -> None:
		import httpx

		headers = {"apikey": key, "Content-Type": "application/json"}
		# Legacy JWT keys also need a Bearer header; new sb_secret_ keys use apikey only.
		if key.count(".") == 2:
			headers["Authorization"] = f"Bearer {key}"
		self._client = httpx.Client(
			base_url=url.rstrip("/") + "/rest/v1", headers=headers, timeout=timeout, transport=transport
		)

	def get(self, place_id: str) -> dict | None:
		response = self._client.get("/place_details", params={"place_id": f"eq.{place_id}", "select": "data"})
		response.raise_for_status()
		rows = response.json()
		return rows[0]["data"] if rows else None

	def put(self, place_id: str, data: dict) -> None:
		response = self._client.post(
			"/place_details",
			headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
			json={
				"place_id": place_id,
				"data": data,
				"fetched_at": datetime.now(timezone.utc).isoformat(),
			},
		)
		response.raise_for_status()
