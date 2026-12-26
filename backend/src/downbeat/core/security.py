"""Password hashing, login tokens, and encryption of the tokens we get from Spotify and TIDAL.

Passwords are stored as argon2 hashes. argon2 is slow and needs a lot of memory on purpose,
so a stolen database can't be searched for passwords quickly.

A login token is a JWT: the user's id, the token type and an expiry time, signed with
JWT_SECRET. Anyone can read a JWT, but nobody can change it without the secret.
"""

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from threading import Semaphore

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from downbeat.core.settings import settings

ALGORITHM = "HS256"
# The access token is sent with every request, so it is short. The refresh token is only used
# to get a new access token.
LIFETIME = {"access": timedelta(hours=1), "refresh": timedelta(days=14)}
MIN_SECRET_LENGTH = 32

hasher = PasswordHasher()
few_at_once = Semaphore(4)  # one hash needs 64 MB, so many logins at once would fill the memory
# Checked when the email is unknown, so that a wrong email takes as long as a wrong password.
UNKNOWN_USER_HASH = hasher.hash("no such user")


def check_secret() -> None:
    """Refuse to start with the example secret: it is public, so anyone could sign tokens."""
    if len(settings.jwt_secret) < MIN_SECRET_LENGTH:
        raise RuntimeError("Set JWT_SECRET in .env. Generate one with: openssl rand -hex 32")


def hash_password(password: str) -> str:
    with few_at_once:
        return hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        with few_at_once:
            hasher.verify(password_hash or UNKNOWN_USER_HASH, password)
    except VerifyMismatchError:
        return False
    return password_hash is not None


def create_token(user_id: int, kind: str) -> str:
    expires = datetime.now(UTC) + LIFETIME[kind]
    claims = {"sub": str(user_id), "type": kind, "exp": expires}
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)


def read_token(token: str, kind: str) -> int | None:
    """The user id in the token, or None if it is changed, expired or of the other type."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "type", "exp"]},
        )
    except (jwt.InvalidTokenError, UnicodeEncodeError):  # the second: not even normal text
        return None
    return int(claims["sub"]) if claims["type"] == kind else None


def fernet() -> Fernet:
    """Encrypts with a key made from JWT_SECRET, so there is no second secret to look after.

    The words in front give another key than the one that signs our own login tokens.
    """
    key = hashlib.sha256(b"streaming tokens:" + settings.jwt_secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(text: str) -> str:
    return fernet().encrypt(text.encode()).decode()


def decrypt(encrypted: str) -> str | None:
    """The text, or None if it was encrypted with another JWT_SECRET."""
    try:
        return fernet().decrypt(encrypted).decode()
    except InvalidToken:
        return None
