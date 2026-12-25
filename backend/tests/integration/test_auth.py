import json

import pytest
from fastapi.testclient import TestClient

from downbeat.api.auth import MAX_ATTEMPTS
from downbeat.api.main import app
from downbeat.db.models import User

pytestmark = pytest.mark.integration

ANA = {"email": "ana@tests.example.com", "password": "correct horse"}


def test_register_login_and_me(api, db):
    client = api("ana")
    me = client.get("/auth/me").json()
    assert me["email"] == ANA["email"]
    assert me["role"] == "user"
    stored = db.query(User).filter_by(email=ANA["email"]).one().password_hash
    assert stored.startswith("$argon2id$")


def test_email_is_unique_in_any_case(api):
    api("ana")
    again = api().post("/auth/register", json=ANA | {"email": "ANA@tests.example.com"})
    assert again.status_code == 409


@pytest.mark.parametrize("change", [{"password": "short"}, {"email": "no-at-sign"}])
def test_register_checks_the_input(api, change):
    assert api().post("/auth/register", json=ANA | change).status_code == 422


def test_wrong_input_is_not_sent_back(api):
    for password in ("secret", "\ud800 half a character"):
        # JSON can hold half a character, but UTF-8, which we answer in, cannot.
        body = json.dumps(ANA | {"password": password})
        response = api().post(
            "/auth/register", content=body, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "password"]
        assert password not in response.text


def test_a_huge_request_is_refused(api):
    # The body comes in parts and without a length, so only counting them helps.
    parts = (b"x" * 10_000 for _ in range(20))
    headers = {"Content-Type": "application/json"}
    assert api().post("/auth/login", content=parts, headers=headers).status_code == 413


def test_nobody_can_register_as_admin(api):
    created = api().post("/auth/register", json=ANA | {"role": "admin"})
    assert created.json()["role"] == "user"


def test_web_login_keeps_the_tokens_away_from_javascript(api):
    api("ana")
    response = api().post("/auth/login", json=ANA)
    assert response.json() == {"access_token": None, "refresh_token": None}
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 2
    for cookie in cookies:
        assert "HttpOnly" in cookie
        assert "Secure" in cookie
        assert "SameSite=strict" in cookie


def test_mobile_login_uses_a_bearer_token(api):
    api("ana")
    client = api()
    response = client.post("/auth/login", json=ANA | {"client": "mobile"})
    assert "set-cookie" not in response.headers
    tokens = response.json()

    def me(token):
        return client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert me(tokens["access_token"]).status_code == 200
    assert me(tokens["refresh_token"]).status_code == 401  # only good for /auth/refresh
    new = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).json()
    assert me(new["access_token"]).status_code == 200
    refused = client.post("/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert refused.status_code == 401


def test_web_refresh_and_logout(api):
    client = api("ana")
    client.cookies.delete("access_token")
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/refresh").status_code == 200
    assert client.get("/auth/me").status_code == 200
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/refresh").status_code == 401


def test_wrong_email_and_wrong_password_look_the_same(api):
    api("ana")
    wrong_password = api().post("/auth/login", json=ANA | {"password": "wrong"})
    wrong_email = api().post("/auth/login", json=ANA | {"email": "bob@tests.example.com"})
    assert wrong_password.status_code == wrong_email.status_code == 401
    assert wrong_password.json() == wrong_email.json()


def test_too_many_attempts_are_stopped(api):
    api("ana")
    client = api()
    for _ in range(MAX_ATTEMPTS):
        assert client.post("/auth/login", json=ANA | {"password": "wrong"}).status_code == 401
    assert client.post("/auth/login", json=ANA).status_code == 429  # even the right password


def test_a_deleted_account_is_logged_out_at_once(api, sessions):
    client = api("ana")
    with sessions() as session:
        session.query(User).filter_by(email=ANA["email"]).delete()
        session.commit()
    assert client.get("/auth/me").status_code == 401


def test_the_api_does_not_start_with_the_example_secret(monkeypatch):
    monkeypatch.setattr("downbeat.core.settings.settings.jwt_secret", "change-me")
    with pytest.raises(RuntimeError, match="JWT_SECRET"), TestClient(app):
        pass
