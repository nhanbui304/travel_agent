"""Shared test setup: no test may spend SerpAPI credits."""

import socket

import pytest

_real_getaddrinfo = socket.getaddrinfo


@pytest.fixture(autouse=True)
def block_serpapi(monkeypatch):
	def guarded(host, *args, **kwargs):
		name = host.decode("ascii", "ignore") if isinstance(host, bytes) else str(host or "")
		if "serpapi" in name.lower():
			raise RuntimeError("SerpAPI bị chặn trong test")
		return _real_getaddrinfo(host, *args, **kwargs)

	monkeypatch.setattr(socket, "getaddrinfo", guarded)
