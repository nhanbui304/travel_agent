"""Tell people whether the keys they typed work. The keys are used once here and never kept."""

from concurrent.futures import ThreadPoolExecutor
import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from travel_agent.api.auth import User
from travel_agent.api.deps import get_own_keys, require_user
from travel_agent.config.settings import OwnKeys

logger = logging.getLogger(__name__)
# httpx writes whole addresses to the log at INFO, and SerpAPI only takes its key in the address.
logging.getLogger("httpx").setLevel(logging.WARNING)
router = APIRouter(prefix="/api/keys")


def _try(name: str, key: str) -> str:
	import httpx

	# None of these uses up free calls.
	url, headers, params = {
		"gemini": ("https://generativelanguage.googleapis.com/v1beta/models", {"x-goog-api-key": key}, {"pageSize": 1}),
		"tavily": ("https://api.tavily.com/usage", {"Authorization": f"Bearer {key}"}, {}),
		"serpapi": ("https://serpapi.com/account", {}, {"api_key": key}),
	}[name]
	try:
		status = httpx.get(url, headers=headers, params=params, timeout=15).status_code
	except httpx.HTTPError as error:
		logger.warning("key check failed: %s", type(error).__name__)
		return "unknown"
	if status == 200:
		return "ok"
	return "wrong" if status in (400, 401, 403) else "unknown"


def get_key_checker():
	return _try


@router.post("/check")
def check_keys(
	keys: Annotated[OwnKeys, Depends(get_own_keys)],
	check: Annotated[object, Depends(get_key_checker)],
	_user: Annotated[User, Depends(require_user)],
) -> dict:
	given = {name: key for name in ("gemini", "tavily", "serpapi") if (key := getattr(keys, name))}
	with ThreadPoolExecutor(max_workers=3) as pool:
		return dict(zip(given, pool.map(check, given, given.values())))
