import httpx
import pytest

from travel_agent.services import exchange_rate
from travel_agent.services.exchange_rate import rate_to_vnd


@pytest.fixture
def server(monkeypatch):
	asked = []
	answer = {"status": 200, "json": {"result": "success", "time_last_update_unix": 1797897751, "rates": {"VND": 20312.5}}}

	def get(url, timeout):
		asked.append((url, timeout))
		if isinstance(answer["json"], Exception):
			raise answer["json"]
		return httpx.Response(answer["status"], json=answer["json"], request=httpx.Request("GET", url))

	monkeypatch.setattr(exchange_rate.httpx, "get", get)
	exchange_rate.clear_cache()
	yield asked, answer
	exchange_rate.clear_cache()


def test_asks_in_the_currency_itself_and_remembers(server):
	asked, _ = server
	assert rate_to_vnd("SGD") == (20312.5, "2026-12-22")
	assert rate_to_vnd("SGD") == (20312.5, "2026-12-22")
	assert asked == [("https://open.er-api.com/v6/latest/SGD", 5.0)]


def test_dong_needs_no_rate(server):
	assert rate_to_vnd("VND") is None and server[0] == []


@pytest.mark.parametrize(
	"broken",
	[httpx.ConnectTimeout("slow"), {}, [], {"rates": {}}, {"rates": {"VND": 0}, "time_last_update_unix": 1}, {"rates": {"VND": "x"}, "time_last_update_unix": 1}],
)
def test_no_rate_rather_than_a_wrong_one_and_asks_again(server, broken):
	asked, answer = server
	good = answer["json"]
	answer["json"] = broken
	assert rate_to_vnd("SGD") is None
	answer["json"] = good
	assert rate_to_vnd("SGD") == (20312.5, "2026-12-22")


def test_no_rate_when_the_service_refuses(server):
	server[1]["status"] = 429
	assert rate_to_vnd("SGD") is None
