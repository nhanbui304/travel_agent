import time

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import jwt
import pytest

from travel_agent.api import deps
from travel_agent.api.app import app
from travel_agent.api.auth import AuthUnavailable

ISSUER = "https://project.supabase.co/auth/v1"
KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


class FakeKeys:
	def signing_key(self, token):
		return KEY.public_key()


class DownKeys:
	def signing_key(self, token):
		raise AuthUnavailable()


def make_token(key=KEY, algorithm="ES256", drop=(), **changes):
	claims = {
		"sub": "user-1",
		"email": "A@Gmail.com",
		"aud": "authenticated",
		"iss": ISSUER,
		"exp": int(time.time()) + 600,
		**changes,
	}
	for name in drop:
		claims.pop(name)
	return jwt.encode(claims, key, algorithm=algorithm)


@pytest.fixture
def client():
	app.dependency_overrides[deps.get_key_source] = FakeKeys
	app.dependency_overrides[deps.get_issuer] = lambda: ISSUER
	yield TestClient(app)
	app.dependency_overrides.clear()


def me(client, token):
	return client.get("/api/me", headers={"Authorization": f"Bearer {token}"})


def test_valid_token_returns_lowercase_email(client):
	response = me(client, make_token())
	assert response.status_code == 200
	assert response.json() == {"email": "a@gmail.com"}


def test_me_without_token_is_401(client):
	response = client.get("/api/me")
	assert response.status_code == 401
	assert response.json()["detail"] == "Bạn cần đăng nhập."


BAD_TOKENS = {
	"expired": lambda: make_token(exp=int(time.time()) - 600),
	"wrong_issuer": lambda: make_token(iss="https://other.supabase.co/auth/v1"),
	"wrong_audience": lambda: make_token(aud="anon"),
	"other_key": lambda: make_token(key=OTHER_KEY),
	"hs256": lambda: make_token(key="x" * 40, algorithm="HS256"),
	"alg_none": lambda: make_token(key=None, algorithm="none"),
	"no_exp": lambda: make_token(drop=["exp"]),
	"no_email": lambda: make_token(drop=["email"]),
	"empty_email": lambda: make_token(email=""),
	"garbage": lambda: "not-a-token",
}


@pytest.mark.parametrize("name", BAD_TOKENS)
def test_bad_token_is_401(client, name):
	assert me(client, BAD_TOKENS[name]()).status_code == 401


def test_wrong_scheme_is_401(client):
	assert client.get("/api/me", headers={"Authorization": "Basic abc"}).status_code == 401


def test_jwks_unreachable_is_503(client):
	app.dependency_overrides[deps.get_key_source] = DownKeys
	assert me(client, make_token()).status_code == 503


@pytest.mark.parametrize("token", ["not-a-token", "a.b.c"])
def test_real_key_source_rejects_garbage_without_network(token):
	from travel_agent.api.auth import InvalidToken, JwksKeySource

	with pytest.raises(InvalidToken):
		JwksKeySource("http://127.0.0.1:9/jwks.json").signing_key(token)


def test_real_key_source_reports_unreachable_server():
	from travel_agent.api.auth import JwksKeySource

	token = jwt.encode({"sub": "x"}, KEY, algorithm="ES256", headers={"kid": "k1"})
	with pytest.raises(AuthUnavailable):
		JwksKeySource("http://127.0.0.1:9/jwks.json").signing_key(token)
