"""Trip storage: persists generated itineraries and supports shareable ?trip=<uuid> links."""

import copy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json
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

KEPT_VERSIONS = 20

_last_purge_date: date | None = None
_purge_lock = threading.Lock()


@dataclass
class ChatMessage:
	id: str
	role: str
	content: str
	payload: dict | None
	created_at: datetime


@dataclass
class TripRecord:
	request: TripRequest
	itinerary: Itinerary
	version: int = 1
	owner_email: str | None = None
	link_access: str = "view"  # none | view | edit
	members: dict[str, str] = field(default_factory=dict)  # email -> view | edit


@dataclass
class TripSummary:
	id: str
	destination: str
	num_days: int
	start_date: str
	created_at: str
	updated_at: str
	owner_email: str
	members: dict[str, str]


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

	def load(self, trip_id: str) -> TripRecord | None: ...

	def save(self, trip_id: str, itinerary: Itinerary, version: int) -> int | None:
		"""Save over that version and return the new number. None when someone saved first."""
		...

	def load_version(self, trip_id: str, version: int) -> Itinerary | None: ...

	def set_sharing(self, trip_id: str, link_access: str, members: dict[str, str]) -> None: ...

	def set_people(self, trip_id: str, people: int) -> None: ...

	def list_for(self, email: str) -> list[TripSummary]:
		"""Trips this person made or was invited to, newest change first. The email is in lower case."""
		...

	def delete(self, trip_id: str) -> None: ...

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
	version: int = 1
	link_access: str = "view"
	members: dict[str, str] = field(default_factory=dict)
	versions: dict[int, dict] = field(default_factory=dict)

	def replace_itinerary(self, encoded: dict, now: datetime) -> None:
		# Same as the trips_keep_version trigger in docs/database/06_sharing.sql.
		self.versions[self.version] = self.itinerary
		self.versions = {v: old for v, old in self.versions.items() if v >= self.version - KEPT_VERSIONS}
		self.version += 1
		self.itinerary = encoded
		self.updated_at = now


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
			if entry is None or entry.link_access == "none":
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
			if encoded == entry.itinerary:
				return
			if entry.source == "web":
				raise RuntimeError("This trip can only be edited in the web app")
			entry.replace_itinerary(encoded, now)

	def load(self, trip_id: str) -> TripRecord | None:
		with self._lock:
			entry = self._trips.get(trip_id.lower())
			if entry is None:
				return None
			entry.last_opened_at = self._clock()
			return TripRecord(
				request=request_from_dict(entry.request),
				itinerary=itinerary_from_dict(entry.itinerary),
				version=entry.version,
				owner_email=entry.owner_email,
				link_access=entry.link_access,
				members=dict(entry.members),
			)

	def save(self, trip_id: str, itinerary: Itinerary, version: int) -> int | None:
		encoded = itinerary_to_dict(itinerary)
		with self._lock:
			entry = self._trips.get(trip_id.lower())
			if entry is None or entry.version != version:
				return None
			entry.replace_itinerary(encoded, self._clock())
			return entry.version

	def load_version(self, trip_id: str, version: int) -> Itinerary | None:
		with self._lock:
			entry = self._trips.get(trip_id.lower())
			data = entry.versions.get(version) if entry else None
		return itinerary_from_dict(data) if data is not None else None

	def set_sharing(self, trip_id: str, link_access: str, members: dict[str, str]) -> None:
		with self._lock:
			entry = self._trips.get(trip_id.lower())
			if entry is not None:
				entry.link_access = link_access
				entry.members = dict(members)

	def set_people(self, trip_id: str, people: int) -> None:
		with self._lock:
			entry = self._trips.get(trip_id.lower())
			if entry is not None:
				entry.request = {**entry.request, "adults": people}

	def list_for(self, email: str) -> list[TripSummary]:
		with self._lock:
			mine = [
				(trip_id, entry)
				for trip_id, entry in self._trips.items()
				if entry.owner_email and (entry.owner_email == email or email in entry.members)
			]
		mine.sort(key=lambda item: item[1].updated_at, reverse=True)
		return [
			TripSummary(
				id=trip_id,
				destination=entry.request["destination"],
				num_days=entry.request["num_days"],
				start_date=entry.request["start_date"],
				created_at=entry.created_at.isoformat(),
				updated_at=entry.updated_at.isoformat(),
				owner_email=entry.owner_email,
				members=dict(entry.members),
			)
			for trip_id, entry in mine
		]

	def delete(self, trip_id: str) -> None:
		with self._lock:
			self._trips.pop(trip_id.lower(), None)
			for msg in self._messages.pop(trip_id.lower(), ()):
				self._message_index.pop(msg.id, None)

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
	"""PostgREST-backed trip store using docs/database/02_trips.sql."""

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
			params={"id": f"eq.{canonical_id}", "select": "request,itinerary,link_access"},
		)
		if response.status_code == 404:
			return None
		response.raise_for_status()
		rows = response.json()
		if not rows:
			return None
		row = rows[0]
		# This cannot tell who is asking, so it never opens a restricted trip.
		if row.get("link_access") == "none":
			return None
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

	def load(self, trip_id: str) -> TripRecord | None:
		response = self._client.get(
			"/trips",
			params={
				"id": f"eq.{trip_id}",
				"select": "request,itinerary,version,owner_email,link_access,members,last_opened_at",
			},
		)
		response.raise_for_status()
		rows = response.json()
		if not rows:
			return None
		row = rows[0]
		self._mark_opened(trip_id, row.get("last_opened_at"))
		return TripRecord(
			request=request_from_dict(row["request"]),
			itinerary=itinerary_from_dict(row["itinerary"]),
			version=row["version"],
			owner_email=row["owner_email"],
			link_access=row["link_access"],
			members={member["email"]: member["role"] for member in row["members"]},
		)

	def _mark_opened(self, trip_id: str, last: str | None) -> None:
		"""Once a day is enough to keep a trip from being purged, and saves a request."""
		now = datetime.now(timezone.utc)
		try:
			if last and now - datetime.fromisoformat(last) < timedelta(days=1):
				return
			self._client.patch(
				"/trips", params={"id": f"eq.{trip_id}"}, json={"last_opened_at": now.isoformat()}
			)
		except Exception as error:
			logger.warning("could not mark trip as opened: %s", type(error).__name__)

	def save(self, trip_id: str, itinerary: Itinerary, version: int) -> int | None:
		response = self._client.patch(
			"/trips",
			# Matches no row when someone else has saved a newer version.
			params={"id": f"eq.{trip_id}", "version": f"eq.{version}", "select": "version"},
			headers={"Prefer": "return=representation"},
			json={
				"itinerary": itinerary_to_dict(itinerary),
				"version": version + 1,
				"updated_at": datetime.now(timezone.utc).isoformat(),
			},
		)
		response.raise_for_status()
		rows = response.json()
		return rows[0]["version"] if rows else None

	def load_version(self, trip_id: str, version: int) -> Itinerary | None:
		response = self._client.get(
			"/trip_versions",
			params={"trip_id": f"eq.{trip_id}", "version": f"eq.{version}", "select": "itinerary"},
		)
		response.raise_for_status()
		rows = response.json()
		return itinerary_from_dict(rows[0]["itinerary"]) if rows else None

	def set_sharing(self, trip_id: str, link_access: str, members: dict[str, str]) -> None:
		response = self._client.patch(
			"/trips",
			params={"id": f"eq.{trip_id}"},
			json={
				"link_access": link_access,
				"members": [{"email": email, "role": role} for email, role in members.items()],
			},
		)
		response.raise_for_status()

	def set_people(self, trip_id: str, people: int) -> None:
		where = {"id": f"eq.{trip_id}"}
		response = self._client.get("/trips", params={**where, "select": "request"})
		response.raise_for_status()
		rows = response.json()
		if rows:
			# Nothing else changes a saved request, so no other change can be lost here.
			response = self._client.patch("/trips", params=where, json={"request": {**rows[0]["request"], "adults": people}})
			response.raise_for_status()

	def list_for(self, email: str) -> list[TripSummary]:
		found: dict[str, TripSummary] = {}
		member = json.dumps([{"email": email}])
		for who in ({"owner_email": f"eq.{email}"}, {"members": f"cs.{member}", "owner_email": "not.is.null"}):
			response = self._client.get(
				"/trips",
				params={
					**who,
					"select": "id,created_at,updated_at,owner_email,members,destination:request->>destination,"
					"num_days:request->num_days,start_date:request->>start_date",
					"order": "updated_at.desc",
					"limit": "200",
				},
			)
			response.raise_for_status()
			for row in response.json():
				found[row["id"]] = TripSummary(
					id=str(row["id"]),
					destination=row["destination"] or "",
					num_days=row["num_days"] or 0,
					start_date=row["start_date"] or "",
					created_at=row["created_at"],
					updated_at=row["updated_at"],
					owner_email=row["owner_email"],
					members={m["email"]: m["role"] for m in row["members"]},
				)
		return sorted(found.values(), key=lambda trip: trip.updated_at, reverse=True)

	def delete(self, trip_id: str) -> None:
		response = self._client.delete("/trips", params={"id": f"eq.{trip_id}"})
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
