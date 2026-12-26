"""The mail that tells somebody they were invited to a trip. It is sent from the app's own Gmail address."""

from email.message import EmailMessage
from email.utils import formataddr
from html import escape
import logging
import re
import smtplib
from typing import Literal, Protocol

from travel_agent.models.trip_request import TripRequest
from travel_agent.services.usage_service import DailyLimits

logger = logging.getLogger(__name__)

APP_NAME = "Đi đây đi đó"
_HOST, _PORT = "smtp.gmail.com", 465
_TIMEOUT = 10
_MAX_NAME = 60
# A trip can be called anything, and the app must not carry an advertisement or a link of somebody else.
_LOOKS_LIKE_A_LINK = re.compile(r"https?:|www\.|\w\.\w{2,}|[/@<>]|\d{7,}", re.IGNORECASE)


class Mailer(Protocol):
	def send(self, message: EmailMessage) -> None: ...


class GmailMailer:
	def __init__(self, address: str, app_password: str) -> None:
		self.address = address
		# Google shows it in four groups with spaces.
		self._password = "".join(app_password.split())

	def send(self, message: EmailMessage) -> None:
		message["From"] = formataddr((APP_NAME, self.address))
		with smtplib.SMTP_SSL(_HOST, _PORT, timeout=_TIMEOUT) as server:
			server.login(self.address, self._password)
			server.send_message(message)


def _trip_name(request: TripRequest) -> str:
	name = " ".join(request.destination.split())
	return "" if not name or len(name) > _MAX_NAME or _LOOKS_LIKE_A_LINK.search(name) else name


def invite_message(to: str, inviter: str, request: TripRequest, link: str, role: Literal["view", "edit"]) -> EmailMessage:
	name = _trip_name(request)
	trip = f"chuyến {name}" if name else "một chuyến đi"
	when = f"{request.num_days} ngày, từ {request.start_date:%d/%m/%Y}"
	what = "xem và cùng chỉnh sửa" if role == "edit" else "xem"
	sign_in = f"Đăng nhập Google bằng đúng email {to} để mở được chuyến."
	unknown = "Không quen người này? Bạn cứ bỏ qua thư, không cần làm gì."

	message = EmailMessage()
	message["To"] = to
	message["Reply-To"] = inviter
	message["Subject"] = f"{inviter} mời bạn {what} {trip}"
	message.set_content(f"{inviter} mời bạn {what} {trip} ({when}).\n\nMở chuyến: {link}\n\n{sign_in}\n\n{unknown}\n\n{APP_NAME}\n")
	message.add_alternative(
		f"""<!doctype html>
<html lang="vi"><body style="margin:0;padding:24px 12px;background:#e4ecf3;font-family:Arial,sans-serif;color:#1c2733">
<div style="max-width:480px;margin:0 auto;padding:28px;background:#ffffff;border-radius:14px">
<p style="margin:0 0 20px;font-weight:bold;color:#0b4a9e">{APP_NAME}</p>
<h1 style="margin:0 0 8px;font-size:24px;line-height:1.3">Mời bạn {what} {escape(trip)}</h1>
<p style="margin:0 0 4px;font-size:16px;line-height:1.5">{when}</p>
<p style="margin:0 0 24px;font-size:16px;line-height:1.5">Người mời: {escape(inviter)}</p>
<p style="margin:0 0 24px"><a href="{escape(link)}" style="display:inline-block;padding:13px 24px;background:#0b4a9e;color:#ffffff;border-radius:8px;font-size:16px;font-weight:bold;text-decoration:none">Mở chuyến đi</a></p>
<p style="margin:0 0 8px;font-size:14px;line-height:1.5">{escape(sign_in)}</p>
<p style="margin:0;font-size:14px;line-height:1.5;color:#52616f">{unknown}</p>
</div></body></html>""",
		subtype="html",
	)
	return message


def _may_send(limits: DailyLimits, inviter: str, to: str) -> bool:
	"""One person cannot send many, nobody gets many, and all together stay under what Gmail allows."""
	taken = []
	for kind, who in (("invite", inviter), ("invited", to), ("invites", "all")):
		if not limits.take(kind, who, must_count=True):
			for earlier in taken:
				limits.give_back(*earlier)
			return False
		taken.append((kind, who))
	return True


def send_invites(
	mailer: Mailer, limits: DailyLimits, inviter: str, request: TripRequest, link: str, people: dict[str, str]
) -> list[str]:
	"""Who got a mail. The invitation itself is saved already and stands without one."""
	sent = []
	for to, role in people.items():
		try:
			if not _may_send(limits, inviter, to):
				continue
			mailer.send(invite_message(to, inviter, request, link, role))
		except Exception as error:
			# The addresses stay out of the log.
			logger.warning("invitation mail failed: %s", type(error).__name__)
			continue
		sent.append(to)
	return sent
