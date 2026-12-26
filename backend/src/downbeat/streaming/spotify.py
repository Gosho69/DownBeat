"""Playlists from the Spotify Web API (https://developer.spotify.com/documentation/web-api)."""

import httpx

from downbeat.streaming import MAX_PLAYLISTS, MAX_SONGS, NO_NAME, Playlist, Song
from downbeat.streaming.http import get

NAME = "Spotify"
CLIENT_ID_SETTING = "spotify_client_id"
LOGIN_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API_URL = "https://api.spotify.com/v1"
SCOPES = "playlist-read-private playlist-read-collaborative"

NOT_ON_THE_LIST = {
    403: "This Spotify account is not on DownBeat's user list. "
    "The owner of the Spotify app has to add it under User Management."
}
# Spotify keeps its own playlists, like Discover Weekly, away from apps like ours.
NOT_SHARED = dict.fromkeys((403, 404), "Spotify doesn't share the songs of this playlist")

PLAYLISTS_PER_PAGE = 50
SONGS_PER_PAGE = 100


def account_name(client: httpx.Client) -> str:
    me = get(client, NAME, "/me", messages=NOT_ON_THE_LIST)
    return me.get("display_name") or me["id"]


def list_playlists(client: httpx.Client) -> list[Playlist]:
    playlists = []
    for offset in range(0, MAX_PLAYLISTS, PLAYLISTS_PER_PAGE):
        params = {"limit": PLAYLISTS_PER_PAGE, "offset": offset}
        page = get(client, NAME, "/me/playlists", params, NOT_ON_THE_LIST)
        for item in page["items"]:
            if item:  # Spotify sends null for a playlist that it can't show
                # "tracks" is the old name of "items"
                count = item.get("items") or item.get("tracks") or {}
                url = (item.get("external_urls") or {}).get("spotify")
                name = item.get("name") or NO_NAME
                playlists.append(Playlist(item["id"], name, count.get("total"), url))
        if not page.get("next"):
            break
    return playlists


def list_songs(client: httpx.Client, playlist_id: str) -> tuple[list[Song], bool]:
    """The first songs of a playlist, and whether it has more."""
    songs = []
    for offset in range(0, MAX_SONGS, SONGS_PER_PAGE):
        params = {"limit": SONGS_PER_PAGE, "offset": offset}
        page = get(client, NAME, f"/playlists/{playlist_id}/items", params, NOT_SHARED)
        for entry in page["items"]:
            # null for a song that is gone, "track" is the old name of "item"
            item = entry and (entry.get("item") or entry.get("track"))
            if item and item.get("type") == "track":  # not a podcast episode
                songs.append(read_song(item))
        if not page.get("next"):
            return songs, False
    return songs, True


def read_song(item: dict) -> Song:
    length = item.get("duration_ms")
    return Song(
        title=item.get("name") or NO_NAME,
        artists=[a["name"] for a in item.get("artists") or [] if a.get("name")],
        duration_s=length / 1000 if length else None,
        isrc=(item.get("external_ids") or {}).get("isrc"),
        url=(item.get("external_urls") or {}).get("spotify"),
    )
