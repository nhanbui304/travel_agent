import math

import pytest

from travel_agent.models.itinerary import ItineraryActivity, Leg
from travel_agent.services import routing_service
from travel_agent.services.routing_service import RoutingService
from travel_agent.services.transit import estimate_transit
from travel_agent.services.travel_times import TravelTimes

HERE = (1.3, 103.8)


def away(km):
	"""A point this many km north by road."""
	return (HERE[0] + math.degrees(km / 1.3 / 6371), HERE[1])


@pytest.mark.parametrize("km,minutes", [(0, 0), (1.0, 13), (6.0, 24)])
def test_walks_when_near_and_takes_the_metro_when_far(km, minutes):
	assert estimate_transit(HERE, away(km)) == Leg(minutes, float(km))


def test_the_matrix_is_worked_out_here(monkeypatch):
	monkeypatch.setattr(routing_service.httpx, "post", lambda *_, **__: pytest.fail("asked the network"))
	durations, distances = RoutingService("", "SG").matrix([HERE, away(6.0), away(1.0)], "transit")
	assert [durations[i][i] for i in range(3)] == [0, 0, 0]
	assert (durations[0][1], distances[0][1]) == (24 * 60, 6000)
	assert (durations[0][2], distances[0][2]) == (13 * 60, 1000)


def test_transit_times_are_always_called_estimates():
	times = TravelTimes(RoutingService("", "SG"))
	stops = [ItineraryActivity(1, name, lat=point[0], lon=point[1]) for name, point in (("A", HERE), ("B", away(6.0)))]
	times.load(stops, "transit")
	assert times.legs(stops, "transit") == ([Leg(24, 6.0)], True)


def test_a_taxi_drives(monkeypatch):
	asked = []

	def post(url, **_):
		asked.append(url)
		raise routing_service.httpx.ConnectError("x")

	monkeypatch.setattr(routing_service.httpx, "post", post)
	RoutingService("k", "SG").matrix([HERE, away(6.0)], "taxi")
	assert asked[0].endswith("/driving-car")
