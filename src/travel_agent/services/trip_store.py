"""Trip storage: persists generated itineraries and supports shareable ?trip=<uuid> links."""

import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import logging
import threading
from typing import Callable, Protocol
import uuid

from travel_agent.models.itinerary import Itinerary
from travel_agent.services.trip_codec import (
	itinerary_from_dict,
	itinerary_to_dict,
	request_from_dict,
	request_to_dict,
)
from travel_agent.models.trip_request import TripRequest

logger = logging.getLogger(__name__)

_last_purge_date: date | None = None
_purge_lock = threading.Lock()


@dataclass
class ChatMessage:
	id: str
	role: str
	content: str
	payload: dict | None
	created_at: datetime


class TripStore(Protocol):
	def create(
		self,
		request: TripRequest,
		itinerary: Itinerary,
		source: str = "generated",
		owner_email: str | None = None,
	) -> str: ...

	def get(self, trip_id: str) -> tuple[TripRequest, Itinerary] | None: ...

	def update_itinerary(self, trip_id: str, itinerary: Itinerary) -> None: ...

	def purge_stale(self, days: int) -> None: ...

	def add_message(
		self,
		trip_id: str,
		role: str,
		content: str,
		payload: dict | None = None,
	) -> str: ...

	def list_messages(self, trip_id: str, limit: int = 50) -> list[ChatMessage]: ...

	def update_message_payload(self, message_id: str, payload: dict) -> None: ...


def is_valid_trip_id(value: str) -> bool:
	if not isinstance(value, str):
		return False
	try:
		parsed = uuid.UUID(value)
	except ValueError:
		return False
	return str(parsed) == value.lower()


def maybe_purge(
	store: TripStore,
	days: int,
	now: datetime | None = None,
) -> None:
	"""Purge stale trips at most once per UTC day per process; swallow errors."""
	global _last_purge_date
	current = now if now is not None else datetime.now(timezone.utc)
	today = (
		current.date()
		if current.tzinfo is None
		else current.astimezone(timezone.utc).date()
	)
	with _purge_lock:
		if _last_purge_date == today:
			return
		_last_purge_date = today
	try:
		store.purge_stale(days)
	except Exception as error:
		logger.warning("trip purge failed: %s", type(error).__name__)


@dataclass
class _StoredTrip:
	request: dict
	itinerary: dict
	source: str
	owner_email: str | None
	created_at: datetime
	updated_at: datetime
	last_opened_at: datetime


class InMemoryTripStore:
	"""Process-local trip store for tests and local development."""

	def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
		self._clock = clock or (lambda: datetime.now(timezone.utc))
		self._trips: dict[str, _StoredTrip] = {}
		self._messages: dict[str, list[ChatMessage]] = {}
		self._message_index: dict[str, ChatMessage] = {}
		self._next_message_id = 1
		self._lock = threading.Lock()

	def create(
		self,
		request: TripRequest,
		itinerary: Itinerary,
		source: str = "generated",
		owner_email: str | None = None,
	) -> str:
		trip_id = str(uuid.uuid4())
		now = self._clock()
		entry = _StoredTrip(
			request=request_to_dict(request),
			itinerary=itinerary_to_dict(itinerary),
			source=source,
			owner_email=owner_email,
			created_at=now,
			updated_at=now,
			last_opened_at=now,
		)
		with self._lock:
			self._trips[trip_id] = entry
		return trip_id

	def get(self, trip_id: str) -> tuple[TripRequest, Itinerary] | None:
		if not is_valid_trip_id(trip_id):
			return None
		key = str(uuid.UUID(trip_id))
		with self._lock:
			entry = self._trips.get(key)
			if entry is None:
				return None
			entry.last_opened_at = self._clock()
			request_data = entry.request
			itinerary_data = entry.itinerary
		return request_from_dict(request_data), itinerary_from_dict(itinerary_data)

	def update_itinerary(self, trip_id: str, itinerary: Itinerary) -> None:
		if not is_valid_trip_id(trip_id):
			return
		key = str(uuid.UUID(trip_id))
		now = self._clock()
		encoded = itinerary_to_dict(itinerary)
		with self._lock:
			entry = self._trips.get(key)
			if entry is None:
				return
			entry.itinerary = encoded
			entry.updated_at = now

	def purge_stale(self, days: int) -> None:
		cutoff = self._clock() - timedelta(days=days)
		with self._lock:
			stale = [
				trip_id
				for trip_id, entry in self._trips.items()
				if entry.last_opened_at < cutoff
			]
			for trip_id in stale:
				del self._trips[trip_id]
				for msg in self._messages.pop(trip_id, ()):
					self._message_index.pop(msg.id, None)

	def add_message(
		self,
		trip_id: str,
		role: str,
		content: str,
		payload: dict | None = None,
	) -> str:
		if not is_valid_trip_id(trip_id):
			raise ValueError(f"Invalid trip id: {trip_id!r}")
		key = str(uuid.UUID(trip_id))
		now = self._clock()
		with self._lock:
			msg_id = str(self._next_message_id)
			self._next_message_id += 1
			msg = ChatMessage(
				id=msg_id,
				role=role,
				content=content,
				payload=copy.deepcopy(payload),
				created_at=now,
			)
			self._messages.setdefault(key, []).append(msg)
			self._message_index[msg_id] = msg
			return msg_id

	def list_messages(self, trip_id: str, limit: int = 50) -> list[ChatMessage]:
		if not is_valid_trip_id(trip_id) or limit <= 0:
			return []
		key = str(uuid.UUID(trip_id))
		with self._lock:
			items = self._messages.get(key, [])[-limit:]
			return [
				ChatMessage(
					id=msg.id,
					role=msg.role,
					content=msg.content,
					payload=copy.deepcopy(msg.payload),
					created_at=msg.created_at,
				)
				for msg in items
			]

	def update_message_payload(self, message_id: str, payload: dict) -> None:
		with self._lock:
			msg = self._message_index.get(str(message_id))
			if msg is None:
				return
			msg.payload = copy.deepcopy(payload)


class SupabaseTripStore:
	"""PostgREST-backed trip store using docs/supabase_trips.sql."""

	def __init__(
		self,
		url: str,
		key: str,
		timeout: float = 10.0,
		transport=None,
	) -> None:
		import httpx

		headers = {"apikey": key, "Content-Type": "application/json"}
		# Legacy JWT keys also need a Bearer header; new sb_secret_ keys use apikey only.
		if key.count(".") == 2:
			headers["Authorization"] = f"Bearer {key}"
		client_kwargs = {
			"base_url": url.rstrip("/") + "/rest/v1",
			"headers": headers,
			"timeout": timeout,
		}
		if transport is not None:
			client_kwargs["transport"] = transport
		self._client = httpx.Client(**client_kwargs)

	def create(
		self,
		request: TripRequest,
		itinerary: Itinerary,
		source: str = "generated",
		owner_email: str | None = None,
	) -> str:
		response = self._client.post(
			"/trips",
			params={"select": "id"},
			headers={"Prefer": "return=representation"},
			json={
				"source": source,
				"owner_email": owner_email,
				"request": request_to_dict(request),
				"itinerary": itinerary_to_dict(itinerary),
			},
		)
		response.raise_for_status()
		rows = response.json()
		if not isinstance(rows, list) or not rows or not rows[0].get("id"):
			raise RuntimeError("Supabase did not return trip id")
		return str(rows[0]["id"])

	def get(self, trip_id: str) -> tuple[TripRequest, Itinerary] | None:
		if not is_valid_trip_id(trip_id):
			return None
		canonical_id = str(uuid.UUID(trip_id))
		response = self._client.get(
			"/trips",
			params={"id": f"eq.{canonical_id}", "select": "request,itinerary"},
		)
		if response.status_code == 404:
			return None
		response.raise_for_status()
		rows = response.json()
		if not rows:
			return None
		row = rows[0]
		loaded = (
			request_from_dict(row["request"]),
			itinerary_from_dict(row["itinerary"]),
		)
		try:
			self._client.patch(
				"/trips",
				params={"id": f"eq.{canonical_id}"},
				json={"last_opened_at": datetime.now(timezone.utc).isoformat()},
			)
		except Exception:
			pass
		return loaded

	def update_itinerary(self, trip_id: str, itinerary: Itinerary) -> None:
		if not is_valid_trip_id(trip_id):
			return
		canonical_id = str(uuid.UUID(trip_id))
		response = self._client.patch(
			"/trips",
			params={"id": f"eq.{canonical_id}"},
			json={
				"itinerary": itinerary_to_dict(itinerary),
				"updated_at": datetime.now(timezone.utc).isoformat(),
			},
		)
		response.raise_for_status()

	def purge_stale(self, days: int) -> None:
		response = self._client.post(
			"/rpc/purge_stale_trips",
			json={"p_days": int(days)},
		)
		response.raise_for_status()

	def add_message(
		self,
		trip_id: str,
		role: str,
		content: str,
		payload: dict | None = None,
	) -> str:
		if not is_valid_trip_id(trip_id):
			raise ValueError(f"Invalid trip id: {trip_id!r}")
		canonical_id = str(uuid.UUID(trip_id))
		response = self._client.post(
			"/trip_messages",
			params={"select": "id"},
			headers={"Prefer": "return=representation"},
			json={
				"trip_id": canonical_id,
				"role": role,
				"content": content,
				"payload": payload,
			},
		)
		response.raise_for_status()
		rows = response.json()
		if not isinstance(rows, list) or not rows or rows[0].get("id") is None:
			raise RuntimeError("Supabase did not return message id")
		return str(rows[0]["id"])

	def list_messages(self, trip_id: str, limit: int = 50) -> list[ChatMessage]:
		if not is_valid_trip_id(trip_id) or limit <= 0:
			return []
		canonical_id = str(uuid.UUID(trip_id))
		response = self._client.get(
			"/trip_messages",
			params={
				"trip_id": f"eq.{canonical_id}",
				"select": "id,role,content,payload,created_at",
				"order": "created_at.desc,id.desc",
				"limit": str(int(limit)),
			},
		)
		response.raise_for_status()
		rows = list(reversed(response.json()))
		messages: list[ChatMessage] = []
		for row in rows:
			raw_ts = row.get("created_at") or ""
			created_at = (
				datetime.fromisoformat(raw_ts)
				if isinstance(raw_ts, str) and raw_ts
				else datetime.now(timezone.utc)
			)
			messages.append(
				ChatMessage(
					id=str(row["id"]),
					role=row["role"],
					content=row["content"],
					payload=row.get("payload"),
					created_at=created_at,
				)
			)
		return messages

	def update_message_payload(self, message_id: str, payload: dict) -> None:
		response = self._client.patch(
			"/trip_messages",
			params={"id": f"eq.{message_id}"},
			json={"payload": payload},
		)
		response.raise_for_status()
