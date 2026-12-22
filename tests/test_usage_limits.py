"""Free limits: per person and day, and the SerpAPI searches of the whole app in a month."""

from datetime import date, datetime, timezone
import json

import httpx
import pytest

from test_api_chat import api as chat, FRIEND  # noqa: F401
from test_api_jobs import api as jobs, FORM, ME, OTHER, send_tour  # noqa: F401
from travel_agent.api import deps
from travel_agent.models.chat_schemas import ChatIntent
from travel_agent.models.place import Place
from travel_agent.services import maps_search_service, travel_search_service
from travel_agent.services.maps_search_service import MapsSearchService
from travel_agent.services.place_search import search_destination_places
from travel_agent.services.places_store import InMemoryPlacesStore
from travel_agent.services.quota_service import ConsumeResult, InMemoryQuotaStore, QuotaService
from travel_agent.services.travel_search_service import TravelSearchError, TravelSearchService
from travel_agent.services.usage_service import DailyLimits, SupabaseUsage, may_search

LIMITS = {"plan": 2, "chat": 2, "search": 1}
OWN = {"X-Gemini-Key": "g" * 20, "X-Tavily-Key": "t" * 20}
LATE, NEXT_DAY = datetime(2027, 1, 4, 16, 59, tzinfo=timezone.utc), datetime(2027, 1, 4, 17, 0, tzinfo=timezone.utc)


class Down:
	def consume(self, key, limit):
		raise RuntimeError(key)

	refund = count = lambda self, key: (_ for _ in ()).throw(RuntimeError(key))


def plans(usage, weekly=5):
	return QuotaService(InMemoryQuotaStore(), weekly, 100, DailyLimits(usage, LIMITS))


def test_two_plans_a_day_and_new_ones_at_midnight_in_vietnam(usage):
	quota = plans(usage)
	assert [quota.consume(" Me@x.com", LATE) for _ in range(2)] == [ConsumeResult.OK] * 2
	assert quota.consume("me@x.com", LATE) is ConsumeResult.DAY_LIMIT
	assert quota.remaining("me@x.com", LATE) == 3
	assert quota.consume("you@x.com", LATE) is ConsumeResult.OK
	assert quota.consume("me@x.com", NEXT_DAY) is ConsumeResult.OK


def test_a_refused_or_failed_plan_does_not_count(usage):
	quota = plans(usage, weekly=1)
	quota.consume("me@x.com", LATE)
	assert quota.consume("me@x.com", LATE) is ConsumeResult.USER_LIMIT
	assert quota.days.left("plan", "me@x.com", LATE) == 1
	quota.refund("me@x.com", LATE)
	assert (quota.days.left("plan", "me@x.com", LATE), quota.remaining("me@x.com", LATE)) == (2, 1)

	quota.store.consume = Down().consume
	with pytest.raises(Exception):
		quota.consume("me@x.com", LATE)
	assert quota.days.left("plan", "me@x.com", LATE) == 2


def test_people_go_on_when_the_counters_are_down(caplog):
	limits = DailyLimits(Down(), LIMITS)
	assert limits.take("chat", "me@x.com") and limits.left("chat", "me@x.com") == 2
	limits.give_back("chat", "me@x.com")
	assert "me@x.com" not in caplog.text


def test_planning_says_what_is_left_and_when_it_is_over(jobs, usage):
	jobs.quota.days, jobs.quota.weekly_limit = DailyLimits(usage, LIMITS), 5
	assert jobs.call("GET", "/quota").json() == {"remaining": 5, "weekly": 5, "today": 2, "daily": 2}
	for _ in range(2):
		job = jobs.start()
	refused = jobs.call("POST", "/jobs", FORM)
	assert refused.status_code == 429 and "Hôm nay" in refused.json()["detail"]
	assert jobs.call("GET", "/quota").json()["today"] == 0
	# By hand and with own keys there is no limit.
	assert jobs.call("POST", "/trips/empty", FORM).status_code == 201
	assert jobs.call("POST", "/jobs", FORM, headers=OWN).status_code == 201
	jobs.steps.plan["research"] = [RuntimeError("429 quota")]
	assert jobs.run(job)["step"] == "failed"
	assert jobs.call("GET", "/quota").json()["today"] == 1


def test_a_tour_counts_as_a_question(jobs, usage):
	limits = DailyLimits(usage, LIMITS)
	deps_override(jobs, limits)
	jobs.steps.schedule = RuntimeError("busy")
	assert send_tour(jobs, "ngày 1").status_code == 503
	assert limits.left("chat", ME) == 2
	for _ in range(2):
		limits.take("chat", ME)
	assert send_tour(jobs, "ngày 1").status_code == 429
	assert send_tour(jobs, "ngày 1", who=OTHER).status_code == 503


def deps_override(api, limits):
	api.http.app.dependency_overrides[deps.get_limits] = lambda: limits


def test_questions_a_day(chat, usage):
	deps_override(chat, DailyLimits(usage, LIMITS))
	hello = ChatIntent(kind="other", reply="Chào")
	assert chat.call("GET").json()["left"] == 2
	assert chat.ask(RuntimeError("busy")).status_code == 503
	assert chat.ask(hello).json()["left"] == 1
	chat.ask(hello)
	refused = chat.ask(hello)
	assert refused.status_code == 429 and "mai hỏi tiếp" in refused.json()["detail"]
	# Nothing was asked of the AI, and nothing was written down.
	assert len(chat.llm.answers) == 1 and len(chat.call("GET").json()["messages"]) == 4
	assert chat.ask(hello, who=FRIEND).status_code == 201
	chat.llm.answers = [hello]
	own = chat.call("POST", "", {"text": "chào"}, headers=OWN)
	assert own.status_code == 201 and "left" not in own.json()


class Google:
	asked = 0

	def __init__(self, params):
		pass

	def get_dict(self):
		Google.asked += 1
		return {"local_results": []}


@pytest.fixture
def shared(monkeypatch):
	Google.asked = 0
	for name, value in {
		"SERPAPI_API_KEY": "shared", "TRIAL_SERPAPI_API_KEY": "", "SERPAPI_MONTHLY_CAP": "2",
		"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_SERVICE_KEY": "k",
	}.items():
		monkeypatch.setenv(name, value)
	monkeypatch.setattr(maps_search_service, "GoogleSearch", Google)
	monkeypatch.setattr(travel_search_service, "GoogleSearch", Google)


def test_every_shared_search_counts_and_then_stops(shared, usage):
	maps = MapsSearchService("shared")
	maps.search_places("phở", "Huế", "food")
	TravelSearchService("shared").search_hotels("Huế", date(2027, 1, 1), date(2027, 1, 2))
	assert maps.search_places("phở", "Huế", "food") == []
	with pytest.raises(RuntimeError):
		maps.search_places("phở", "Huế", "food", raise_on_error=True)
	with pytest.raises(RuntimeError):
		maps.get_place_photos("1")
	with pytest.raises(TravelSearchError):
		TravelSearchService("shared").search_flights("SGN", "HUI", date(2027, 1, 1))
	assert Google.asked == 2
	# Somebody's own key is theirs to use up.
	MapsSearchService("their-own").search_places("phở", "Huế", "food")
	assert Google.asked == 3


def test_saved_places_do_when_the_searches_are_used_up(shared):
	store = InMemoryPlacesStore()
	store.upsert([Place("p", "Gà nướng Bà Năm", "food", "Huế", 16.46, 107.59)])
	while may_search("shared"):
		pass
	found = search_destination_places("gà nướng", "Huế", MapsSearchService("shared"), store)
	assert [place.name for place in found.places] == ["Gà nướng Bà Năm"] and not found.is_error
	assert search_destination_places("bún bò", "Huế", MapsSearchService("shared"), store).is_error


def test_saved_places_do_without_a_key_for_google():
	store = InMemoryPlacesStore()
	store.upsert([Place("p", "Gà nướng Bà Năm", "food", "Huế", 16.46, 107.59)])
	for maps in (None, MapsSearchService("")):
		found = search_destination_places("gà nướng", "Huế", maps, store)
		assert [place.name for place in found.places] == ["Gà nướng Bà Năm"] and not found.is_error
		assert "Chưa cấu hình" in search_destination_places("bún bò", "Huế", maps, store).message


def test_searches_go_on_when_the_counter_is_down(shared, monkeypatch):
	from travel_agent.services import usage_service

	monkeypatch.setattr(usage_service, "shared_usage", lambda url, key: Down())
	assert may_search("shared")


def test_supabase_requests():
	asked = []

	def answer(request: httpx.Request):
		asked.append(request)
		return httpx.Response(200, json=[{"count": 3}] if request.method == "GET" else False)

	store = SupabaseUsage("https://x.supabase.co", "sb_secret_k", transport=httpx.MockTransport(answer))
	assert store.consume("chat:a@x.com:2027-01-04", 10) is False
	assert json.loads(asked[0].content) == {"p_key": "chat:a@x.com:2027-01-04", "p_limit": 10}
	store.refund("k")
	assert store.count("k&x=1") == 3
	assert asked[2].url.params["key"] == "eq.k&x=1"
