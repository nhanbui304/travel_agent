"""Shared test setup: no test may spend SerpAPI credits, or count anything in the real database."""

from functools import lru_cache
import socket

import pytest

from travel_agent.api import deps
from travel_agent.services import open_places, usage_service

_real_getaddrinfo = socket.getaddrinfo


@pytest.fixture(autouse=True)
def block_serpapi(monkeypatch):
	def guarded(host, *args, **kwargs):
		name = host.decode("ascii", "ignore") if isinstance(host, bytes) else str(host or "")
		if "serpapi" in name.lower():
			raise RuntimeError("SerpAPI bị chặn trong test")
		return _real_getaddrinfo(host, *args, **kwargs)

	monkeypatch.setattr(socket, "getaddrinfo", guarded)


@pytest.fixture(autouse=True)
def open_data(tmp_path_factory, monkeypatch):
	"""An empty folder in place of the app's open data, which changes with every new release."""

	def clear():
		open_places._towns.cache_clear()
		open_places._load.cache_clear()
		open_places._famous.cache_clear()
		open_places._stays.cache_clear()

	folder = tmp_path_factory.mktemp("open_places")
	monkeypatch.setattr(open_places, "_FOLDER", folder)
	clear()
	yield folder
	clear()


@pytest.fixture(autouse=True)
def usage(monkeypatch):
	"""The counters of the free limits, new for every test."""
	counters = usage_service.InMemoryUsage()
	shared = lru_cache(lambda url, key: counters)
	monkeypatch.setattr(usage_service, "shared_usage", shared)
	monkeypatch.setattr(deps, "shared_usage", shared)
	monkeypatch.setattr(deps, "InMemoryUsage", lambda: counters)
	return counters
