import httpx

from travel_agent.config.settings import Settings
from travel_agent.services import routing_service
from travel_agent.services.routing_service import RoutingService, clear_geocode_cache


class _FakeResponse:
	def __init__(self, payload, status_code: int = 200):
		self._payload = payload
		self.status_code = status_code

	def raise_for_status(self):
		if self.status_code >= 400:
			raise httpx.HTTPStatusError(
				"error",
				request=httpx.Request("GET", "https://example.com"),
				response=httpx.Response(self.status_code),
			)

	def json(self):
		return self._payload


def test_settings_loads_ors_api_key(monkeypatch):
	monkeypatch.delenv("ORS_API_KEY", raising=False)
	assert Settings.load().ors_api_key == ""
	monkeypatch.setenv("ORS_API_KEY", "test-ors-key")
	assert Settings.load().ors_api_key == "test-ors-key"


def test_geocode_success_and_caches_per_location_destination(monkeypatch):
	clear_geocode_cache()
	calls = []

	def fake_get(url, params=None, timeout=None):
		calls.append((url, params, timeout))
		return _FakeResponse(
			{"features": [{"geometry": {"coordinates": [105.8355, 21.0285]}}]}
		)

	monkeypatch.setattr(routing_service.httpx, "get", fake_get)
	service = RoutingService("ors-key")

	first = service.geocode("Văn Miếu", "Hà Nội")
	second = service.geocode("Văn Miếu", "Hà Nội")

	assert first == (21.0285, 105.8355)
	assert second == (21.0285, 105.8355)
	# One lookup for the destination's center (cached), one for the place (cached).
	assert [c[1]["text"] for c in calls] == ["Hà Nội", "Văn Miếu, Hà Nội"]
	place_params = calls[1][1]
	assert place_params["boundary.country"] == "VN"
	assert place_params["size"] == 1
	assert calls[1][2] <= 10
	# The place search is limited to a circle around the destination.
	assert place_params["boundary.circle.lat"] == 21.0285
	assert place_params["boundary.circle.lon"] == 105.8355
	assert place_params["boundary.circle.radius"] == routing_service.SEARCH_RADIUS_KM


def test_geocode_without_destination_center_searches_whole_country(monkeypatch):
	clear_geocode_cache()
	calls = []

	def fake_get(url, params=None, timeout=None):
		calls.append(params)
		if params["text"] == "Tokyo":
			return _FakeResponse({"features": []})
		return _FakeResponse({"features": [{"geometry": {"coordinates": [139.7, 35.6]}}]})

	monkeypatch.setattr(routing_service.httpx, "get", fake_get)

	assert RoutingService("ors-key").geocode("Shibuya", "Tokyo") == (35.6, 139.7)
	assert "boundary.circle.lat" not in calls[-1]


def test_geocode_uses_new_heigit_host():
	assert routing_service.ORS_GEOCODE_URL.startswith("https://api.heigit.org/")
	assert routing_service.ORS_MATRIX_URL.startswith("https://api.heigit.org/openrouteservice/")


def test_geocode_handles_empty_key_timeout_and_malformed_json(monkeypatch):
	clear_geocode_cache()
	called = False

	def fail_if_called(*args, **kwargs):
		nonlocal called
		called = True
		raise AssertionError("Should not call network without key")

	monkeypatch.setattr(routing_service.httpx, "get", fail_if_called)
	assert RoutingService("").geocode("Hồ Gươm", "Hà Nội") is None
	assert called is False

	def raise_timeout(*args, **kwargs):
		raise httpx.ReadTimeout("timeout")

	monkeypatch.setattr(routing_service.httpx, "get", raise_timeout)
	assert RoutingService("key").geocode("Hồ Gươm", "Hà Nội") is None

	monkeypatch.setattr(
		routing_service.httpx, "get", lambda *a, **kw: _FakeResponse({"unexpected": True})
	)
	assert RoutingService("key").geocode("Hồ Tây", "Hà Nội") is None


def test_matrix_success_profile_mapping_and_failures(monkeypatch):
	calls = []

	def fake_post(url, headers=None, json=None, timeout=None):
		calls.append((url, headers, json, timeout))
		return _FakeResponse(
			{
				"durations": [[0.0, 600.0], [620.0, 0.0]],
				"distances": [[0.0, 3200.0], [3400.0, 0.0]],
			}
		)

	monkeypatch.setattr(routing_service.httpx, "post", fake_post)
	service = RoutingService("ors-key")
	coords = [(21.0285, 105.8355), (21.0368, 105.8347)]

	result = service.matrix(coords, "motorbike")
	assert result == ([[0.0, 600.0], [620.0, 0.0]], [[0.0, 3200.0], [3400.0, 0.0]])
	assert calls[0][0].endswith("/v2/matrix/driving-car")
	assert calls[0][2]["locations"] == [[105.8355, 21.0285], [105.8347, 21.0368]]
	assert calls[0][2]["metrics"] == ["duration", "distance"]

	service.matrix(coords, "walk")
	assert calls[1][0].endswith("/v2/matrix/foot-walking")

	assert RoutingService("").matrix(coords, "car") is None

	monkeypatch.setattr(
		routing_service.httpx, "post", lambda *a, **kw: _FakeResponse({"bad": 1})
	)
	assert service.matrix(coords, "car") is None


def test_geocode_rejects_coarse_layers_and_low_confidence_and_caches(monkeypatch):
	clear_geocode_cache()
	calls = []

	def fake_get(url, params=None, timeout=None):
		calls.append(params["text"])
		text = params["text"]
		if "Quán lạ" in text:
			return _FakeResponse(
				{
					"features": [
						{
							"geometry": {"coordinates": [105.8, 21.0]},
							"properties": {"layer": "locality", "confidence": 0.9},
						}
					]
				}
			)
		if "Quán mờ" in text:
			return _FakeResponse(
				{
					"features": [
						{
							"geometry": {"coordinates": [105.8, 21.0]},
							"properties": {"layer": "venue", "confidence": 0.4},
						}
					]
				}
			)
		return _FakeResponse(
			{
				"features": [
					{
						"geometry": {"coordinates": [105.8355, 21.0285]},
						"properties": {"layer": "venue"},
					}
				]
			}
		)

	monkeypatch.setattr(routing_service.httpx, "get", fake_get)
	service = RoutingService("ors-key")

	assert service.geocode("Quán lạ", "Hà Nội") is None
	assert service.geocode("Quán lạ", "Hà Nội") is None  # cached rejection
	assert service.geocode("Quán mờ", "Hà Nội") is None
	assert service.geocode("Quán mờ", "Hà Nội") is None  # cached rejection
	assert service.geocode("Văn Miếu", "Hà Nội") == (21.0285, 105.8355)  # missing confidence accepted
	assert len(calls) == 4  # destination center + three places


def test_routing_service_aborts_after_auth_rate_limit_or_timeout_without_caching(monkeypatch):
	clear_geocode_cache()
	get_calls = 0
	post_calls = 0

	def fake_get_429(*args, **kwargs):
		nonlocal get_calls
		get_calls += 1
		return _FakeResponse({}, status_code=429)

	def fake_post(*args, **kwargs):
		nonlocal post_calls
		post_calls += 1
		return _FakeResponse({"durations": [[0, 1], [1, 0]], "distances": [[0, 1], [1, 0]]})

	monkeypatch.setattr(routing_service.httpx, "get", fake_get_429)
	monkeypatch.setattr(routing_service.httpx, "post", fake_post)
	service = RoutingService("ors-key")

	assert service.geocode("Hồ Gươm", "Hà Nội") is None
	assert service.geocode("Văn Miếu", "Hà Nội") is None
	assert service.matrix([(21.0, 105.8), (21.1, 105.9)]) is None
	assert get_calls == 1
	assert post_calls == 0

	# Failure was not cached: a new instance still attempts the request.
	fresh = RoutingService("ors-key")
	assert fresh.geocode("Hồ Gươm", "Hà Nội") is None
	assert get_calls == 2

	# Timeout also disables the instance immediately.
	timeout_calls = 0

	def fake_get_timeout(*args, **kwargs):
		nonlocal timeout_calls
		timeout_calls += 1
		raise httpx.ReadTimeout("timeout")

	monkeypatch.setattr(routing_service.httpx, "get", fake_get_timeout)
	timed_out = RoutingService("ors-key")
	assert timed_out.geocode("Hồ Tây", "Hà Nội") is None
	assert timed_out.geocode("Lăng Bác", "Hà Nội") is None
	assert timeout_calls == 1


def test_matrix_timeout_and_http_error_return_none(monkeypatch):
	coords = [(21.0285, 105.8355), (21.0368, 105.8347)]

	def raise_timeout(*args, **kwargs):
		raise httpx.ReadTimeout("timeout")

	monkeypatch.setattr(routing_service.httpx, "post", raise_timeout)
	assert RoutingService("ors-key").matrix(coords, "car") is None

	monkeypatch.setattr(
		routing_service.httpx, "post", lambda *a, **kw: _FakeResponse({}, status_code=500)
	)
	assert RoutingService("ors-key").matrix(coords, "car") is None


def test_destination_center_transient_error_is_not_cached(monkeypatch):
	clear_geocode_cache()
	state = {"fail": True}
	calls = []

	def fake_get(url, params=None, timeout=None):
		calls.append(params)
		if params["text"] == "Hà Nội" and state["fail"]:
			raise httpx.ConnectError("boom")
		return _FakeResponse({"features": [{"geometry": {"coordinates": [105.85, 21.03]}}]})

	monkeypatch.setattr(routing_service.httpx, "get", fake_get)
	service = RoutingService("ors-key")

	assert service._destination_center("Hà Nội") is None
	state["fail"] = False
	assert service._destination_center("Hà Nội") == (21.03, 105.85)


def test_place_result_not_cached_after_failed_center_lookup(monkeypatch):
	clear_geocode_cache()
	state = {"center_fails": True}

	def fake_get(url, params=None, timeout=None):
		if params["text"] == "Hà Nội" and state["center_fails"]:
			raise httpx.ConnectError("boom")
		if params["text"] == "Hà Nội":
			return _FakeResponse({"features": [{"geometry": {"coordinates": [105.85, 21.03]}}]})
		lon = 105.84 if "boundary.circle.lat" in params else 105.97  # far-away twin without circle
		return _FakeResponse({"features": [{"geometry": {"coordinates": [lon, 21.0]}}]})

	monkeypatch.setattr(routing_service.httpx, "get", fake_get)
	service = RoutingService("ors-key")

	assert service.geocode("Chùa Trấn Quốc", "Hà Nội") == (21.0, 105.97)
	state["center_fails"] = False
	assert service.geocode("Chùa Trấn Quốc", "Hà Nội") == (21.0, 105.84)


def test_directions_parses_geojson_and_respects_profile(monkeypatch):
	calls = []

	def fake_post(url, headers=None, json=None, timeout=None):
		calls.append((url, headers, json, timeout))
		return _FakeResponse(
			{
				"type": "FeatureCollection",
				"features": [
					{
						"geometry": {
							"type": "LineString",
							"coordinates": [
								[105.8355, 21.0285],
								[105.8350, 21.0320],
								[105.8347, 21.0368],
							],
						}
					}
				],
			}
		)

	monkeypatch.setattr(routing_service.httpx, "post", fake_post)
	service = RoutingService("ors-key")
	coords = [(21.0285, 105.8355), (21.0368, 105.8347)]

	line = service.directions(coords, "motorbike")
	assert line == [
		[105.8355, 21.0285],
		[105.8350, 21.0320],
		[105.8347, 21.0368],
	]
	assert calls[0][0] == "https://api.heigit.org/openrouteservice/v2/directions/driving-car/geojson"
	assert calls[0][1] == {"Authorization": "ors-key"}
	assert calls[0][2] == {"coordinates": [[105.8355, 21.0285], [105.8347, 21.0368]]}

	service.directions(coords, "walk")
	assert calls[1][0].endswith("/v2/directions/foot-walking/geojson")


def test_directions_returns_none_on_short_coords_http_error_and_bad_payload(monkeypatch):
	coords = [(21.0285, 105.8355), (21.0368, 105.8347)]

	def fail_if_called(*args, **kwargs):
		raise AssertionError("Should not call network")

	monkeypatch.setattr(routing_service.httpx, "post", fail_if_called)
	assert RoutingService("").directions(coords, "car") is None
	assert RoutingService("ors-key").directions([(21.0285, 105.8355)], "car") is None
	assert RoutingService("ors-key").directions([], "car") is None

	monkeypatch.setattr(
		routing_service.httpx, "post", lambda *a, **kw: _FakeResponse({}, status_code=500)
	)
	assert RoutingService("ors-key").directions(coords, "car") is None

	for bad_payload in (
		{},
		{"features": []},
		{"features": [{"geometry": {"coordinates": [[105.8, 21.0]]}}]},
		{"features": [{"geometry": {"coordinates": [["bad", 21.0], [105.9, 21.1]]}}]},
		{"features": [{"geometry": {"coordinates": "not-a-list"}}]},
		["not-a-dict"],
	):
		monkeypatch.setattr(
			routing_service.httpx, "post", lambda *a, p=bad_payload, **kw: _FakeResponse(p)
		)
		assert RoutingService("ors-key").directions(coords, "car") is None

	calls = 0

	def fake_429(*args, **kwargs):
		nonlocal calls
		calls += 1
		return _FakeResponse({}, status_code=429)

	monkeypatch.setattr(routing_service.httpx, "post", fake_429)
	service = RoutingService("ors-key")
	assert service.directions(coords, "car") is None
	assert service.directions(coords, "car") is None
	assert calls == 1
