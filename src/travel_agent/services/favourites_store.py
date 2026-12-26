"""Places people saved with the heart. Who saved what never leaves the server."""

import threading
from typing import Protocol

MAX_SHOWN = 500


class FavouritesStore(Protocol):
	def add(self, email: str, place_id: str) -> None: ...

	def remove(self, email: str, place_id: str) -> None: ...

	def mine(self, email: str) -> list[str]:
		"""Newest first."""
		...

	def counts(self, place_ids: list[str]) -> dict[str, int]: ...


class InMemoryFavourites:
	def __init__(self) -> None:
		self._saved: list[tuple[str, str]] = []
		self._lock = threading.Lock()

	def add(self, email: str, place_id: str) -> None:
		with self._lock:
			if (email, place_id) not in self._saved:
				self._saved.append((email, place_id))

	def remove(self, email: str, place_id: str) -> None:
		with self._lock:
			if (email, place_id) in self._saved:
				self._saved.remove((email, place_id))

	def mine(self, email: str) -> list[str]:
		with self._lock:
			return [place_id for who, place_id in reversed(self._saved) if who == email][:MAX_SHOWN]

	def counts(self, place_ids: list[str]) -> dict[str, int]:
		wanted, found = set(place_ids), {}
		with self._lock:
			for _, place_id in self._saved:
				if place_id in wanted:
					found[place_id] = found.get(place_id, 0) + 1
		return found


class SupabaseFavourites:
	"""PostgREST-backed store using docs/database/10_favourites.sql."""

	def __init__(self, url: str, key: str, timeout: float = 10.0, transport=None) -> None:
		import httpx

		headers = {"apikey": key, "Content-Type": "application/json"}
		# Legacy JWT keys also need a Bearer header; new sb_secret_ keys use apikey only.
		if key.count(".") == 2:
			headers["Authorization"] = f"Bearer {key}"
		self._client = httpx.Client(
			base_url=url.rstrip("/") + "/rest/v1", headers=headers, timeout=timeout, transport=transport
		)

	def add(self, email: str, place_id: str) -> None:
		self._client.post(
			"/favourite_places",
			params={"on_conflict": "email,place_id"},
			json={"email": email, "place_id": place_id},
			headers={"Prefer": "resolution=ignore-duplicates"},
		).raise_for_status()

	def remove(self, email: str, place_id: str) -> None:
		self._client.delete(
			"/favourite_places", params={"email": f"eq.{email}", "place_id": f"eq.{place_id}"}
		).raise_for_status()

	def mine(self, email: str) -> list[str]:
		response = self._client.get(
			"/favourite_places",
			params={"select": "place_id", "email": f"eq.{email}", "order": "created_at.desc", "limit": str(MAX_SHOWN)},
		)
		response.raise_for_status()
		return [row["place_id"] for row in response.json()]

	def counts(self, place_ids: list[str]) -> dict[str, int]:
		if not place_ids:
			return {}
		response = self._client.post("/rpc/favourite_counts", json={"p_ids": place_ids})
		response.raise_for_status()
		return {row["place_id"]: int(row["people"]) for row in response.json()}
