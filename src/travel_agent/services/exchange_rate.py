"""What one unit of a currency is worth in VND. Rates by https://www.exchangerate-api.com."""

from datetime import datetime, timezone
import logging
import math
import time

import httpx

logger = logging.getLogger(__name__)

# Asked in the other currency: with VND as the base, its rates are rounded to almost nothing.
_URL = "https://open.er-api.com/v6/latest/{currency}"
_KEPT_SECONDS = 12 * 3600
_cache: dict[str, tuple[float, tuple[float, str]]] = {}


def clear_cache() -> None:
	_cache.clear()


def rate_to_vnd(currency: str) -> tuple[float, str] | None:
	"""(rate, YYYY-MM-DD of the rate), or None for VND itself and when the rate is not known."""
	if currency == "VND":
		return None
	kept = _cache.get(currency)
	if kept and time.monotonic() - kept[0] < _KEPT_SECONDS:
		return kept[1]
	try:
		response = httpx.get(_URL.format(currency=currency), timeout=5.0)
		response.raise_for_status()
		data = response.json()
		rate = float(data["rates"]["VND"])
		if not math.isfinite(rate) or rate <= 0:
			raise ValueError("rate out of range")
		day = datetime.fromtimestamp(data["time_last_update_unix"], timezone.utc).date().isoformat()
	except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError, OSError) as error:
		logger.warning("exchange rate for %s failed: %s", currency, type(error).__name__)
		return None
	_cache[currency] = (time.monotonic(), (rate, day))
	return rate, day
