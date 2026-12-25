"""Checks shared by the endpoints: who is logged in, their role, and which tracks they may see.

There are three roles. A guest is anyone without a valid token and can only register and log
in. A user sees their own tracks and the library. An admin sees everything.
"""

from pathlib import Path as FilePath
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Path
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from downbeat.api.schemas import MAX_ID
from downbeat.core.security import read_token
from downbeat.db.models import Mix, Track, User
from downbeat.db.session import get_db

# "function": give the connection back before the response is sent. Otherwise 10 people who
# listen to a track on a slow network would use up all connections.
Db = Annotated[Session, Depends(get_db, scope="function")]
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


def usable_track(track: Annotated[Track, Depends(visible_track)], user: CurrentUser) -> Track:
    """A track for the user's own crates and likes: from the library, or their own.

    An admin can see everyone's uploads, but must not keep them after losing that role.
    """
    if track.owner_id not in (None, user.id):
        raise HTTPException(404, "Track not found")
    return track


def visible_mix(mix_id: Id, db: Db, user: CurrentUser) -> Mix:
    mix = db.get(Mix, mix_id)
    if mix is None or (mix.user_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Mix not found")
    return mix


def existing(path: FilePath) -> FilePath:
    """The files can be gone while the database still knows the track, like on a new computer."""
    if not path.is_file():
        raise HTTPException(404, "The file is missing on the server")
    return path


def sound(path: FilePath, filename: str | None = None) -> FileResponse:
    """A sound file. It answers Range requests, so a player can jump around.

    The browser must not keep a copy, or the next person who logs in there could still open it.
    """
    return FileResponse(existing(path), filename=filename, headers={"Cache-Control": "no-store"})


VisibleTrack = Annotated[Track, Depends(visible_track)]
UsableTrack = Annotated[Track, Depends(usable_track)]
VisibleMix = Annotated[Mix, Depends(visible_mix)]
