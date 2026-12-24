"""Checks shared by the endpoints: who is logged in, their role, and which tracks they may see.

There are three roles. A guest is anyone without a valid token and can only register and log
in. A user sees their own tracks and the library. An admin sees everything.
"""

from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from downbeat.api.schemas import MAX_ID
from downbeat.core.security import read_token
from downbeat.db.models import Mix, Track, User
from downbeat.db.session import get_db

Db = Annotated[Session, Depends(get_db)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def current_user(
    db: Db, bearer: Bearer, access_token: Annotated[str | None, Cookie()] = None
) -> User:
    """The logged-in user. Mobile sends a Bearer header, the web app sends a cookie."""
    token = bearer.credentials if bearer else access_token
    user_id = read_token(token, "access") if token else None
    # The user is loaded every time, so a changed role or a deleted account counts at once.
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(401, "Please log in")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Only for admins")
    return user


def find_track(db: Session, user: User, track_id: int) -> Track:
    """The track, if this user may see it.

    Someone else's track gives 404 like a missing one, so nobody can find out which ids exist.
    """
    track = db.get(Track, track_id)
    if track is None or (track.owner_id not in (None, user.id) and user.role != "admin"):
        raise HTTPException(404, "Track not found")
    return track


Id = Annotated[int, Path(ge=1, le=MAX_ID)]


def visible_track(track_id: Id, db: Db, user: CurrentUser) -> Track:
    return find_track(db, user, track_id)


def visible_mix(mix_id: Id, db: Db, user: CurrentUser) -> Mix:
    mix = db.get(Mix, mix_id)
    if mix is None or (mix.user_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Mix not found")
    return mix


VisibleTrack = Annotated[Track, Depends(visible_track)]
VisibleMix = Annotated[Mix, Depends(visible_mix)]
