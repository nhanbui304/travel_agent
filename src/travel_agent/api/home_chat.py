"""The chat on the home page. It is open to visitors, so it keeps nothing and has its own limits."""

from dataclasses import replace
from datetime import date, datetime
import hashlib
import hmac
from ipaddress import ip_address, ip_network
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from travel_agent.api.auth import User
from travel_agent.api.deps import friendly_ai_error, get_limits, get_own_keys, get_settings, optional_user
from travel_agent.config.settings import OwnKeys, Settings
from travel_agent.services.destinations import resolve_destination
from travel_agent.services.quota_service import VN_TZ
from travel_agent.services.trip_draft import READ_SECONDS, DraftAnswer, TripDraft, answer_for, read_message
from travel_agent.services.usage_service import DailyLimits, Kind

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

BUDGET = 50.0
VISITOR_LIMIT = "Hôm nay bạn đã nhắn hết lượt dùng thử. Bạn đăng nhập để nhắn tiếp, hoặc điền từng ô bên dưới nhé."
ALL_VISITORS_LIMIT = "Hôm nay lượt dùng thử chung đã hết. Bạn đăng nhập để nhắn tiếp, hoặc điền từng ô bên dưới nhé."
USER_LIMIT = "Hôm nay bạn đã nhắn hết lượt miễn phí. Bạn vẫn lập chuyến được bằng cách điền từng ô bên dưới."
NOT_NOW = "Lúc này chưa nhắn được. Bạn điền từng ô bên dưới, hoặc thử lại sau nhé."
EVERYBODY = "all"


class Message(BaseModel):
	model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

	# Empty after something was chosen with a button: then only the next question is needed.
	text: Annotated[str, Field(max_length=500)] = ""
	draft: TripDraft = TripDraft()


def get_reader(cfg: Annotated[Settings, Depends(get_settings)], keys: Annotated[OwnKeys, Depends(get_own_keys)]):
	"""Returns a function, so the AI libraries load only when there is something to read."""

	def load():
		from travel_agent.agents.llm import StructuredLLM

		# The second model can take minutes, and the form is right there.
		return StructuredLLM(replace(cfg.with_keys(keys), llm_fallback_model=""), budget=BUDGET)

	return load


def _visitor(request: Request, secret: str, today: date) -> str:
	"""Tells the visitors of one day apart, without keeping their address."""
	# Vercel sets this header itself, so a visitor cannot choose it.
	address = request.headers.get("x-real-ip", "").strip() or (request.client.host if request.client else "")
	try:
		found = ip_address(address)
		if found.version == 6:
			# An IPv4 address in disguise, or one home, which has a whole /64 to pick addresses from.
			address = str(found.ipv4_mapped or ip_network(f"{address}/64", strict=False))
	except ValueError:
		pass
	return hmac.new(secret.encode(), f"{today} {address}".encode(), hashlib.sha256).hexdigest()[:32]


def _take(limits: DailyLimits, user: User | None, visitor: str) -> list[tuple[Kind, str]]:
	"""Counts this message. Returns what to give back when it could not be answered."""
	if user:
		if not limits.take("draft", user.email):
			raise HTTPException(429, USER_LIMIT)
		return [("draft", user.email)]
	try:
		if not limits.take("visitor", visitor, must_count=True):
			raise HTTPException(429, VISITOR_LIMIT)
		if not limits.take("visitors", EVERYBODY, must_count=True):
			limits.give_back("visitor", visitor)
			raise HTTPException(429, ALL_VISITORS_LIMIT)
	except HTTPException:
		raise
	except Exception as error:
		raise HTTPException(503, NOT_NOW) from error
	return [("visitor", visitor), ("visitors", EVERYBODY)]


def _public(answer: DraftAnswer) -> dict:
	cities = {"country": answer.country, "choose": list(answer.choose)} if answer.choose else None
	return {
		"draft": answer.draft.model_dump(mode="json"),
		"reply": answer.reply,
		"complete": answer.complete,
		"cities": cities,
	}


@router.post("/trip-draft")
def read_draft(
	body: Message,
	request: Request,
	cfg: Annotated[Settings, Depends(get_settings)],
	user: Annotated[User | None, Depends(optional_user)],
	limits: Annotated[DailyLimits, Depends(get_limits)],
	keys: Annotated[OwnKeys, Depends(get_own_keys)],
	reader: Annotated[object, Depends(get_reader)],
) -> dict:
	today = datetime.now(VN_TZ).date()
	if not body.text:
		return _public(answer_for(body.draft, today))
	taken = [] if keys.gemini else _take(limits, user, _visitor(request, cfg.supabase_key, today))
	try:
		llm = reader()
		return _public(
			read_message(
				body.text, body.draft, llm, lambda place: resolve_destination(place, llm, deadline=READ_SECONDS), today
			)
		)
	except Exception as error:
		for kind, who in taken:
			limits.give_back(kind, who)
		logger.warning("trip draft failed: %s", type(error).__name__)
		raise HTTPException(503, friendly_ai_error(error, keys)) from error
