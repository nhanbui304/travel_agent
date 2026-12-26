"""Inviting somebody sends them a mail, a few a day, and works without one."""

from datetime import date

import pytest

from test_api_sharing import EDITOR, OWNER, api  # noqa: F401
from travel_agent.api import deps
from travel_agent.api.app import app
from travel_agent.config.settings import Settings
from travel_agent.models.trip_request import TripRequest
from travel_agent.services import invite_mail
from travel_agent.services.invite_mail import GmailMailer, invite_message
from travel_agent.services.usage_service import DailyLimits, InMemoryUsage

LIMITS = {"invite": 3, "invited": 2, "invites": 5}


class Outbox:
	def __init__(self):
		self.mails, self.broken = [], False

	def send(self, message):
		if self.broken:
			raise OSError("no connection")
		self.mails.append(message)


@pytest.fixture
def outbox(api):  # noqa: F811
	made, limits = Outbox(), DailyLimits(InMemoryUsage(), LIMITS)
	app.dependency_overrides |= {deps.get_mailer: lambda: made, deps.get_limits: lambda: limits}
	return made


def invite(api, trip_id, *people, who=OWNER):  # noqa: F811
	body = {"link_access": "none", "members": [{"email": email, "role": role} for email, role in people]}
	return api.call(who, "PUT", f"{trip_id}/sharing", body)


def test_only_new_people_get_a_mail_that_leads_to_the_trip(api, outbox):  # noqa: F811
	trip_id = api.trip()
	assert api.call(OWNER, "GET", f"{trip_id}/sharing").json()["sends_mail"] is True
	assert invite(api, trip_id, (EDITOR, "edit")).json()["mailed"] == [EDITOR]
	mail = outbox.mails[0]
	assert (mail["To"], mail["Reply-To"]) == (EDITOR, OWNER)
	assert "Vũng Tàu" in mail["Subject"] and "chỉnh sửa" in mail["Subject"]
	for part in ("plain", "html"):
		assert f"/trip/{trip_id}" in mail.get_body((part,)).get_content()

	# Another role, or a change for somebody else, is no new invitation.
	assert "mailed" not in invite(api, trip_id, (EDITOR, "view")).json()
	assert invite(api, trip_id, (EDITOR, "view"), ("new@x.com", "view")).json()["mailed"] == ["new@x.com"]
	assert len(outbox.mails) == 2


def test_the_page_may_send_back_what_it_got(api, outbox):  # noqa: F811
	trip_id = api.trip()
	got = api.call(OWNER, "GET", f"{trip_id}/sharing").json()
	assert api.call(OWNER, "PUT", f"{trip_id}/sharing", got).status_code == 200


def test_the_invitation_stands_when_the_mail_fails(api, outbox):  # noqa: F811
	trip_id, outbox.broken = api.trip(), True
	answer = invite(api, trip_id, (EDITOR, "edit"))
	assert answer.status_code == 200 and answer.json()["mailed"] == []
	assert api.call(EDITOR, "GET", trip_id).json()["access"]["role"] == "edit"


def test_only_the_owner_sends(api, outbox):  # noqa: F811
	assert invite(api, api.trip(members={EDITOR: "edit"}), ("new@x.com", "view"), who=EDITOR).status_code == 403
	assert outbox.mails == []


def test_a_person_sends_and_gets_only_a_few_a_day(api, outbox):  # noqa: F811
	trip_id = api.trip()
	people = [(f"p{n}@x.com", "view") for n in range(5)]
	assert len(invite(api, trip_id, *people).json()["mailed"]) == 3
	assert len(api.call(OWNER, "GET", f"{trip_id}/sharing").json()["members"]) == 5

	# From other people: one address gets two, however many invite it.
	got = [invite(api, api.trip(owner=f"o{n}@x.com"), ("same@x.com", "view"), who=f"o{n}@x.com").json()["mailed"] for n in range(4)]
	assert got == [["same@x.com"], ["same@x.com"], [], []]
	# That makes five, the most for all together.
	assert invite(api, api.trip(owner="last@x.com"), ("else@x.com", "view"), who="last@x.com").json()["mailed"] == []


def test_nothing_is_sent_when_it_cannot_be_counted(api, outbox):  # noqa: F811
	class Down(InMemoryUsage):
		def consume(self, key, limit):
			raise OSError()

	app.dependency_overrides[deps.get_limits] = lambda: DailyLimits(Down(), LIMITS)
	assert invite(api, api.trip(), (EDITOR, "edit")).json()["mailed"] == []
	assert outbox.mails == []


@pytest.mark.parametrize("name", ["Mua ngay tại shop.vn", "https://x.co", "Gọi 0901234567", "a" * 61, "<b>x</b>", " "])
def test_a_trip_name_cannot_carry_an_advertisement(name):
	mail = invite_message("a@x.com", OWNER, TripRequest(name, 2, date(2027, 1, 1)), "https://app/trip/1", "view")
	assert "một chuyến đi" in mail["Subject"]
	assert not name.strip() or name.strip() not in mail.as_string()


def test_a_name_with_a_line_break_stays_one_line():
	mail = invite_message("a@x.com", OWNER, TripRequest("Đà\nLạt", 2, date(2027, 1, 1)), "https://app/trip/1", "view")
	assert mail["Subject"].endswith("chuyến Đà Lạt")


def test_gmail_gets_the_password_without_its_spaces(monkeypatch):
	seen = {}

	class Server:
		def __init__(self, host, port, timeout):
			seen["host"] = (host, port)

		def __enter__(self):
			return self

		def __exit__(self, *_):
			return False

		def login(self, *who):
			seen["login"] = who

		def send_message(self, message):
			seen["from"] = message["From"]

	monkeypatch.setattr(invite_mail.smtplib, "SMTP_SSL", Server)
	mail = invite_message("a@x.com", OWNER, TripRequest("Huế", 2, date(2027, 1, 1)), "https://app/trip/1", "view")
	GmailMailer("app@gmail.com", "abcd efgh ijkl mnop").send(mail)
	assert seen["host"] == ("smtp.gmail.com", 465)
	assert seen["login"] == ("app@gmail.com", "abcdefghijklmnop")
	assert "app@gmail.com" in seen["from"]


def test_no_mail_without_both_settings(monkeypatch):
	for address, password, ready in (("", "", False), ("a@gmail.com", "", False), ("a@gmail.com", "x", True)):
		monkeypatch.setattr(deps, "get_settings", lambda: Settings(mail_address=address, mail_app_password=password))
		assert (deps.get_mailer() is not None) is ready
	assert "secret" not in repr(Settings(mail_app_password="secret"))
