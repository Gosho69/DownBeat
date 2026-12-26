"""Answers of Spotify and TIDAL, read without the network."""

import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from downbeat.core.settings import settings
from downbeat.streaming import Playlist, Song, login, spotify, tidal
from downbeat.streaming import http as streaming_http
from downbeat.streaming.http import LoginExpired, ServiceError, open_client


@pytest.fixture
def answer(monkeypatch):
    """answer(function) lets the function answer all requests. Returns the list of requests."""

    def set_up(respond):
        requests = []

        def handle(self, request):
            requests.append(request)
            response = respond(request)
            return (
                response
                if isinstance(response, httpx.Response)
                else httpx.Response(200, json=response)
            )

        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
        return requests

    return set_up


@pytest.fixture
def waits(monkeypatch):
    waited = []
    monkeypatch.setattr(streaming_http.time, "sleep", waited.append)
    return waited


def client(service=spotify):
    return open_client(service.API_URL, "the-token")


def spotify_song(name="One", **changes):
    song = {"type": "track", "name": name, "duration_ms": 215500,
            "artists": [{"name": "A"}, {"name": "B"}],
            "external_ids": {"isrc": "USRC17607839"},
            "external_urls": {"spotify": "https://open.spotify.com/track/1"}}  # fmt: skip
    return {"is_local": False, "item": song | changes}


def test_spotify_playlists_are_read_page_by_page(answer):
    first = {
        "id": "a",
        "name": "One",
        "external_urls": {"spotify": "https://s/a"},
        "items": {"total": 3},
    }
    old = {"id": "b", "name": "Two", "external_urls": {}, "tracks": {"total": 4}}

    def respond(request):
        if request.url.params["offset"] == "0":
            return {"items": [first, None], "next": "https://elsewhere.example.com/", "total": 3}
        return {"items": [old], "next": None, "total": 3}

    requests = answer(respond)
    found = spotify.list_playlists(client())
    assert found == [Playlist("a", "One", 3, "https://s/a"), Playlist("b", "Two", 4, None)]
    assert [str(r.url) for r in requests] == [
        f"https://api.spotify.com/v1/me/playlists?limit=50&offset={n}" for n in (0, 50)
    ]
    assert requests[0].headers["authorization"] == "Bearer the-token"


def test_spotify_songs_without_episodes_and_missing_ones(answer):
    local = spotify_song("Mine", artists=[{"name": ""}], external_ids={}, external_urls={})
    bare = {"track": {"type": "track", "name": "Bare"}}
    items = [spotify_song(), {"item": None}, None, spotify_song(type="episode"), local, bare]
    answer(lambda request: {"items": items, "next": None})
    songs, cut_off = spotify.list_songs(client(), "abc")
    assert songs == [
        Song("One", ["A", "B"], 215.5, "USRC17607839", "https://open.spotify.com/track/1"),
        Song("Mine", [], 215.5, None, None),
        Song("Bare", [], None, None, None),
    ]
    assert not cut_off


def test_names_that_are_missing(answer):
    answer(lambda request: {"items": [{"id": "a", "name": None}], "next": None})
    assert spotify.list_playlists(client()) == [Playlist("a", "Untitled", None, None)]
    assert spotify.read_song({"name": ""}) == Song("Untitled", [], None, None, None)
    assert tidal.read_playlist({"id": "a", "attributes": {}}).name == "Untitled"
    track = {
        "attributes": {"title": None},
        "relationships": {"artists": {"data": [{"id": "1"}, {"id": "2"}]}},
    }
    assert tidal.read_song(track, {"1": None, "2": "B"}) == Song(
        "Untitled", ["B"], None, None, None
    )


@pytest.mark.parametrize(
    "title, version, whole",
    [("Live Forever", "Live", "Live Forever (Live)"), ("One (live)", "Live", "One (live)"),
     ("One", None, "One"), ("One", "", "One")],
)  # fmt: skip
def test_the_version_of_a_tidal_song(title, version, whole):
    assert tidal.read_song({"attributes": {"title": title, "version": version}}, {}).title == whole


def test_long_spotify_lists_are_cut_off(answer):
    requests = answer(lambda request: {"items": [spotify_song()] * 100, "next": "more"})
    songs, cut_off = spotify.list_songs(client(), "abc")
    assert (len(songs), cut_off, len(requests)) == (200, True, 2)


def test_spotify_account_name(answer):
    answer(lambda request: {"display_name": None, "id": "ana"})
    assert spotify.account_name(client()) == "ana"


def tidal_playlist(id, name="One"):
    sharing = {"href": f"https://tidal.com/{id}", "meta": {"type": "TIDAL_SHARING"}}
    other = {"href": "https://other.example.com", "meta": {"type": "TIDAL_AUTOPLAY_WEB"}}
    attributes = {"name": name, "numberOfTrackItems": 3, "externalLinks": [other, sharing]}
    return {"id": id, "type": "playlists", "attributes": attributes}


def test_tidal_playlists_own_and_saved(answer):
    def respond(request):
        if request.url.path == "/v2/playlists":
            assert request.url.params["filter[owners.id]"] == "me"
            if "page[cursor]" not in request.url.params:
                link = "https://evil.example.com/playlists?page%5Bcursor%5D=a%2Bb"
                return {"data": [tidal_playlist("1")], "links": {"next": link}}
            assert request.url.params["page[cursor]"] == "a+b"
            return {"data": [tidal_playlist("2")], "links": {}}
        named = [{"id": id, "type": "playlists"} for id in "123"]
        return {"data": named, "included": [tidal_playlist("3"), tidal_playlist("1")], "links": {}}

    requests = answer(respond)
    playlists = tidal.list_playlists(client(tidal))
    assert [p.id for p in playlists] == ["1", "2", "3"]
    assert playlists[0] == Playlist("1", "One", 3, "https://tidal.com/1")
    # The token never goes to the server in the link.
    assert {r.url.host for r in requests} == {"openapi.tidal.com"}


def test_tidal_songs_keep_the_order_of_the_playlist(answer):
    def track(id, title, version, *artists):
        named = [{"id": a, "type": "artists"} for a in artists]
        attributes = {"title": title, "version": version, "duration": "PT2M58S", "isrc": "X"}
        return {"id": id, "type": "tracks", "attributes": attributes,
                "relationships": {"artists": {"data": named}}}  # fmt: skip

    def respond(request):
        if request.url.path == "/v2/tracks":
            assert request.url.params.get_list("filter[id]") == ["1", "2", "3"]
            people = [
                {"id": a, "type": "artists", "attributes": {"name": f"Artist {a}"}} for a in "ab"
            ]
            tracks = [
                track("3", "Three (Live)", "Live", "b", "a"),
                track("1", "One", "Dub", "gone"),
            ]
            return {"data": tracks, "included": people, "links": {}}
        items = [("1", "tracks"), ("9", "videos"), ("2", "tracks"), ("3", "tracks")]
        return {"data": [{"id": id, "type": kind} for id, kind in items], "links": {}}

    answer(respond)
    songs, cut_off = tidal.list_songs(client(tidal), "abc")
    assert songs == [
        Song("One (Dub)", [], 178.0, "X", None),
        Song("Three (Live)", ["Artist b", "Artist a"], 178.0, "X", None),
    ]
    assert not cut_off


def test_long_tidal_lists_are_cut_off(answer):
    page = {"data": [], "links": {"next": "/playlists/abc/relationships/items?page[cursor]=x"}}
    requests = answer(lambda request: page)
    assert tidal.list_songs(client(tidal), "abc") == ([], True)
    assert len(requests) == 10  # also when TIDAL always says that there is more


@pytest.mark.parametrize(
    "text, seconds",
    [("PT2M58S", 178), ("PT1H2M3S", 3723), ("PT45S", 45), ("PT3M", 180), ("PT1.5S", 1.5),
     ("PT0S", None), ("3:15", None), (None, None)],
)  # fmt: skip
def test_tidal_lengths(text, seconds):
    assert tidal.seconds(text) == seconds


def failing(answer, *responses):
    left = list(responses)
    answer(lambda request: left.pop(0))
    with pytest.raises(ServiceError) as error:
        spotify.account_name(client())
    return error.value


def test_a_short_wait_is_waited_once(answer, waits):
    left = [httpx.Response(429, headers={"Retry-After": "2"}), {"id": "ana"}]
    answer(lambda request: left.pop(0))
    assert spotify.account_name(client()) == "ana"
    assert waits == [2]
    slow = httpx.Response(429, headers={"Retry-After": "2"})
    assert failing(answer, slow, slow).status == 503


@pytest.mark.parametrize("wait", ["6", "3600", "Fri, 01 Jan 2027 00:00:00 GMT", "-1", None])
def test_a_long_wait_is_an_error(answer, waits, wait):
    error = failing(answer, httpx.Response(429, headers={"Retry-After": wait} if wait else {}))
    assert (error.status, waits) == (503, [])
    assert "slow down" in error.message


def test_what_can_go_wrong_with_a_request(answer):
    assert isinstance(failing(answer, httpx.Response(401)), LoginExpired)
    assert "user list" in failing(answer, httpx.Response(403)).message
    for response in (httpx.Response(500), httpx.Response(302), httpx.Response(200, text="<html>")):
        assert failing(answer, response).status == 503

    def too_slow(request):
        raise httpx.ReadTimeout("slow")

    answer(too_slow)
    with pytest.raises(ServiceError) as error:
        tidal.account_name(client(tidal))
    assert (error.value.status, error.value.message[:5]) == (503, "TIDAL")


@pytest.mark.parametrize("service", [spotify, tidal])
def test_the_login_address(service, monkeypatch):
    monkeypatch.setattr(settings, service.CLIENT_ID_SETTING, "our-id")
    # The example from the PKCE standard (RFC 7636, appendix B).
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    address = urlsplit(login.login_address(service, "a state", verifier))
    params = {key: value[0] for key, value in parse_qs(address.query).items()}
    assert f"https://{address.netloc}{address.path}" == service.LOGIN_URL
    assert params == {
        "response_type": "code",
        "client_id": "our-id",
        "redirect_uri": "http://127.0.0.1:8000/connections/callback",
        "scope": service.SCOPES,
        "state": "a state",
        "code_challenge": "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
        "code_challenge_method": "S256",
    }


def test_a_refresh_keeps_the_old_refresh_token_unless_there_is_a_new_one(answer, monkeypatch):
    monkeypatch.setattr(settings, "spotify_client_id", "our-id")
    old = json.dumps({"access": "a1", "refresh": "r1", "expires_at": 0})
    assert login.needs_refresh(old)
    requests = answer(lambda request: {"access_token": "a2", "expires_in": 3600})
    new = login.refresh(spotify, old)
    assert json.loads(new)["refresh"] == "r1"
    assert json.loads(new)["expires_at"] == pytest.approx(time.time() + 3600, abs=5)
    assert not login.needs_refresh(new)
    assert parse_qs(requests[0].content.decode()) == {
        "grant_type": ["refresh_token"], "refresh_token": ["r1"], "client_id": ["our-id"]
    }  # fmt: skip
    answer(lambda request: {"access_token": "a3", "expires_in": 3600, "refresh_token": "r2"})
    assert json.loads(login.refresh(spotify, new))["refresh"] == "r2"


@pytest.mark.parametrize(
    "response, status, message",
    [
        (httpx.Response(400, json={"error": "invalid_grant"}), 409, "Connect Spotify again"),
        (httpx.Response(400, json={"error": "invalid_client"}), 503, "check SPOTIFY_CLIENT_ID"),
        (httpx.Response(429, json={}), 503, "not answering"),
        (httpx.Response(500, json={"error": "invalid_grant"}), 503, "not answering"),
        (httpx.Response(502, text="<html>"), 503, "not answering"),
        (httpx.Response(200, json={}), 503, "not answering"),
        (httpx.Response(200, json=[]), 503, "not answering"),
        (httpx.Response(400, json=[]), 503, "not answering"),
        (httpx.Response(400, json=None), 503, "not answering"),
        (httpx.Response(200, json={"access_token": "a", "expires_in": None}), 503, "not answering"),
        (
            httpx.Response(200, json={"access_token": "a", "expires_in": "1 h"}),
            503,
            "not answering",
        ),
    ],
)
def test_a_refresh_that_fails(answer, response, status, message):
    answer(lambda request: response)
    with pytest.raises(ServiceError) as error:
        login.refresh(spotify, json.dumps({"access": "a1", "refresh": "r1", "expires_at": 0}))
    assert error.value.status == status
    assert message in error.value.message
