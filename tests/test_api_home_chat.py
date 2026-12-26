"""The chat on the home page: what it understands, what it asks next, and who may write how often."""

from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient
import pytest

from travel_agent.api import deps, home_chat
from travel_agent.api.app import app
from travel_agent.api.auth import User
from travel_agent.config.settings import Settings
from travel_agent.services.destinations import UNKNOWN_PLACE, DestinationGuess
from travel_agent.services.quota_service import VN_TZ
from travel_agent.services.trip_draft import DONE, NOT_A_TRIP, TOO_LONG, DraftNews, TripDraft, answer_for, read_message
from travel_agent.services.usage_service import DailyLimits, InMemoryUsage

TODAY = datetime.now(VN_TZ).date()
SOON = (TODAY + timedelta(days=9)).isoformat()


class ScriptedLLM:
	def __init__(self):
		self.answers, self.prompts = [], []

	def run(self, prompt, schema, **_):
		self.prompts.append(prompt)
		answer = self.answers.pop(0)
		if isinstance(answer, Exception):
			raise answer
		assert isinstance(answer, schema)
		return answer


class Api:
	def __init__(self):
		self.llm, self.usage, self.user = ScriptedLLM(), InMemoryUsage(), None
		self.limits = DailyLimits(self.usage, {"draft": 3, "visitor": 2, "visitors": 5, "chat": 10})
		self.http = TestClient(app)

	def say(self, text, *answers, draft=None, **headers):
		self.llm.answers = list(answers)
		body = {"text": text, "draft": draft or {}}
		return self.http.post("/api/trip-draft", json=body, headers={k.replace("_", "-"): v for k, v in headers.items()})


@pytest.fixture
def api():
	made = Api()
	app.dependency_overrides |= {
		deps.optional_user: lambda: made.user,
		deps.get_limits: lambda: made.limits,
		deps.get_settings: lambda: Settings(supabase_key="secret"),
		home_chat.get_reader: lambda: lambda: made.llm,
	}
	yield made
	app.dependency_overrides.clear()


def trip(**fields):
	return DraftNews(kind="trip", **fields)


HERE = DestinationGuess(kind="city", country_code="VN")


def test_one_sentence_after_another_makes_a_trip(api):
	first = api.say("Tôi muốn đi Đà Lạt 5 ngày", trip(destination="Đà Lạt", num_days=5), HERE).json()
	assert (first["draft"]["destination"], first["draft"]["country"], first["draft"]["num_days"]) == ("Đà Lạt", "VN", 5)
	assert not first["complete"] and "đi hôm nào" in first["reply"]
	second = api.say("tuần sau", trip(start_date=SOON), draft=first["draft"]).json()
	assert second["complete"] and second["reply"] == DONE and second["draft"]["start_date"] == SOON
	api.user = User("id", "me@x.com")
	third = api.say("đổi thành 4 ngày, đi xe máy", trip(num_days=4, transport="motorbike"), draft=second["draft"]).json()
	assert third["draft"] == second["draft"] | {"num_days": 4, "transport": "motorbike"}


def test_the_ai_is_told_the_day_and_what_was_asked(api):
	api.say("5", trip(num_days=5), draft={"destination": "Huế", "country": "VN"})
	prompt = api.llm.prompts[0]
	assert TODAY.isoformat() in prompt and "Huế, bạn đi mấy ngày?" in prompt and "Tin nhắn mới: 5" in prompt


@pytest.mark.parametrize(
	("today", "monday", "saturday"),
	[
		(date(2026, 12, 26), "2026-12-28", "2026-12-26"),
		(date(2026, 12, 27), "2026-12-28", "2027-01-02"),
		(date(2026, 12, 28), "2027-01-04", "2027-01-02"),
	],
)
def test_the_days_are_counted_for_the_ai(today, monday, saturday):
	llm = ScriptedLLM()
	llm.answers = [trip()]
	read_message("tuần sau", TripDraft(), llm, None, today)
	assert f"'Tuần sau' là thứ Hai {monday}. 'Cuối tuần này' là thứ Bảy {saturday}." in llm.prompts[0]


def test_a_big_country_offers_cities_and_keeps_the_days(api):
	answer = api.say("Tôi muốn đi Nhật Bản 5 ngày", trip(destination="Nhật Bản", num_days=5)).json()
	assert answer["cities"] == {"country": "Nhật Bản", "choose": ["Tokyo", "Osaka", "Kyoto"]}
	assert answer["draft"]["num_days"] == 5 and not answer["complete"]
	chosen = api.say("kyoto", trip(destination="Kyoto"), draft=answer["draft"]).json()
	assert (chosen["draft"]["destination"], chosen["draft"]["country"], chosen["cities"]) == ("Kyoto, Nhật Bản", "JP", None)
	assert len(api.llm.prompts) == 2


def test_a_button_needs_neither_the_ai_nor_a_turn(api):
	for _ in range(4):
		answer = api.say("", draft={"destination": "Kyoto, Nhật Bản", "country": "JP", "num_days": 5})
		assert answer.status_code == 200 and "đi hôm nào" in answer.json()["reply"]
	assert api.llm.prompts == []


@pytest.mark.parametrize(
	("guess", "said"),
	[(DestinationGuess(kind="unknown"), "“Nick”"), (DestinationGuess(kind="city", country_code="CN"), "chưa hỗ trợ")],
)
def test_a_place_that_cannot_be_used_changes_nothing_else(api, guess, said):
	known = {"destination": "Huế", "country": "VN", "num_days": 2, "start_date": SOON}
	answer = api.say("đi Nick 3 ngày", trip(destination="Nick", num_days=3), guess, draft=known).json()
	assert said in answer["reply"] and (answer["draft"]["destination"], answer["draft"]["num_days"]) == ("Huế", 3)


def test_an_unknown_first_place_is_asked_for_only_once(api):
	reply = api.say("Nick", trip(destination="Nick"), DestinationGuess(kind="unknown")).json()["reply"]
	assert reply == UNKNOWN_PLACE.format("Nick")


def ask(news, draft=None, today=date(2026, 12, 26)):
	llm = ScriptedLLM()
	llm.answers = [news]
	return read_message("x", draft or TripDraft(), llm, None, today)


def test_too_many_days_and_past_days_are_said_and_not_kept():
	known = TripDraft(destination="Huế", country="VN", num_days=3)
	long = ask(trip(num_days=20), known)
	assert long.reply.startswith(TOO_LONG) and long.draft == known
	past = ask(trip(start_date="2026-12-25"), known)
	assert past.reply.startswith("Ngày 25/12/2026 đã qua rồi.") and past.draft.start_date is None and not past.complete
	assert ask(trip(start_date="2026-12-26"), known).complete


def test_nonsense_from_the_ai_is_dropped():
	known = TripDraft(destination="Huế", country="VN", num_days=3)
	assert ask(trip(num_days=0, start_date="mai", arrive_time="25:00", leave_time="chiều"), known).draft == known
	assert str(ask(trip(arrive_time="9:30"), known).draft.arrive_time) == "09:30:00"


def test_other_talk_keeps_the_trip():
	known = TripDraft(destination="Huế", country="VN")
	answer = ask(DraftNews(kind="other", destination="Paris", num_days=9), known)
	assert answer.draft == known and answer.reply == f"{NOT_A_TRIP} Huế, bạn đi mấy ngày?"


def test_a_kept_day_that_has_passed_is_asked_again():
	draft = TripDraft(destination="Huế", num_days=3, start_date=date(2026, 12, 1))
	assert not answer_for(draft, date(2026, 12, 26)).complete


def test_visitors_have_their_own_limit_and_no_address_is_kept(api):
	news = trip(num_days=2)
	assert [api.say("2", news, x_real_ip="1.2.3.4").status_code for _ in range(3)] == [200, 200, 429]
	assert api.say("2", news, x_real_ip="5.6.7.8").status_code == 200
	assert not any("1.2.3.4" in key for key in api.usage._counts)
	api.user = User("id", "me@x.com")
	assert [api.say("2", news, x_real_ip="1.2.3.4").status_code for _ in range(4)] == [200, 200, 200, 429]
	assert api.limits.left("chat", "me@x.com") == 10


def test_one_home_with_many_addresses_is_one_visitor(api):
	codes = [api.say("2", trip(num_days=2), x_real_ip=f"2001:db8:1:2::{n}").status_code for n in range(1, 4)]
	assert codes == [200, 200, 429]


def test_all_visitors_together_have_a_limit(api):
	codes = [api.say("2", trip(num_days=2), x_real_ip=f"1.1.1.{n}").status_code for n in range(1, 7)]
	assert codes == [200] * 5 + [429]


def test_a_failure_costs_no_turn_and_hides_the_cause(api):
	for _ in range(4):
		answer = api.say("đi Huế", RuntimeError("429 quota secret-key"))
		assert answer.status_code == 503 and "secret" not in answer.text
	assert set(api.usage._counts.values()) == {0}


def test_an_own_key_has_no_limit(api):
	codes = [api.say("2", trip(num_days=2), X_Gemini_Key="k" * 20).status_code for _ in range(4)]
	assert codes == [200] * 4 and not api.usage._counts


@pytest.mark.parametrize("body", [{"text": "x" * 501}, {"text": "a", "draft": {"num_days": 15}}, {"text": "a", "draft": {"x": 1}}])
def test_wrong_messages_never_reach_the_ai(api, body):
	assert api.http.post("/api/trip-draft", json=body).status_code == 422
	assert api.llm.prompts == []


def test_an_ipv4_address_in_ipv6_form_is_not_shared(api):
	codes = [api.say("2", trip(num_days=2), x_real_ip=f"::ffff:1.2.3.{n}").status_code for n in range(1, 5)]
	assert codes == [200] * 4


def test_without_counters_only_people_who_signed_in_may_write(api):
	def down(*_):
		raise RuntimeError("database down")

	api.usage.consume = down
	assert api.say("2", trip(num_days=2)).status_code == 503 and api.llm.prompts == []
	api.user = User("id", "me@x.com")
	assert api.say("2", trip(num_days=2)).status_code == 200


def test_another_name_for_a_big_country_offers_its_cities(api):
	answer = api.say("đi Nippon", trip(destination="Nippon"), DestinationGuess(kind="country", country_code="JP")).json()
	assert answer["draft"]["destination"] == "Nhật Bản" and "Tokyo" in answer["cities"]["choose"]


def test_the_chat_does_not_wait_for_the_slow_second_model():
	from travel_agent.config.settings import OwnKeys

	cfg = Settings(trial_llm_api_key="k", llm_fallback_model="slow")
	assert not home_chat.get_reader(cfg, OwnKeys())()._fallback_available()
