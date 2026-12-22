"""Verify Supabase Auth access tokens."""

from dataclasses import dataclass

import jwt

ALLOWED_ALGORITHMS = ["ES256", "RS256"]


class InvalidToken(Exception):
	"""The token cannot be trusted."""


class AuthUnavailable(Exception):
	"""The signing keys cannot be loaded right now."""


@dataclass(frozen=True)
class User:
	id: str
	email: str


class JwksKeySource:
	"""Loads and caches the project's public signing keys."""

	def __init__(self, jwks_url: str) -> None:
		self._client = jwt.PyJWKClient(jwks_url, timeout=5)

	def signing_key(self, token: str):
		try:
			return self._client.get_signing_key_from_jwt(token).key
		except jwt.PyJWKClientConnectionError as error:
			raise AuthUnavailable() from error
		except jwt.PyJWTError as error:
			raise InvalidToken() from error


def verify_token(token: str, *, signing_key, issuer: str) -> User:
	try:
		claims = jwt.decode(
			token,
			signing_key,
			algorithms=ALLOWED_ALGORITHMS,
			audience="authenticated",
			issuer=issuer,
			options={"require": ["exp", "sub", "aud", "iss"]},
		)
	except (jwt.PyJWTError, TypeError, ValueError) as error:
		raise InvalidToken() from error
	email = str(claims.get("email") or "").strip().lower()
	if not email:
		raise InvalidToken()
	return User(id=str(claims["sub"]), email=email)
