"""Trips being made: which step is next and what the earlier steps found."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import logging
import threading
from typing import Callable, Protocol
import uuid

logger = logging.getLogger(__name__)

DONE, FAILED = "done", "failed"
# Longer than the 300 seconds a call may run on Vercel, so a job is never worked on twice at once.
LEASE = timedelta(seconds=320)
KEPT = timedelta(days=7)


@dataclass(frozen=True)
class TripJob:
	id: str
	owner_email: str
	step: str
	state: dict
	claims: int = 0
	tries: int = 0
	busy_until: datetime | None = None


class JobStore(Protocol):
	def create(self, owner_email: str, step: str, state: dict) -> str: ...

	def get(self, job_id: str) -> TripJob | None: ...

	def claim(self, job: TripJob) -> TripJob | None:
		"""Start working on the current step. None while another call is working on it."""
		...

	def finish(self, job: TripJob, step: str, state: dict) -> bool:
		"""Stop working and save. False when a newer call took over in the meantime."""
		...

	def unfinished(self, owner_email: str) -> list[TripJob]: ...


def _is_busy(job: TripJob, now: datetime) -> bool:
	return job.busy_until is not None and job.busy_until > now


class InMemoryJobStore:
	"""Process-local store for tests and local development."""

	def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
		self._clock = clock or (lambda: datetime.now(timezone.utc))
		self._jobs: dict[str, TripJob] = {}
		self._lock = threading.Lock()

	def create(self, owner_email: str, step: str, state: dict) -> str:
		job = TripJob(str(uuid.uuid4()), owner_email, step, state)
		with self._lock:
			self._jobs[job.id] = job
		return job.id

	def get(self, job_id: str) -> TripJob | None:
		return self._jobs.get(job_id)

	def claim(self, job: TripJob) -> TripJob | None:
		now = self._clock()
		with self._lock:
			if _is_busy(job, now) or self._jobs[job.id].claims != job.claims:
				return None
			taken = replace(job, claims=job.claims + 1, tries=job.tries + 1, busy_until=now + LEASE)
			self._jobs[job.id] = taken
			return taken

	def finish(self, job: TripJob, step: str, state: dict) -> bool:
		with self._lock:
			if self._jobs[job.id].claims != job.claims:
				return False
			tries = job.tries if step == job.step else 0
			self._jobs[job.id] = replace(job, step=step, state=state, tries=tries, busy_until=None)
			return True

	def unfinished(self, owner_email: str) -> list[TripJob]:
		return [j for j in self._jobs.values() if j.owner_email == owner_email and j.step not in (DONE, FAILED)]


class SupabaseJobStore:
	"""Uses the table in docs/database/07_jobs.sql."""

	def __init__(self, url: str, key: str, timeout: float = 10.0, transport=None) -> None:
		import httpx

		headers = {"apikey": key, "Content-Type": "application/json", "Prefer": "return=representation"}
		# Legacy JWT keys also need a Bearer header; new sb_secret_ keys use apikey only.
		if key.count(".") == 2:
			headers["Authorization"] = f"Bearer {key}"
		self._client = httpx.Client(
			base_url=url.rstrip("/") + "/rest/v1", headers=headers, timeout=timeout, transport=transport
		)

	def _rows(self, method: str, params: dict, body: dict | None = None) -> list[TripJob]:
		response = self._client.request(method, "/trip_jobs", params=params, json=body)
		response.raise_for_status()
		return [
			TripJob(
				id=str(row["id"]),
				owner_email=row["owner_email"],
				step=row["step"],
				state=row["state"],
				claims=row["claims"],
				tries=row["tries"],
				busy_until=datetime.fromisoformat(row["busy_until"]) if row["busy_until"] else None,
			)
			for row in response.json()
		]

	def create(self, owner_email: str, step: str, state: dict) -> str:
		job = self._rows("POST", {}, {"owner_email": owner_email, "step": step, "state": state})[0]
		try:
			cutoff = datetime.now(timezone.utc) - KEPT
			self._client.delete(
				"/trip_jobs",
				params={"created_at": f"lt.{cutoff.isoformat()}"},
				headers={"Prefer": "return=minimal"},
			)
		except Exception as error:
			logger.warning("old jobs were not removed: %s", type(error).__name__)
		return job.id

	def get(self, job_id: str) -> TripJob | None:
		return next(iter(self._rows("GET", {"id": f"eq.{job_id}"})), None)

	def claim(self, job: TripJob) -> TripJob | None:
		now = datetime.now(timezone.utc)
		if _is_busy(job, now):
			return None
		rows = self._rows(
			"PATCH",
			# Matches no row when another call claimed the job first.
			{"id": f"eq.{job.id}", "claims": f"eq.{job.claims}"},
			{"claims": job.claims + 1, "tries": job.tries + 1, "busy_until": (now + LEASE).isoformat()},
		)
		return next(iter(rows), None)

	def finish(self, job: TripJob, step: str, state: dict) -> bool:
		tries = job.tries if step == job.step else 0
		rows = self._rows(
			"PATCH",
			{"id": f"eq.{job.id}", "claims": f"eq.{job.claims}"},
			{"step": step, "state": state, "tries": tries, "busy_until": None},
		)
		return bool(rows)

	def unfinished(self, owner_email: str) -> list[TripJob]:
		return self._rows(
			"GET",
			{
				"owner_email": f"eq.{owner_email}",
				"step": f"not.in.({DONE},{FAILED})",
				"order": "created_at.desc",
				"limit": "20",
			},
		)
