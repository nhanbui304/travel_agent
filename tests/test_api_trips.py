from datetime import date, time
import socket
import uuid

from fastapi.testclient import TestClient
import pytest

from travel_agent.api import deps
from travel_agent.api.app import app
from travel_agent.models.itinerary import Itinerary, ItineraryActivity, ItineraryDay, Leg
from travel_agent.models.trip_request import TripRequest
from travel_agent.services.trip_store import InMemoryTripStore


@pytest.fixture
def store():
	return InMemoryTripStore()


@pytest.fixture
def client(store):
	app.dependency_overrides[deps.get_trip_store] = lambda: store
	yield TestClient(app)
	app.dependency_overrides.clear()


@pytest.fixture
def saved_id(store):
	request = TripRequest(destination="Vũng Tàu", num_days=1, start_date=date(2026, 12, 25))
	day = ItineraryDay(
		day_number=1,
		title="Biển",
		activities=[
			ItineraryActivity(day_number=1, title="Bãi Sau", start_time=time(8, 0), lat=10.33, lon=107.09),
			ItineraryActivity(day_number=1, title="Hải đăng"),
		],
		legs=[Leg(minutes=12, km=3.4)],
		duration_matrix=[[0, 720], [720, 0]],
		distance_matrix=[[0, 3400], [3400, 0]],
	)
	return store.create(request, Itinerary(days=[day]), "generated", "owner@example.com")


def test_serpapi_is_blocked():
	with pytest.raises(RuntimeError, match="SerpAPI"):
		socket.getaddrinfo("serpapi.com", 443)


def test_health(client):
	assert client.get("/api/health").json() == {"status": "ok"}


def test_get_trip_returns_request_and_itinerary(client, saved_id):
	body = client.get(f"/api/trips/{saved_id}").json()
	assert body["id"] == saved_id
	assert body["request"]["destination"] == "Vũng Tàu"
	day = body["itinerary"]["days"][0]
	assert day["activities"][0]["title"] == "Bãi Sau"
	assert day["legs"] == [[12, 3.4]]


def test_get_trip_hides_private_and_heavy_fields(client, saved_id):
	response = client.get(f"/api/trips/{saved_id}")
	assert response.status_code == 200
	assert "owner" not in response.text
	assert "matrix" not in response.text


@pytest.mark.parametrize("trip_id", ["abc", str(uuid.uuid4())])
def test_unknown_trip_is_404(client, trip_id):
	response = client.get(f"/api/trips/{trip_id}")
	assert response.status_code == 404
	assert response.json()["detail"] == "Không tìm thấy chuyến đi này."


def test_store_failure_is_503_without_internals():
	class FailingStore:
		def load(self, trip_id):
			raise RuntimeError("cannot reach secret-host")

	app.dependency_overrides[deps.get_trip_store] = FailingStore
	try:
		response = TestClient(app).get(f"/api/trips/{uuid.uuid4()}")
	finally:
		app.dependency_overrides.clear()
	assert response.status_code == 503
	assert "secret-host" not in response.text


def test_missing_supabase_settings_is_503(monkeypatch):
	monkeypatch.setattr(deps, "get_settings", lambda: deps.Settings())
	deps.clear_caches()
	try:
		response = TestClient(app).get(f"/api/trips/{uuid.uuid4()}")
	finally:
		deps.clear_caches()
	assert response.status_code == 503


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_are_not_public(client, path):
	assert client.get(path).status_code == 404
