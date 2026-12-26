"""Places catalog store: keeps Google Maps places fresh and tracks cross-source mentions."""

from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import threading
from typing import Callable, Protocol

from travel_agent.models.place import Place, merge_meals, normalize_name

# Places seldom move or close, and looking them up again costs SerpAPI credits.
MAX_AGE_DAYS = 180


class PlacesStore(Protocol):
	def fresh_places(
		self, city: str, category: str, max_age_days: int = MAX_AGE_DAYS
	) -> list[Place]: ...

	def upsert(self, places: list[Place]) -> None:
		"""Those without a place_id are left out, as there is nothing to keep them under."""

	def get_many(self, place_ids: list[str]) -> dict[str, Place]: ...

	def search(self, city: str, query: str, limit: int = 8) -> list[Place]: ...

	def popular(self, city: str, limit: int) -> list[Place]:
		"""The most reviewed places of a city, whatever their kind and age."""
		...

	def add_mentions(
		self, place_ids: list[str], source: str, source_url: str | None = None
	) -> None: ...


@dataclass
class _StoredPlace:
	place: Place
	city_norm: str
	refreshed_at: datetime


class InMemoryPlacesStore:
	"""Process-local places store for tests and local development."""

	def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
		self._clock = clock or (lambda: datetime.now(timezone.utc))
		self._places: dict[str, _StoredPlace] = {}
		self._mentions: set[tuple[str, str, str]] = set()
		self._lock = threading.Lock()

	def fresh_places(
		self, city: str, category: str, max_age_days: int = MAX_AGE_DAYS
	) -> list[Place]:
		city_norm = normalize_name(city)
		cutoff = self._clock() - timedelta(days=max_age_days)
		with self._lock:
			matching = [
				entry
				for entry in self._places.values()
				if entry.city_norm == city_norm
				and entry.place.category == category
				and entry.refreshed_at >= cutoff
			]
			matching.sort(key=lambda entry: entry.refreshed_at, reverse=True)
			counts = Counter(pid for pid, _, _ in self._mentions)
			return [
				replace(entry.place, mentions=counts.get(entry.place.place_id, 0))
				for entry in matching
			]

	def upsert(self, places: list[Place]) -> None:
		places = [place for place in places if place.place_id]
		if not places:
			return
		now = self._clock()
		with self._lock:
			for place in places:
				existing = self._places.get(place.place_id)
				if existing is not None:
					old = existing.place
					merged = Place(
						place_id=place.place_id,
						name=place.name or old.name,
						category=old.category,
						city=place.city or old.city,
						lat=place.lat if place.lat is not None else old.lat,
						lon=place.lon if place.lon is not None else old.lon,
						address=place.address or old.address,
						rating=place.rating if place.rating is not None else old.rating,
						reviews=place.reviews if place.reviews is not None else old.reviews,
						price=place.price if place.price is not None else old.price,
						hours=place.hours if place.hours is not None else old.hours,
						thumbnail=(
							place.thumbnail if place.thumbnail is not None else old.thumbnail
						),
						meals=merge_meals(old.meals, place.meals),
					)
					self._places[place.place_id] = _StoredPlace(
						place=merged,
						city_norm=normalize_name(merged.city),
						refreshed_at=now,
					)
				else:
					self._places[place.place_id] = _StoredPlace(
						place=replace(place, meals=merge_meals(place.meals)),
						city_norm=normalize_name(place.city),
						refreshed_at=now,
					)

	def add_mentions(
		self, place_ids: list[str], source: str, source_url: str | None = None
	) -> None:
		place_ids = [place_id for place_id in place_ids if place_id]
		if not place_ids:
			return
		url = source_url or ""
		with self._lock:
			for place_id in place_ids:
				self._mentions.add((place_id, source, url))

	def get_many(self, place_ids: list[str]) -> dict[str, Place]:
		with self._lock:
			return {
				place_id: replace(self._places[place_id].place)
				for place_id in place_ids
				if place_id in self._places
			}

	def search(self, city: str, query: str, limit: int = 8) -> list[Place]:
		city_norm, wanted = normalize_name(city), normalize_name(query)
		if not wanted:
			return []
		with self._lock:
			found = [
				entry.place
				for entry in self._places.values()
				if entry.city_norm == city_norm and wanted in normalize_name(entry.place.name)
			]
		return sorted(found, key=lambda place: place.reviews or 0, reverse=True)[:limit]

	def popular(self, city: str, limit: int) -> list[Place]:
		city_norm = normalize_name(city)
		with self._lock:
			found = [replace(entry.place) for entry in self._places.values() if entry.city_norm == city_norm]
		return sorted(found, key=lambda place: place.reviews or 0, reverse=True)[:limit]


class SupabasePlacesStore:
	"""PostgREST-backed places catalog using docs/database/01_places.sql."""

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

	def fresh_places(
		self, city: str, category: str, max_age_days: int = MAX_AGE_DAYS
	) -> list[Place]:
		city_norm = normalize_name(city)
		cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).isoformat()
		response = self._client.get(
			"/places",
			params={
				"select": "place_id,name,category,lat,lon,address,rating,reviews,price,hours,thumbnail,meals,refreshed_at",
				"city_norm": f"eq.{city_norm}",
				"category": f"eq.{category}",
				"refreshed_at": f"gte.{cutoff}",
				"order": "refreshed_at.desc",
			},
		)
		response.raise_for_status()
		rows = response.json()
		if not rows:
			return []

		place_ids = [row["place_id"] for row in rows if row.get("place_id")]
		counts = self._mention_counts(place_ids)
		places: list[Place] = []
		for row in rows:
			lat = row.get("lat")
			lon = row.get("lon")
			if lat is None or lon is None:
				continue
			places.append(
				Place(
					place_id=row["place_id"],
					name=row["name"],
					category=row["category"],
					city=city,
					lat=float(lat),
					lon=float(lon),
					address=row.get("address") or "",
					rating=float(row["rating"]) if row.get("rating") is not None else None,
					reviews=int(row["reviews"]) if row.get("reviews") is not None else None,
					price=row.get("price"),
					hours=row.get("hours"),
					thumbnail=row.get("thumbnail"),
					mentions=counts.get(row["place_id"], 0),
					meals=merge_meals(row.get("meals") or ()),
				)
			)
		return places

	def _mention_counts(self, place_ids: list[str]) -> dict[str, int]:
		if not place_ids:
			return {}
		response = self._client.post(
			"/rpc/place_mention_counts",
			json={"p_ids": place_ids},
		)
		response.raise_for_status()
		return {
			row["place_id"]: int(row["mentions"])
			for row in response.json()
			if row.get("place_id") is not None
		}

	def upsert(self, places: list[Place]) -> None:
		places = [place for place in places if place.place_id]
		if not places:
			return
		now_iso = datetime.now(timezone.utc).isoformat()
		# Deduplicate by place_id so ON CONFLICT DO UPDATE does not see duplicate keys in one batch.
		deduped: dict[str, Place] = {}
		for place in places:
			existing = deduped.get(place.place_id)
			if existing is None:
				deduped[place.place_id] = replace(place, meals=merge_meals(place.meals))
			else:
				deduped[place.place_id] = replace(
					place,
					meals=merge_meals(existing.meals, place.meals),
				)
		rows = [
			{
				"place_id": place.place_id,
				"name": place.name,
				"name_norm": normalize_name(place.name),
				"city_norm": normalize_name(place.city),
				"category": place.category,
				"lat": place.lat,
				"lon": place.lon,
				"address": place.address,
				"rating": place.rating,
				"reviews": place.reviews,
				"price": place.price,
				"hours": place.hours,
				"thumbnail": place.thumbnail,
				"meals": merge_meals(place.meals),
				"refreshed_at": now_iso,
			}
			for place in deduped.values()
		]
		response = self._client.post("/rpc/upsert_places", json={"p_rows": rows})
		response.raise_for_status()

	def add_mentions(
		self, place_ids: list[str], source: str, source_url: str | None = None
	) -> None:
		unique_ids = list(dict.fromkeys(place_id for place_id in place_ids if place_id))
		if not unique_ids:
			return
		url = source_url or ""
		rows = [
			{"place_id": place_id, "source": source, "source_url": url}
			for place_id in unique_ids
		]
		response = self._client.post(
			"/place_mentions",
			params={"on_conflict": "place_id,source,source_url"},
			json=rows,
			headers={"Prefer": "resolution=ignore-duplicates"},
		)
		response.raise_for_status()

	def get_many(self, place_ids: list[str]) -> dict[str, Place]:
		# Quoted, so an id cannot add conditions of its own to the filter.
		wanted = [pid for pid in dict.fromkeys(place_ids) if pid and '"' not in pid and "\\" not in pid]
		if not wanted:
			return {}
		rows = self._select({"place_id": "in.(" + ",".join(f'"{pid}"' for pid in wanted) + ")"})
		return {place.place_id: place for place in rows}

	def search(self, city: str, query: str, limit: int = 8) -> list[Place]:
		# normalize_name leaves only letters, digits and spaces, so no wildcard gets through.
		wanted = normalize_name(query)
		if not wanted:
			return []
		return self._select({
			"city_norm": f"eq.{normalize_name(city)}",
			"name_norm": f"ilike.*{wanted}*",
			"order": "reviews.desc.nullslast",
			"limit": str(limit),
		})

	def popular(self, city: str, limit: int) -> list[Place]:
		return self._select({
			"city_norm": f"eq.{normalize_name(city)}",
			"order": "reviews.desc.nullslast",
			"limit": str(limit),
		})

	def _select(self, filters: dict[str, str]) -> list[Place]:
		response = self._client.get(
			"/places",
			params={
				"select": "place_id,name,category,city_norm,lat,lon,address,rating,reviews,price,hours,thumbnail",
				"lat": "not.is.null",
				"lon": "not.is.null",
				**filters,
			},
		)
		response.raise_for_status()
		return [
			Place(
				place_id=row["place_id"],
				name=row["name"],
				category=row["category"],
				city=row["city_norm"],
				lat=float(row["lat"]),
				lon=float(row["lon"]),
				address=row.get("address") or "",
				rating=row.get("rating"),
				reviews=row.get("reviews"),
				price=row.get("price"),
				hours=row.get("hours"),
				thumbnail=row.get("thumbnail"),
			)
			for row in response.json()
		]
