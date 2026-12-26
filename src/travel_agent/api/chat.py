"""The chat assistant of a saved trip. Everybody who may edit the trip shares one conversation."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import Field

from travel_agent.api.auth import User
from travel_agent.api.deps import (
	friendly_ai_error,
	get_extras_store,
	get_limits,
	get_own_keys,
	get_places_store,
	get_settings,
)
from travel_agent.api.jobs import BAD_IMAGE, MAX_IMAGE_BYTES
from travel_agent.api.plan import Places, Travel, edit_context, known_places, public_itinerary, too_long, TOO_LONG
from travel_agent.api.trips import CHANGED_SINCE, SAVE_ATTEMPTS, SignedIn, Store, _Body, _editable, _write
from travel_agent.config.settings import OwnKeys, Settings
from travel_agent.services.places_store import PlacesStore
from travel_agent.services.plan_edit import EditError, ensure_ids
from travel_agent.services.tour_import import sniff_image_format
from travel_agent.services.trip_extras import TripExtrasStore
from travel_agent.services.trip_store import ChatMessage, TripStore
from travel_agent.services.usage_service import DailyLimits

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/trips/{trip_id}/messages")

Limits = Annotated[DailyLimits, Depends(get_limits)]
Keys = Annotated[OwnKeys, Depends(get_own_keys)]
Extras = Annotated[TripExtrasStore, Depends(get_extras_store)]
NONE_LEFT = "Hôm nay bạn đã hỏi trợ lý hết lượt miễn phí, mai hỏi tiếp được. Tự sửa lịch thì vẫn không giới hạn."
PICTURE_DEFAULT = "Đối chiếu ảnh này với lịch của mình."
FIND_FAILED = "Chưa tra được chỗ này, thử lại sau nhé."

# A call may run for 300 seconds; the rest is for Google Maps lookups.
CHAT_BUDGET = 220.0
KEPT_MESSAGES = 50


def get_chat(
	cfg: Annotated[Settings, Depends(get_settings)],
	places: Annotated[PlacesStore, Depends(get_places_store)],
	keys: Annotated[OwnKeys, Depends(get_own_keys)],
):
	"""Returns a function, so the AI libraries load only when somebody asks something."""

	def load():
		from travel_agent.agents.llm import StructuredLLM
		from travel_agent.services.maps_search_service import MapsSearchService
		from travel_agent.services.web_chat import WebChatService

		config = cfg.with_keys(keys)
		maps = MapsSearchService(config.serpapi_api_key)
		return WebChatService(StructuredLLM(config, budget=CHAT_BUDGET), maps, places, lambda: None, config)

	return load


class Question(_Body):
	text: Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S")]
	# Suggest stops for this day, instead of working out what the text asks for.
	day: Annotated[int | None, Field(ge=1)] = None


def _public(message: ChatMessage, user: User) -> dict:
	from travel_agent.services.chat_edits import offered_places, public_change

	payload = message.payload or {}
	return {
		"id": message.id,
		"role": message.role,
		"content": message.content,
		"mine": payload.get("type") == "sender" and payload.get("email") == user.email,
		"picture": payload.get("type") == "sender" and bool(payload.get("picture")),
		"change": public_change(payload),
		"places": offered_places(payload),
	}


def _booked_stops(extras: TripExtrasStore, trip_id: str) -> set[str]:
	try:
		return {item["stop_id"] for item in extras.read(trip_id.lower()) if item.get("stop_id")}
	except Exception as error:
		logger.warning("trip extras load failed: %s", type(error).__name__)
		return set()


def _completed_card(card: dict, place) -> dict:
	from travel_agent.services.place_finder import shown_place

	kept = {key: card[key] for key in ("reason", "day") if key in card}
	if place is not None:
		return {**shown_place(place), **kept}
	return {**{key: value for key, value in card.items() if key != "unsaved"}, "missing": True}


def _for_the_ai(message: ChatMessage) -> tuple[str, str]:
	"""What was said, with the names of places that the person saw as cards."""
	from travel_agent.services.chat_edits import offered_places

	names = "; ".join(f"{n}. {place['name']}" for n, place in enumerate(offered_places(message.payload), 1))
	return message.role, f"{message.content} {names}".strip()


def _messages(store: TripStore, trip_id: str) -> list[ChatMessage]:
	try:
		return store.list_messages(trip_id.lower(), KEPT_MESSAGES)
	except Exception as error:
		logger.warning("chat load failed: %s", type(error).__name__)
		raise HTTPException(503, "Chưa tải được đoạn chat, thử lại sau.") from error


def _proposal(store: TripStore, trip_id: str, message_id: str) -> ChatMessage:
	message = next((m for m in _messages(store, trip_id) if m.id == message_id), None)
	if message is None or (message.payload or {}).get("type") != "edit_trip":
		raise HTTPException(404, "Không tìm thấy đề xuất này.")
	if message.payload.get("status") != "pending":
		raise HTTPException(409, "Đề xuất này đã được xử lý rồi.")
	return message


def _conversation(store: TripStore, trip_id: str, user: User, limits: DailyLimits, keys: OwnKeys) -> dict:
	left = {} if keys.gemini else {"left": limits.left("chat", user.email)}
	return {"messages": [_public(message, user) for message in _messages(store, trip_id)], **left}


@router.get("")
def list_messages(trip_id: str, store: Store, user: SignedIn, limits: Limits, keys: Keys) -> dict:
	_editable(store, trip_id, user)
	return _conversation(store, trip_id, user, limits, keys)


@router.post("", status_code=201)
def ask(trip_id: str, body: Question, store: Store, user: SignedIn, chat: Annotated[object, Depends(get_chat)],
	limits: Limits, keys: Keys) -> dict:
	trip = _editable(store, trip_id, user)
	history = [_for_the_ai(message) for message in _messages(store, trip_id)]
	itinerary = ensure_ids(trip.itinerary)

	if body.day is not None and all(day.day_number != body.day for day in itinerary.days):
		raise HTTPException(422, f"Không còn ngày {body.day} trong lịch.")

	from travel_agent.services.chat_edits import to_proposal
	from travel_agent.services.chat_service import ChatContext

	free = not keys.gemini
	if free and not limits.take("chat", user.email):
		raise HTTPException(429, NONE_LEFT)
	try:
		service, context = chat(), ChatContext(trip.request, itinerary, history)
		result = service.suggest_day(body.day, context) if body.day else service.answer(body.text.strip(), context)
		payload = to_proposal(result.payload, itinerary) if result.payload else None
	except Exception as error:
		if free:
			limits.give_back("chat", user.email)
		logger.warning("chat failed: %s", type(error).__name__)
		raise HTTPException(503, friendly_ai_error(error, keys)) from error
	trip_id = trip_id.lower()
	_write(store.add_message, trip_id, "user", body.text.strip(), {"type": "sender", "email": user.email})
	_write(store.add_message, trip_id, "assistant", result.reply, payload)
	return _conversation(store, trip_id, user, limits, keys)


@router.post("/{message_id}/apply")
def apply_change(trip_id: str, message_id: str, store: Store, user: SignedIn, places: Places, travel: Travel) -> dict:
	from travel_agent.services.chat_edits import apply_proposal, new_place_ids

	for _ in range(SAVE_ATTEMPTS):
		trip = _editable(store, trip_id, user)
		message = _proposal(store, trip_id, message_id)
		known = known_places(places, trip.itinerary, *new_place_ids(message.payload))
		context = edit_context(trip.request, known, travel)
		try:
			itinerary = apply_proposal(trip.itinerary, message.payload, message.id, context)
		except EditError as error:
			raise HTTPException(409, str(error)) from error
		if too_long(itinerary):
			raise HTTPException(422, TOO_LONG)
		version = _write(store.save, trip_id, itinerary, trip.version)
		if version is None:
			continue
		try:
			# Re-read right before writing so a card completed by find_place meanwhile is not reverted.
			fresh = next((m for m in store.list_messages(trip_id.lower(), KEPT_MESSAGES) if m.id == message.id), None)
			base = fresh.payload if fresh and fresh.payload else message.payload
			message.payload = {**base, "status": "applied"}
			store.update_message_payload(message.id, message.payload)
		except Exception as error:
			# The trip is saved. Clicking again is refused, because the new stops are already there.
			message.payload = {**message.payload, "status": "applied"}
			logger.warning("chat proposal was not marked: %s", type(error).__name__)
		return {"itinerary": public_itinerary(itinerary), "version": version, "message": _public(message, user)}
	raise HTTPException(409, f"{CHANGED_SINCE} Thử lại nhé.")


@router.post("/picture", status_code=201)
def ask_picture(
	trip_id: str,
	store: Store,
	extras: Extras,
	places: Places,
	travel: Travel,
	user: SignedIn,
	chat: Annotated[object, Depends(get_chat)],
	limits: Limits,
	keys: Keys,
	image: Annotated[UploadFile, File()],
	text: Annotated[str, Form(max_length=2000)] = "",
) -> dict:
	trip = _editable(store, trip_id, user)
	data = image.file.read(MAX_IMAGE_BYTES + 1)
	kind = sniff_image_format(data)
	if kind is None or len(data) > MAX_IMAGE_BYTES:
		raise HTTPException(422, BAD_IMAGE)
	picture = (data, kind)
	history = [_for_the_ai(message) for message in _messages(store, trip_id)]
	itinerary = ensure_ids(trip.itinerary)
	booked = _booked_stops(extras, trip_id)

	from travel_agent.services.chat_edits import to_proposal
	from travel_agent.services.chat_service import ChatContext
	from travel_agent.services.trip_order import arrange_trip

	def arrange():
		try:
			context = edit_context(trip.request, known_places(places, itinerary), travel)
			return arrange_trip(itinerary, context, keep=frozenset(booked))
		except Exception as error:
			logger.warning("chat picture arrange_trip failed: %s", type(error).__name__)
			return None

	free = not keys.gemini
	if free and not limits.take("chat", user.email):
		raise HTTPException(429, NONE_LEFT)
	question = text.strip()
	try:
		service, context = chat(), ChatContext(trip.request, itinerary, history)
		result = service.compare_picture(picture, question, context, booked, arrange)
		payload = to_proposal(result.payload, itinerary) if result.payload else None
	except Exception as error:
		if free:
			limits.give_back("chat", user.email)
		logger.warning("chat picture failed: %s", type(error).__name__)
		raise HTTPException(503, friendly_ai_error(error, keys)) from error
	trip_id = trip_id.lower()
	_write(
		store.add_message,
		trip_id,
		"user",
		question or PICTURE_DEFAULT,
		{"type": "sender", "email": user.email, "picture": True},
	)
	_write(store.add_message, trip_id, "assistant", result.reply, payload)
	return _conversation(store, trip_id, user, limits, keys)


@router.post("/{message_id}/places/{index}/find")
def find_place(
	trip_id: str,
	message_id: str,
	index: int,
	store: Store,
	user: SignedIn,
	chat: Annotated[object, Depends(get_chat)],
) -> dict:
	from travel_agent.services.chat_edits import offered_places
	from travel_agent.services.chat_service import ChatContext

	trip = _editable(store, trip_id, user)
	message = next((m for m in _messages(store, trip_id) if m.id == message_id), None)
	cards = offered_places(message.payload) if message else []
	if message is None or index < 0 or index >= len(cards):
		raise HTTPException(404, "Không tìm thấy địa điểm này.")
	card = cards[index]
	if not card.get("unsaved"):
		return {"message": _public(message, user)}

	try:
		service, context = chat(), ChatContext(trip.request, ensure_ids(trip.itinerary), [])
		found = service.find_card_place(card.get("name", ""), card.get("category", ""), context)
	except Exception as error:
		logger.warning("chat place find failed: %s", type(error).__name__)
		raise HTTPException(503, FIND_FAILED) from error

	updated = _completed_card(card, found)
	# Re-read right before writing so an apply/dismiss that happened meanwhile is preserved.
	fresh = next((m for m in _messages(store, trip_id) if m.id == message_id), None)
	fresh_cards = offered_places(fresh.payload) if fresh else []
	if fresh is None or index >= len(fresh_cards):
		raise HTTPException(404, "Không tìm thấy địa điểm này.")
	places = list(fresh_cards)
	places[index] = updated
	fresh.payload = {**fresh.payload, "places": places}
	_write(store.update_message_payload, fresh.id, fresh.payload)
	return {"message": _public(fresh, user)}


@router.post("/{message_id}/dismiss")
def dismiss_change(trip_id: str, message_id: str, store: Store, user: SignedIn) -> dict:
	_editable(store, trip_id, user)
	message = _proposal(store, trip_id, message_id)
	message.payload = {**message.payload, "status": "dismissed"}
	_write(store.update_message_payload, message.id, message.payload)
	return {"message": _public(message, user)}
