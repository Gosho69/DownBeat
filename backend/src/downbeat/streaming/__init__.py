"""Playlists from Spotify and TIDAL, compared with the user's own songs.

    http.py              one request to a service, and what can go wrong with it
    login.py             the login (OAuth 2 with PKCE), the same for both services
    spotify.py tidal.py  addresses, account name, playlists and songs of each service
    match.py             finds our track for a song, with plain rules

The services don't allow a copy of their data or training on it. So playlists and songs are read
when the user opens the page, and nothing about them is stored or logged.
"""

from pydantic.dataclasses import dataclass  # it also checks the types

MAX_PLAYLISTS = 200
MAX_SONGS = 200  # per playlist, and also the most that a crate can hold
NO_NAME = "Untitled"


@dataclass
class Playlist:
    id: str
    name: str
    n_songs: int | None
    url: str | None


@dataclass
class Song:
    title: str  # with the version, like "One More Time (Radio Edit)"
    artists: list[str]
    duration_s: float | None
    isrc: str | None
    url: str | None
