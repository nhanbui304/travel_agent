"""Changes the chat assistant proposes on the web: keep them with the message, apply them on a click.

They go through plan_edit, so locked stops, times and warnings work as they do for changes made by hand.
"""

import copy
from datetime import time
import uuid

from travel_agent.models.itinerary import Itinerary, ItineraryActivity
from travel_agent.services.plan_edit import EditContext, EditError, apply_edit, ensure_ids, fill_day, set_day
from travel_agent.services.trip_codec import itinerary_from_dict
from travel_agent.services.trip_editor import parse_hhmm
from travel_agent.services.trip_edits import format_op_label, place_from_dict


class AlreadyApplied(EditError):
	pass


def to_proposal(payload: dict, itinerary: Itinerary) -> dict:
	"""The payload to keep: one kind for both sorts of advice, pointing at stops by id instead of position.

	Places to choose from are kept as they are.
	"""
	if payload["type"] == "places":
		return payload
	if payload["type"] == "add_place":
		replacing = payload["action"] == "replace"
		op = {
			"op": "replace" if replacing else "add",
			"day": payload["day"],
			"index": payload["replace_index"],
			"expected_title": payload["replace_title"],
			"place": payload["place"],
			# The new place takes over the time of the old one.
			"time": "" if replacing else payload["time"],
			"price_min": payload["price_min"],
			"price_max": payload["price_max"],
		}
		payload = {"type": "edit_trip", "ops": [op], "labels": [format_op_label(op)]}
	payload = {**copy.deepcopy(payload), "status": "pending"}
	days = {day.day_number: day.activities for day in itinerary.days}
	for op in payload["ops"]:
		stops, index = days.get(op.get("day"), []), op.get("index")
		if index is not None and 0 <= index < len(stops) and stops[index].title == op.get("expected_title"):
			op["stop_id"] = stops[index].id
	return payload


def public_change(payload: dict | None) -> dict | None:
	"""What the browser needs to show a proposal."""
	if not payload or payload.get("type") != "edit_trip":
		return None
	return {
		"status": payload.get("status", "pending"),
		"items": [
			{"label": label, "stops": op.get("preview_stops") or []}
			for label, op in zip(payload.get("labels", []), payload["ops"])
		],
	}


def new_place_ids(payload: dict) -> list[str]:
	"""The places a proposal would bring into the trip."""
	found = [op["place"]["place_id"] for op in payload["ops"] if op.get("place") and op["place"]["place_id"]]
	planned = [stop for op in payload["ops"] if op.get("planned_day") for stop in op["planned_day"]["activities"]]
	return found + [stop["place_id"] for stop in planned if stop.get("place_id")]


def offered_places(payload: dict | None) -> list[dict]:
	"""The places a message lets the person choose from."""
	if not payload or payload.get("type") not in ("places", "edit_trip"):
		return []
	return payload.get("places") or []


def _stops(itinerary: Itinerary) -> list[ItineraryActivity]:
	return [stop for day in itinerary.days for stop in day.activities]


def _target(itinerary: Itinerary, op: dict) -> ItineraryActivity:
	title = op.get("expected_title") or op.get("place_name") or ""
	known = [stop for stop in _stops(itinerary) if stop.id == op.get("stop_id")]
	if not known and not op.get("stop_id"):
		# Added earlier in the same proposal, so it had no id yet.
		known = [stop for stop in _stops(itinerary) if stop.title == title and stop.day_number == op["day"]]
	if len(known) != 1:
		raise EditError(f"“{title}” không còn trong lịch.")
	return known[0]


def _slot(itinerary: Itinerary, day_number: int, start: time | None, moving: str = "") -> int:
	"""Where a stop starting then belongs among the other stops of the day."""
	day = next((day for day in itinerary.days if day.day_number == day_number), None)
	if day is None:
		raise EditError(f"Không còn ngày {day_number} trong lịch.")
	others = [stop for stop in day.activities if stop.id != moving]
	if start is None:
		return len(others)
	return max((i + 1 for i, stop in enumerate(others) if stop.start_time and stop.start_time <= start), default=0)


def apply_proposal(itinerary: Itinerary, payload: dict, message_id: str, context: EditContext) -> Itinerary:
	"""Return a changed copy. Raises EditError when a change no longer fits the trip."""
	trip = ensure_ids(copy.deepcopy(itinerary))
	# The same message always makes the same ids, so a second click cannot add a place twice.
	names = {str(uuid.uuid5(uuid.NAMESPACE_OID, f"{message_id}/{n}")): n for n in range(len(payload["ops"]))}
	new_ids = {n: name.replace("-", "")[:12] for name, n in names.items()}
	if any(stop.id.startswith(new_id) for stop in _stops(trip) for new_id in new_ids.values()):
		raise AlreadyApplied("Thay đổi này đã được áp dụng rồi.")

	def edit(**op) -> None:
		nonlocal trip
		trip = apply_edit(trip, op, context).itinerary

	for number, op in enumerate(payload["ops"]):
		kind = op["op"]
		start = parse_hhmm(op.get("time") or "")
		if kind == "arrange_trip":
			days_order = op["days"]
			current_pos = {
				stop.id: (d_idx, idx)
				for d_idx, day in enumerate(trip.days)
				for idx, stop in enumerate(day.activities)
			}
			new_pos = {
				stop_id: (d_idx, idx)
				for d_idx, ids in enumerate(days_order)
				for idx, stop_id in enumerate(ids)
			}
			if (
				[len(ids) for ids in days_order] == [len(day.activities) for day in trip.days]
				and len(new_pos) == len(current_pos)
				and set(new_pos) == set(current_pos)
			):
				for stop in _stops(trip):
					if stop.locked and new_pos[stop.id] != current_pos[stop.id]:
						raise EditError("Có điểm vừa được khóa, bạn gửi lại ảnh để mình xếp lại nhé.")
			edit(type="arrange_trip", days=days_order)
			continue
		if kind in ("replan_day", "fill_day"):
			planned = itinerary_from_dict({"days": [op["planned_day"]]}).days[0]
			for index, stop in enumerate(planned.activities):
				stop.id = f"{new_ids[number]}-{index}"
			change = set_day if kind == "replan_day" else fill_day
			trip = change(trip, op["day"], planned.title, planned.activities, context)
			continue
		if kind == "add":
			had = {stop.id for stop in _stops(trip)}
			index = _slot(trip, op["day"], start)
			clock = {"start_time": start.strftime("%H:%M")} if start else {}
			edit(type="add", day=op["day"], index=index, place=place_from_dict(op["place"]), **clock)
			stop = next(stop for stop in _stops(trip) if stop.id not in had)
			stop.id = new_ids[number]
		else:
			stop = _target(trip, op)
			if kind == "remove":
				edit(type="remove", id=stop.id)
				continue
			if kind in ("move", "retime"):
				day = op["to_day"] if kind == "move" else stop.day_number
				start = start or stop.start_time
				index = _slot(trip, day, start, stop.id)
				current = next(d for d in trip.days if stop in d.activities)
				if day != current.day_number or index != current.activities.index(stop):
					clock = {"start_time": start.strftime("%H:%M")} if start else {}
					edit(type="move", id=stop.id, day=day, index=index, **clock)
			elif kind == "replace":
				edit(type="replace", id=stop.id, place=place_from_dict(op["place"]))
			else:
				raise EditError("Thao tác này chưa được hỗ trợ.")
			if start and next(s for s in _stops(trip) if s.id == stop.id).start_time != start:
				edit(type="update", id=stop.id, start_time=start.strftime("%H:%M"))
		if kind in ("add", "replace"):
			edit(type="update", id=stop.id, price_min=op.get("price_min"), price_max=op.get("price_max"), price_guessed=True)
	return trip
