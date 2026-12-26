"""Connections to Spotify and TIDAL, and the playlists there. See downbeat.streaming.

The login goes through three places:
1. POST /connections/{service} gives the web app the address of the service's login page.
2. The service sends the browser to GET /connections/callback. Spotify refuses "localhost" as
   the address to return to, and our login cookie belongs to localhost. So here nobody is logged
   in, and we only pass the code on to the web app.
3. The web app sends the code with the cookie to POST /connections/finish.
"""

import json
import logging
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from types import ModuleType
from typing import Annotated
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Path
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from redis.exceptions import LockError
from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from downbeat.api.deps import CurrentUser, Db
from downbeat.api.schemas import (
    ConnectionOut,
    FinishIn,
    LoginAddressOut,
    PlaylistOut,
    PlaylistSongOut,
    PlaylistSongsOut,
    Service,
)
from downbeat.core.security import decrypt, encrypt
from downbeat.core.settings import settings
from downbeat.db.models import Connection, Track
from downbeat.streaming import login, spotify, tidal
from downbeat.streaming.http import LoginExpired, not_answering, open_client
from downbeat.streaming.match import File, find_matches
from downbeat.worker.queue import redis

router = APIRouter(prefix="/connections", tags=["connections"])

SERVICES = {"spotify": spotify, "tidal": tidal}
LOGIN_TIME_S = 10 * 60  # how long the user may take on the login page
REFRESH_WAIT_S = 10  # how long to wait for another request that gets new tokens
REFRESH_LOCK_S = 60  # longer than a refresh takes, for when the server stops in the middle

PlaylistId = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,64}$")]  # it becomes part of a URL

# The server logs the address of every request, and in this one is the code from the service.
logging.getLogger("uvicorn.access").addFilter(
    lambda record: "/connections/callback" not in record.getMessage()
)


@router.get("")
def list_connections(db: Db, user: CurrentUser) -> list[ConnectionOut]:
    """Both services, also when they are not connected."""
    rows = db.scalars(select(Connection).where(Connection.user_id == user.id))
    connected = {row.service: row for row in rows}
    return [describe(service, connected.get(service)) for service in SERVICES]


@router.get("/callback", response_class=RedirectResponse, status_code=302)
def callback(code: str | None = None, state: str | None = None, error: str | None = None) -> str:
    """The service sends the browser here after the login. `error`: the user said no."""
    values = {"code": code, "state": state, "error": error}
    query = urlencode({key: value for key, value in values.items() if value})
    # Always to our own web app: nothing from the request can change where this leads.
    return f"{settings.web_url}/connections?{query}"


# Before /{service}, or "finish" would be taken for the name of a service.
@router.post("/finish")
def finish(body: FinishIn, db: Db, user: CurrentUser) -> ConnectionOut:
    """Swap the code for tokens and store them. Connecting again replaces the old ones."""
    user_id = user.id
    db.commit()  # gives the database connection back, because the service can be slow
    # Read and deleted in one step, so a state works only once.
    saved = json.loads(redis.getdel(f"connect:{body.state}") or "{}")
    # Without the check of the user, someone could send you a link with their own state and code,
    # and your DownBeat account would be connected to theirs.
    if saved.get("user_id") != user_id:
        raise HTTPException(400, "This login is too old or not yours, try again")
    service = SERVICES[saved["service"]]
    tokens = login.first_tokens(service, body.code, saved["verifier"])
    with service_client(service, tokens) as client:
        # Postgres can't store a NUL character.
        account = service.account_name(client).replace("\0", "")[:200]
    values = {"account": account, "tokens": encrypt(tokens)}
    key = {"user_id": user_id, "service": saved["service"]}
    row = db.scalar(
        insert(Connection)
        .values(**key, **values)
        .on_conflict_do_update(index_elements=list(key), set_=values)
        .returning(Connection)
    )
    db.commit()
    return describe(saved["service"], row)


@router.post("/{service}")
def start(service: Service, user: CurrentUser) -> LoginAddressOut:
    """The address of the service's login page. It works for LOGIN_TIME_S."""
    check_available(service)
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    saved = {"user_id": user.id, "service": service, "verifier": verifier}
    redis.set(f"connect:{state}", json.dumps(saved), ex=LOGIN_TIME_S)
    return LoginAddressOut(url=login.login_address(SERVICES[service], state, verifier))


@router.delete("/{service}", status_code=204)
def disconnect(service: Service, db: Db, user: CurrentUser) -> None:
    """Forget the account and its tokens. Crates made from its playlists stay."""
    db.execute(
        delete(Connection).where(Connection.user_id == user.id, Connection.service == service)
    )
    db.commit()


@router.get("/{service}/playlists")
def list_playlists(service: Service, db: Db, user: CurrentUser) -> list[PlaylistOut]:
    with connected_client(db, user.id, service) as client:
        playlists = SERVICES[service].list_playlists(client)
    return [PlaylistOut(**vars(playlist)) for playlist in playlists]


@router.get("/{service}/playlists/{playlist_id}/songs")
def list_songs(
    service: Service, playlist_id: PlaylistId, db: Db, user: CurrentUser
) -> PlaylistSongsOut:
    """The songs of a playlist, each with the track of ours that is probably the same."""
    user_id = user.id
    with connected_client(db, user_id, service) as client:
        songs, cut_off = SERVICES[service].list_songs(client, playlist_id)
    matches = find_matches(songs, load_files(db, user_id))
    ids = {match.track_id for match in matches if match.track_id}
    tracks = {track.id: track for track in db.scalars(select(Track).where(Track.id.in_(ids)))}
    out = [
        PlaylistSongOut(
            title=song.title,
            artist=", ".join(song.artists),
            duration_s=song.duration_s,
            url=song.url,
            match=match.kind,
            reason=match.reason,
            track=tracks.get(match.track_id),
        )
        for song, match in zip(songs, matches, strict=True)
    ]
    return PlaylistSongsOut(songs=out, cut_off=cut_off)


def check_available(service: Service) -> None:
    module = SERVICES[service]
    if not login.client_id(module):
        setting = module.CLIENT_ID_SETTING.upper()
        raise HTTPException(409, f"{module.NAME} is not set up here, {setting} is empty in .env")


def describe(service: Service, row: Connection | None) -> ConnectionOut:
    status = "off"
    if row:
        status = "on" if row.tokens and decrypt(row.tokens) else "expired"
    return ConnectionOut(
        service=service,
        available=bool(login.client_id(SERVICES[service])),
        status=status,
        account=row.account if row else None,
    )


@contextmanager
def service_client(service: ModuleType, tokens: str) -> Iterator[httpx.Client]:
    """All requests for names, playlists and songs are made in here. An answer that isn't in the
    form we know counts as no answer."""
    try:
        with open_client(service.API_URL, login.access_token(tokens)) as client:
            yield client
    except (KeyError, TypeError, AttributeError, ValidationError):
        raise not_answering(service.NAME) from None


@contextmanager
def connected_client(db: Session, user_id: int, service: Service) -> Iterator[httpx.Client]:
    """A client that is logged in as the user. No database connection is held while it is used."""
    check_available(service)
    encrypted = valid_tokens(db, user_id, service)
    try:
        with service_client(SERVICES[service], decrypt(encrypted)) as client:
            yield client
    except LoginExpired:
        replace_tokens(db, user_id, service, encrypted, None)
        raise


def valid_tokens(db: Session, user_id: int, service: Service) -> str:
    """The encrypted tokens of the user, with an access token that is still valid for a while."""
    encrypted = read_tokens(db, user_id, service)
    if not login.needs_refresh(decrypt(encrypted)):
        return encrypted
    # A refresh token can often be used only once, so of two requests at the same time the second
    # has to wait and then finds the new tokens. The lock is in Redis and not on the row in the
    # database, because that would keep a database connection while we wait for the service.
    lock = redis.lock(
        f"refresh:{user_id}:{service}", timeout=REFRESH_LOCK_S, blocking_timeout=REFRESH_WAIT_S
    )
    try:
        with lock:
            encrypted = read_tokens(db, user_id, service)
            if login.needs_refresh(decrypt(encrypted)):
                encrypted = refresh_tokens(db, user_id, service, encrypted)
            return encrypted
    except LockError:  # waited too long
        raise not_answering(SERVICES[service].NAME) from None


def read_tokens(db: Session, user_id: int, service: Service) -> str:
    """The encrypted tokens as they are now. Gives the database connection back."""
    row = db.execute(
        select(Connection.tokens).where(
            Connection.user_id == user_id, Connection.service == service
        )
    ).first()
    db.commit()
    if row is None:
        raise HTTPException(409, f"Connect {SERVICES[service].NAME} first")
    if not row.tokens or decrypt(row.tokens) is None:
        raise LoginExpired(SERVICES[service].NAME)
    return row.tokens


def refresh_tokens(db: Session, user_id: int, service: Service, old: str) -> str:
    try:
        new = encrypt(login.refresh(SERVICES[service], decrypt(old)))
    except LoginExpired:
        replace_tokens(db, user_id, service, old, None)
        raise
    replace_tokens(db, user_id, service, old, new)
    return new


def replace_tokens(db: Session, user_id: int, service: Service, old: str, new: str | None) -> None:
    """Only if the old ones are still there: when the user disconnected or logged in again in the
    meantime, that counts. Without tokens the card says that the login expired."""
    row = Connection.user_id == user_id, Connection.service == service
    db.execute(update(Connection).where(*row, Connection.tokens == old).values(tokens=new))
    db.commit()


def load_files(db: Session, user_id: int) -> list[File]:
    """What a song can match: the user's own tracks and the library. Also for admins, because
    only these can go into a crate. Only the columns that we compare are read."""
    columns = Track.id, Track.title, Track.artist, Track.isrc, Track.duration_s
    usable = or_(Track.owner_id == user_id, Track.owner_id.is_(None))
    # The user's own tracks first, so they win when two are equally good.
    own_first = Track.owner_id.is_(None), Track.id
    rows = db.execute(select(*columns).where(usable, Track.status != "failed").order_by(*own_first))
    return [File(*row) for row in rows]
