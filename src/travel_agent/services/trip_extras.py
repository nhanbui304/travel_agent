"""Bookings, other costs and packing list of a trip. Kept apart from the plan, which more people may see."""

import threading
from typing import Protocol
import uuid


class TripExtrasStore(Protocol):
	"""An item is {"id", "kind", ...its fields}. Changing or deleting tells whether it was there."""

	def read(self, trip_id: str) -> list[dict]: ...

	def add(self, trip_id: str, items: list[dict]) -> list[dict]: ...

	def replace(self, trip_id: str, item_id: str, item: dict) -> bool: ...

	def delete(self, trip_id: str, item_id: str) -> bool: ...


class InMemoryTripExtras:
	"""Process-local store for tests and local development."""

	def __init__(self) -> None:
		self._items: dict[str, dict[str, dict]] = {}
		self._lock = threading.Lock()

	def read(self, trip_id: str) -> list[dict]:
		with self._lock:
			return [{"id": key, **item} for key, item in self._items.get(trip_id, {}).items()]

	def add(self, trip_id: str, items: list[dict]) -> list[dict]:
		made = {str(uuid.uuid4()): dict(item) for item in items}
		with self._lock:
			self._items.setdefault(trip_id, {}).update(made)
		return [{"id": key, **item} for key, item in made.items()]

	def replace(self, trip_id: str, item_id: str, item: dict) -> bool:
		with self._lock:
			found = item_id in self._items.get(trip_id, {})
			if found:
				self._items[trip_id][item_id] = dict(item)
			return found

	def delete(self, trip_id: str, item_id: str) -> bool:
		with self._lock:
			return self._items.get(trip_id, {}).pop(item_id, None) is not None


class SupabaseTripExtras:
	"""PostgREST-backed store using docs/database/09_trip_extras.sql."""

	def __init__(self, url: str, key: str, timeout: float = 10.0, transport=None) -> None:
		import httpx

		headers = {"apikey": key, "Content-Type": "application/json", "Prefer": "return=representation"}
		# Legacy JWT keys also need a Bearer header; new sb_secret_ keys use apikey only.
		if key.count(".") == 2:
			headers["Authorization"] = f"Bearer {key}"
		self._client = httpx.Client(
			base_url=url.rstrip("/") + "/rest/v1", headers=headers, timeout=timeout, transport=transport
		)

	def _rows(self, method: str, params: dict, body=None) -> list[dict]:
		response = self._client.request(
			method, "/trip_extras", params={"select": "id,kind,data", **params}, json=body
		)
		response.raise_for_status()
		return [{"id": row["id"], "kind": row["kind"], **row["data"]} for row in response.json()]

	def read(self, trip_id: str) -> list[dict]:
		# Rows added together have the same time.
		return self._rows("GET", {"trip_id": f"eq.{trip_id}", "order": "created_at,id"})

	def add(self, trip_id: str, items: list[dict]) -> list[dict]:
		return self._rows("POST", {}, [{"trip_id": trip_id, **_split(item)} for item in items])

	def replace(self, trip_id: str, item_id: str, item: dict) -> bool:
		body = {**_split(item), "updated_at": "now"}
		return bool(self._rows("PATCH", {"trip_id": f"eq.{trip_id}", "id": f"eq.{item_id}"}, body))

	def delete(self, trip_id: str, item_id: str) -> bool:
		return bool(self._rows("DELETE", {"trip_id": f"eq.{trip_id}", "id": f"eq.{item_id}"}))


def _split(item: dict) -> dict:
	return {"kind": item["kind"], "data": {key: value for key, value in item.items() if key not in ("id", "kind")}}
