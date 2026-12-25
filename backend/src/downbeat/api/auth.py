"""Accounts and login.

The web app keeps its tokens in httpOnly cookies, which JavaScript can't read, so a script
injected into the page can't steal them. SameSite=strict stops other websites from sending
requests with them. The mobile app gets the tokens in the response and stores them itself.
"""

from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from downbeat.api.deps import CurrentUser, Db
from downbeat.api.schemas import LoginIn, RefreshIn, RegisterIn, TokensOut, UserOut
from downbeat.core.security import (
    LIFETIME,
    create_token,
    hash_password,
    read_token,
    verify_password,
)
from downbeat.core.settings import settings
from downbeat.db.models import User
from downbeat.worker.queue import redis

router = APIRouter(prefix="/auth", tags=["auth"])

MAX_ATTEMPTS = 10
ATTEMPT_WINDOW_S = 15 * 60


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Db) -> UserOut:
    user = User(email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # the email column is unique
        raise HTTPException(409, "This email already has an account") from None
    return user


@router.post("/login")
def login(body: LoginIn, response: Response, db: Db) -> TokensOut:
    attempts_key = f"login:{body.email}"
    if count_attempt(attempts_key) > MAX_ATTEMPTS:
        raise HTTPException(429, "Too many attempts, try again in 15 minutes")
    user = db.scalar(select(User).where(User.email == body.email))
    db.close()  # gives the connection back, because checking the password is slow
    if not verify_password(body.password, user.password_hash if user else None):
        raise HTTPException(401, "Wrong email or password")
    redis.delete(attempts_key)
    return give_tokens(user.id, response, as_cookies=body.client == "web")


@router.post("/refresh")
def refresh(
    response: Response,
    db: Db,
    body: RefreshIn | None = None,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> TokensOut:
    """New tokens for a valid refresh token, from the body (mobile) or the cookie (web)."""
    token = body.refresh_token if body else refresh_token
    user_id = read_token(token, "refresh") if token else None
    if user_id is None or db.get(User, user_id) is None:
        raise HTTPException(401, "Please log in")
    return give_tokens(user_id, response, as_cookies=body is None)


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    """Deletes the cookies. The mobile app deletes its own stored tokens."""
    for kind in LIFETIME:
        response.delete_cookie(
            f"{kind}_token", secure=settings.cookie_secure, httponly=True, samesite="strict"
        )


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return user


def count_attempt(key: str) -> int:
    """Count a login attempt in Redis. The counter disappears after ATTEMPT_WINDOW_S."""
    with redis.pipeline() as pipe:  # both commands run together
        pipe.set(key, 0, ex=ATTEMPT_WINDOW_S, nx=True)  # only if there is no counter yet
        pipe.incr(key)
        return pipe.execute()[1]


def give_tokens(user_id: int, response: Response, as_cookies: bool) -> TokensOut:
    tokens = {f"{kind}_token": create_token(user_id, kind) for kind in LIFETIME}
    if not as_cookies:
        return TokensOut(**tokens)
    for kind, lifetime in LIFETIME.items():
        response.set_cookie(
            f"{kind}_token",
            tokens[f"{kind}_token"],
            max_age=int(lifetime.total_seconds()),
            secure=settings.cookie_secure,
            httponly=True,
            samesite="strict",
        )
    return TokensOut()
