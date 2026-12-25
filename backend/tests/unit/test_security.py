from datetime import timedelta

import jwt
import pytest

from downbeat.core import security
from downbeat.core.settings import settings


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "a secret for the tests, long enough")


def test_password_hash():
    hashed = security.hash_password("correct horse")
    assert hashed != security.hash_password("correct horse")  # a new salt every time
    assert security.verify_password("correct horse", hashed)
    assert not security.verify_password("wrong", hashed)


def test_unknown_user_never_gets_in():
    assert not security.verify_password("no such user", None)


def test_token_round_trip():
    token = security.create_token(7, "access")
    assert security.read_token(token, "access") == 7
    assert security.read_token(token, "refresh") is None


def test_expired_token(monkeypatch):
    monkeypatch.setitem(security.LIFETIME, "access", timedelta(seconds=-1))
    assert security.read_token(security.create_token(7, "access"), "access") is None


def test_forged_tokens():
    claims = {"sub": "7", "type": "access", "exp": 9999999999}
    other_secret = jwt.encode(claims, "some other secret that is long too", algorithm="HS256")
    unsigned = jwt.encode(claims, None, algorithm="none")
    for token in [other_secret, unsigned, "nonsense", "\ud800"]:
        assert security.read_token(token, "access") is None
