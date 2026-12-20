import socket

import httpx
import pytest

from travel_agent.services import web_content_service
from travel_agent.services.web_content_service import (
	_is_public_http_url,
	extract_urls,
	fetch_source_pages,
)


@pytest.mark.parametrize(
	"url",
	[
		"file:///etc/passwd",
		"ftp://example.com/archive.zip",
		"gopher://example.com/1",
		"javascript:alert(1)",
		"http://",
		"https:///only-path",
	],
)
def test_blocks_non_http_schemes_and_missing_hosts(url):
	assert _is_public_http_url(url) is False
	assert extract_urls(f"See {url} for details") == []


@pytest.mark.parametrize(
	"url",
	[
		"http://localhost/admin",
		"https://LOCALHOST:8080/api",
		"http://127.0.0.1/secret",
		"http://127.0.0.2/loopback",
		"http://[::1]/secret",
		"http://[::1]:8000/status",
		"http://0.0.0.0/status",
	],
)
def test_blocks_localhost_and_loopback(url):
	assert _is_public_http_url(url) is False
	if "[" not in url:
		assert extract_urls(url) == []


@pytest.mark.parametrize(
	"url",
	[
		"http://10.0.0.1/internal",
		"http://10.255.255.254/internal",
		"http://172.16.0.1/internal",
		"http://172.31.255.254/internal",
		"http://192.168.1.1/router",
		"http://[fc00::1]/internal",
		"http://[fd12:3456:789a::1]/internal",
	],
)
def test_blocks_private_ip_ranges(url):
	assert _is_public_http_url(url) is False
	if "[" not in url:
		assert extract_urls(url) == []


@pytest.mark.parametrize(
	"url",
	[
		"http://169.254.169.254/latest/meta-data/",
		"http://169.254.0.1/link-local",
		"http://[fe80::1]/link-local",
	],
)
def test_blocks_link_local_and_cloud_metadata(url):
	assert _is_public_http_url(url) is False
	if "[" not in url:
		assert extract_urls(url) == []


@pytest.mark.xfail(
	strict=True,
	reason="_URL_PATTERN stops at ']', causing urlparse() to raise ValueError on bracketed IPv6 URLs",
)
def test_extract_urls_filters_bracketed_ipv6_loopback_without_crashing():
	assert extract_urls("http://[::1]/secret") == []


def test_extract_urls_strips_punctuation_deduplicates_and_allows_public_ips():
	assert _is_public_http_url("https://[2606:2800:220:1:248:1893:25c8:1946]/info") is True
	text = (
		"Check https://vietnam.travel/hanoi., "
		"https://vietnam.travel/hanoi; "
		"http://169.254.169.254/latest/meta-data/ "
		"https://93.184.216.34/guide) "
		"https://example.org/info "
		"https://example.org/extra"
	)

	assert extract_urls(text, limit=3) == [
		"https://vietnam.travel/hanoi",
		"https://93.184.216.34/guide",
		"https://example.org/info",
	]


@pytest.mark.xfail(
	strict=True,
	reason="_is_public_http_url does not resolve hostnames via DNS to reject private IPs",
)
def test_rejects_hostname_resolving_to_private_ip(monkeypatch):
	def fake_getaddrinfo(host, port, *args, **kwargs):
		return [
			(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port or 80)),
		]

	monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

	url = "http://internal.example.test/secret"
	assert _is_public_http_url(url) is False
	assert extract_urls(url) == []


@pytest.mark.xfail(
	strict=True,
	reason="fetch_source_pages follows redirects without re-validating redirect targets",
)
def test_fetch_source_pages_blocks_redirect_to_private_address(monkeypatch):
	requested_urls: list[str] = []

	def handler(request: httpx.Request) -> httpx.Response:
		requested_urls.append(str(request.url))
		if str(request.url) == "https://public.example/redirect":
			return httpx.Response(
				302,
				headers={"Location": "http://169.254.169.254/latest/meta-data/"},
			)
		if str(request.url) == "http://169.254.169.254/latest/meta-data/":
			return httpx.Response(200, text="<html><body>ami-id</body></html>")
		raise AssertionError(f"Unexpected URL: {request.url}")

	transport = httpx.MockTransport(handler)

	def fake_get(url, **kwargs):
		with httpx.Client(transport=transport) as client:
			return client.get(url, **kwargs)

	monkeypatch.setattr(web_content_service.httpx, "get", fake_get)
	monkeypatch.setattr(
		web_content_service.trafilatura,
		"extract",
		lambda html, include_links=True: "ami-id",
	)

	pages = fetch_source_pages("https://public.example/redirect")

	assert "http://169.254.169.254/latest/meta-data/" not in requested_urls
	assert pages == []


def test_fetch_source_pages_returns_mocked_public_content_and_truncates(monkeypatch):
	captured_calls: list[dict] = []

	def handler(request: httpx.Request) -> httpx.Response:
		captured_calls.append(
			{
				"url": str(request.url),
				"user_agent": request.headers.get("User-Agent"),
			}
		)
		return httpx.Response(200, text="<html><body><h1>Hanoi Guide</h1></body></html>")

	transport = httpx.MockTransport(handler)

	def fake_get(url, **kwargs):
		assert kwargs["timeout"] == 10.0
		with httpx.Client(transport=transport) as client:
			return client.get(url, **kwargs)

	monkeypatch.setattr(web_content_service.httpx, "get", fake_get)
	monkeypatch.setattr(
		web_content_service.trafilatura,
		"extract",
		lambda html, include_links=True: "A" * 9500,
	)

	pages = fetch_source_pages(
		"Read https://vietnam.travel/hanoi and http://127.0.0.1/blocked"
	)

	assert captured_calls == [
		{
			"url": "https://vietnam.travel/hanoi",
			"user_agent": "AI-Travel-Planner/1.0",
		}
	]
	assert len(pages) == 1
	assert pages[0]["url"] == "https://vietnam.travel/hanoi"
	assert len(pages[0]["content"]) == 8000


def test_fetch_source_pages_skips_http_errors_and_empty_extractions(monkeypatch):
	def handler(request: httpx.Request) -> httpx.Response:
		if str(request.url).endswith("/error"):
			return httpx.Response(500, text="server error")
		if str(request.url).endswith("/empty"):
			return httpx.Response(200, text="<html></html>")
		return httpx.Response(200, text="<html><body>Valid content</body></html>")

	transport = httpx.MockTransport(handler)

	def fake_get(url, **kwargs):
		with httpx.Client(transport=transport) as client:
			return client.get(url, **kwargs)

	def fake_extract(html, include_links=True):
		if "Valid content" in html:
			return "Valid content"
		return None

	monkeypatch.setattr(web_content_service.httpx, "get", fake_get)
	monkeypatch.setattr(web_content_service.trafilatura, "extract", fake_extract)

	text = (
		"https://example.com/error "
		"https://example.com/empty "
		"https://example.com/ok"
	)

	assert fetch_source_pages(text) == [
		{"url": "https://example.com/ok", "content": "Valid content"}
	]
