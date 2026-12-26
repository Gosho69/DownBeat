"""Playlists from the TIDAL API (https://developer.tidal.com, the format is JSON:API).

A JSON:API answer has the things we asked for in "data", and the things they point to, like the
artists of a song, in "included". Each has a type, an id, attributes and relationships.
"""

import re
from urllib.parse import parse_qs, urlsplit

import httpx

from downbeat.streaming import MAX_PLAYLISTS, MAX_SONGS, NO_NAME, Playlist, Song
from downbeat.streaming.http import get

NAME = "TIDAL"
CLIENT_ID_SETTING = "tidal_client_id"
LOGIN_URL = "https://login.tidal.com/authorize"
TOKEN_URL = "https://auth.tidal.com/v1/oauth2/token"
API_URL = "https://openapi.tidal.com/v2"
SCOPES = "user.read playlists.read collection.read"

NOT_ALLOWED = {403: "TIDAL doesn't let this account use DownBeat"}
NOT_SHARED = dict.fromkeys((403, 404), "TIDAL doesn't share the songs of this playlist")

PER_PAGE = 20  # TIDAL decides this, and also accepts at most 20 ids in one request


def account_name(client: httpx.Client) -> str:
    user = get(client, NAME, "/users/me", messages=NOT_ALLOWED)["data"]
    return user["attributes"].get("username") or user["id"]


def list_playlists(client: httpx.Client) -> list[Playlist]:
    """The user's own playlists, then the ones of others that they saved."""
    saved = "/userCollectionPlaylists/me/relationships/items"
    sources = (
        ("/playlists", {"filter[owners.id]": "me"}),
        (saved, {"include": "items", "collectionView": "FLAT"}),  # FLAT: also those in folders
    )
    playlists = {}  # by id, because an own playlist can be saved too
    for path, params in sources:
        pages, _ = read_pages(client, path, params, MAX_PLAYLISTS // PER_PAGE, NOT_ALLOWED)
        for page in pages:
            for item in page["data"] + page.get("included", []):
                # The saved ones are only named in "data", with their attributes in "included".
                if item["type"] == "playlists" and item.get("attributes"):
                    playlists.setdefault(item["id"], read_playlist(item))
    return list(playlists.values())[:MAX_PLAYLISTS]


def list_songs(client: httpx.Client, playlist_id: str) -> tuple[list[Song], bool]:
    """The first songs of a playlist, and whether it has more."""
    path = f"/playlists/{playlist_id}/relationships/items"
    pages, cut_off = read_pages(client, path, {}, MAX_SONGS // PER_PAGE, NOT_SHARED)
    songs = []
    for page in pages:
        # The playlist only has ids, so the songs themselves are a second request.
        ids = [item["id"] for item in page["data"] if item["type"] == "tracks"]  # not videos
        if ids:
            params = {"filter[id]": ids, "include": "artists"}
            answer = get(client, NAME, "/tracks", params)
            names = {
                item["id"]: item["attributes"].get("name")
                for item in answer.get("included", [])
                if item["type"] == "artists" and item.get("attributes")
            }
            found = {track["id"]: read_song(track, names) for track in answer["data"]}
            # In the order of the playlist. A song that TIDAL no longer has is missing.
            songs += [found[track_id] for track_id in ids if track_id in found]
    return songs, cut_off


def read_pages(
    client: httpx.Client, path: str, params: dict, max_pages: int, messages: dict[int, str]
) -> tuple[list[dict], bool]:
    """The first pages of a list, and whether there are more."""
    pages = []
    for _ in range(max_pages):
        page = get(client, NAME, path, params, messages)
        pages.append(page)
        # Only the cursor is taken from the link to the next page. If we followed the link itself,
        # a wrong one could send the user's token to another server.
        link = page.get("links", {}).get("next") or ""
        cursor = parse_qs(urlsplit(link).query).get("page[cursor]")
        if not cursor:
            return pages, False
        params = params | {"page[cursor]": cursor[0]}
    return pages, True


def read_playlist(item: dict) -> Playlist:
    a = item["attributes"]
    name = a.get("name") or NO_NAME
    return Playlist(item["id"], name, a.get("numberOfTrackItems"), sharing_link(a))


def read_song(track: dict, artist_names: dict[str, str]) -> Song:
    a = track["attributes"]
    title, version = a.get("title") or NO_NAME, f"({a.get('version')})"
    # In brackets, so "Live" is not found in "Live Forever".
    if a.get("version") and version.lower() not in title.lower():
        title = f"{title} {version}"
    artists = track.get("relationships", {}).get("artists", {}).get("data") or []
    return Song(
        title=title,
        artists=[artist_names[x["id"]] for x in artists if artist_names.get(x["id"])],
        duration_s=seconds(a.get("duration")),
        isrc=a.get("isrc"),
        url=sharing_link(a),
    )


def sharing_link(attributes: dict) -> str | None:
    for link in attributes.get("externalLinks") or []:
        if link["meta"]["type"] == "TIDAL_SHARING":
            return link["href"]
    return None


def seconds(duration: str | None) -> float | None:
    """PT1H2M3S is 1 hour, 2 minutes and 3 seconds (ISO 8601)."""
    parts = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", duration or "")
    if not parts:
        return None
    hours, minutes, secs = (float(p or 0) for p in parts.groups())
    return hours * 3600 + minutes * 60 + secs or None
