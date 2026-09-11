import ipaddress
import re
from urllib.parse import urlparse

import httpx
import trafilatura


_URL_PATTERN = re.compile(r"https?://[^\s)\]>]+", re.IGNORECASE)
_BLOCKED_HOSTS = {"localhost", "127.0.0.1", "::1"}


def extract_urls(text: str, limit: int = 5) -> list[str]:
	"""Extract safe-looking HTTP(S) source URLs from researcher output."""
	urls: list[str] = []
	for raw_url in _URL_PATTERN.findall(text):
		url = raw_url.rstrip(".,;:'\"`")
		if url not in urls and _is_public_http_url(url):
			urls.append(url)
		if len(urls) >= limit:
			break
	return urls


def fetch_source_pages(text: str, limit: int = 5) -> list[dict[str, str]]:
	"""Fetch and extract readable content; failed pages are skipped gracefully."""
	pages: list[dict[str, str]] = []
	for url in extract_urls(text, limit=limit):
		try:
			response = httpx.get(
				url,
				headers={"User-Agent": "AI-Travel-Planner/1.0"},
				timeout=10.0,
				follow_redirects=True,
			)
			response.raise_for_status()
			content = trafilatura.extract(response.text, include_links=True)
			if content:
				pages.append({"url": url, "content": content[:8000]})
		except (httpx.HTTPError, ValueError):
			continue
	return pages


def _is_public_http_url(url: str) -> bool:
	parsed = urlparse(url)
	if parsed.scheme not in {"http", "https"} or not parsed.hostname:
		return False
	if parsed.hostname.lower() in _BLOCKED_HOSTS:
		return False
	try:
		return not ipaddress.ip_address(parsed.hostname).is_private
	except ValueError:
		return True
