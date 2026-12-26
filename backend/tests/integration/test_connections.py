"""The login at Spotify and TIDAL and the import, with small stand-ins for both services."""

import logging
import threading
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import delete, select, update

from downbeat.api import connections
from downbeat.core.settings import settings
from downbeat.db.models import Connection, Track, User
from downbeat.worker.queue import redis

pytestmark = pytest.mark.integration


class Services:
    """Answers all requests that would go to Spotify or TIDAL."""

    def __init__(self, sessions):
        self.sessions = sessions
        self.expires_in = 3600
        self.n_tokens = 0
        self.songs = []  # as Spotify sends them
        self.token_requests = []
        self.answers = {}  # path: another answer than the normal one
        self.before = lambda: None  # called with every request

    def handle(self, request):
        self.before()
        path = request.url.path
        if path in self.answers:
            return self.answers[path]
        if path in ("/api/token", "/v1/oauth2/token"):
            form = {key: value[0] for key, value in parse_qs(request.content.decode()).items()}
            self.token_requests.append(form)
            self.n_tokens += 1
            n = self.n_tokens
            tokens = {"access_token": f"access-{n}", "refresh_token": f"refresh-{n}"}
            return httpx.Response(200, json=tokens | {"expires_in": self.expires_in})
        assert request.headers["authorization"] == f"Bearer access-{self.n_tokens}"
        playlist = {"id": "abc", "name": "Лято", "items": {"total": 1}}
        user = {"id": "1", "type": "users", "attributes": {"username": "ana@tidal"}}
        answers = {
            "/v1/me": {"id": "1", "display_name": "Ana\0"},
            "/v1/me/playlists": {"items": [playlist], "next": None},
            "/v1/playlists/abc/items": {"items": self.songs, "next": None},
            "/v2/users/me": {"data": user},
        }
        return httpx.Response(200, json=answers[path])


@pytest.fixture
def services(sessions, monkeypatch):
    monkeypatch.setattr(settings, "spotify_client_id", "spotify-id")
    monkeypatch.setattr(settings, "tidal_client_id", "tidal-id")
    stand_in = Services(sessions)
    answer = lambda transport, request: stand_in.handle(request)  # noqa: E731
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", answer)
    monkeypatch.setattr(connections, "LOGIN_TIME_S", 60)  # so Redis soon forgets the tests
    return stand_in


def start(client, service="spotify"):
    """The state and the rest of what we send to the login page."""
    address = client.post(f"/connections/{service}").json()["url"]
    return {key: value[0] for key, value in parse_qs(urlsplit(address).query).items()}


def connect(client, service="spotify"):
    answer = client.post(
        "/connections/finish", json={"state": start(client, service)["state"], "code": "the-code"}
    )
    assert answer.status_code == 200
    return answer.json()


def statuses(client):
    return {c["service"]: c["status"] for c in client.get("/connections").json()}


def stored(sessions):
    """Ana's connection to Spotify, without those that are already in the development database."""
    of_ana = User.email == "ana@tests.example.com", Connection.service == "spotify"
    with sessions() as session:
        return session.scalar(select(Connection).join(User).where(*of_ana))


def song(title, *artists, length=200, isrc=None):
    return {
        "item": {
            "type": "track",
            "name": title,
            "duration_ms": length * 1000,
            "artists": [{"name": a} for a in artists],
            "external_ids": {"isrc": isrc},
            "external_urls": {"spotify": f"https://open.spotify.com/track/{title}"},
        }
    }


@pytest.fixture
def add_song(sessions):
    """Puts a track into the library, or gives it to a user."""

    def add(title, artist="A", owner=None, **values):
        with sessions() as session:
            email = f"{owner}@tests.example.com"
            owner_id = session.scalar(select(User.id).where(User.email == email)) if owner else None
            values = {"duration_s": 200, "status": "ready"} | values
            track = Track(title=title, artist=artist, source="upload", audio_path="a.mp3",
                          owner_id=owner_id, **values)  # fmt: skip
            session.add(track)
            session.commit()
            return track.id

    return add


def test_connect_and_disconnect(api, services, sessions):
    ana, bob = api("ana"), api("bob")
    assert ana.get("/connections").json() == [
        {"service": "spotify", "available": True, "status": "off", "account": None},
        {"service": "tidal", "available": True, "status": "off", "account": None},
    ]
    connection = {"service": "spotify", "available": True, "status": "on", "account": "Ana"}
    assert connect(ana) == connection
    assert connect(ana, "tidal")["account"] == "ana@tidal"
    assert statuses(ana) == {"spotify": "on", "tidal": "on"}
    assert statuses(bob) == {"spotify": "off", "tidal": "off"}
    assert bob.delete("/connections/spotify").status_code == 204
    assert [ana.delete("/connections/spotify").status_code for _ in range(2)] == [204, 204]
    assert statuses(ana) == {"spotify": "off", "tidal": "on"}
    assert stored(sessions) is None


def test_the_code_is_swapped_with_the_verifier(api, services):
    client = api("ana")
    sent = start(client)
    body = {"state": sent["state"], "code": "the-code"}
    assert client.post("/connections/finish", json=body).status_code == 200
    [form] = services.token_requests
    assert len(form.pop("code_verifier")) >= 43  # the shortest that PKCE allows
    assert form == {
        "grant_type": "authorization_code",
        "code": "the-code",
        "redirect_uri": settings.oauth_redirect_url,
        "client_id": "spotify-id",
    }


def test_a_state_works_once_and_only_for_its_user(api, services):
    ana, bob = api("ana"), api("bob")
    body = {"state": start(ana)["state"], "code": "the-code"}
    assert 0 < redis.ttl(f"connect:{body['state']}") <= 60
    assert ana.post("/connections/finish", json=body).status_code == 200
    assert ana.post("/connections/finish", json=body).status_code == 400
    body["state"] = start(ana)["state"]
    assert bob.post("/connections/finish", json=body).status_code == 400
    assert ana.post("/connections/finish", json=body).status_code == 400  # it is used up
    assert ana.post("/connections/finish", json=body | {"state": "made up"}).status_code == 400
    assert statuses(bob)["spotify"] == "off"


def test_a_login_that_fails_stores_nothing(api, services, sessions):
    client = api("ana")
    for path, response, status in (
        ("/api/token", httpx.Response(400, json={"error": "invalid_grant"}), 400),
        ("/api/token", httpx.Response(500), 503),
        ("/v1/me", httpx.Response(403, text="not registered"), 403),
    ):
        services.answers = {path: response}
        body = {"state": start(client)["state"], "code": "the-code"}
        assert client.post("/connections/finish", json=body).status_code == status
        services.answers = {}
    assert stored(sessions) is None


def test_tokens_are_encrypted_and_never_shown(api, services, sessions, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    client = api("ana")
    connect(client)
    row = stored(sessions)
    assert "access-1" not in row.tokens and "refresh-1" not in row.tokens
    shown = client.get("/connections").text + client.get("/connections/spotify/playlists").text
    for secret in ("access-1", "refresh-1", "the-code", "Лято"):
        assert secret not in caplog.text
    assert "access" not in shown
    # With another secret nobody can read them, so the user logs in again.
    monkeypatch.setattr(settings, "jwt_secret", "another secret for the tests, long enough")
    client.post("/auth/login", json={"email": "ana@tests.example.com", "password": "correct horse"})
    assert statuses(client)["spotify"] == "expired"
    answer = client.get("/connections/spotify/playlists")
    assert (answer.status_code, answer.json()["detail"]) == (409, "Connect Spotify again")


def test_the_callback_only_leads_to_our_web_app(api, monkeypatch):
    monkeypatch.setattr(settings, "web_url", "https://downbeat.example.com")
    guest = api()

    def target(**params):
        answer = guest.get("/connections/callback", params=params, follow_redirects=False)
        assert answer.status_code == 302
        return answer.headers["location"]

    home = "https://downbeat.example.com/connections?"
    assert target(code="a b&c", state="d#e") == f"{home}code=a+b%26c&state=d%23e"
    assert target(error="access_denied", state="s") == f"{home}state=s&error=access_denied"
    assert target(web_url="https://evil.example.com", next="//evil") == home
    odd = target(code="\r\nSet-Cookie: a=b", state="@evil.example.com/")
    assert odd == f"{home}code=%0D%0ASet-Cookie%3A+a%3Db&state=%40evil.example.com%2F"


def test_the_server_log_leaves_out_the_code():
    log = logging.getLogger("uvicorn.access")

    def logged(path):
        args = ("127.0.0.1:5000", "GET", path, "1.1", 302)
        message = '%s - "%s %s HTTP/%s" %d'
        return bool(log.filter(log.makeRecord(log.name, logging.INFO, "", 0, message, args, None)))

    assert not logged("/connections/callback?code=secret&state=secret")
    assert logged("/connections")


def test_a_service_without_a_client_id(api, services, monkeypatch):
    client = api("ana")
    connect(client)
    monkeypatch.setattr(settings, "spotify_client_id", "")
    assert client.get("/connections").json()[0]["available"] is False
    for answer in (
        client.post("/connections/spotify"),
        client.get("/connections/spotify/playlists"),
    ):
        assert answer.status_code == 409
        assert "SPOTIFY_CLIENT_ID" in answer.json()["detail"]
    assert client.post("/connections/deezer").status_code == 422


def test_playlists_need_a_connection(api, services):
    client = api("ana")
    answer = client.get("/connections/spotify/playlists")
    assert (answer.status_code, answer.json()["detail"]) == (409, "Connect Spotify first")
    connect(client)
    assert client.get("/connections/spotify/playlists").json() == [
        {"id": "abc", "name": "Лято", "n_songs": 1, "url": None}
    ]


def test_an_old_access_token_is_refreshed_once(api, services):
    client = api("ana")
    services.expires_in = 100  # ends soon
    connect(client)
    services.expires_in = 3600
    for _ in range(2):
        assert client.get("/connections/spotify/playlists").status_code == 200
    assert [r["grant_type"] for r in services.token_requests] == [
        "authorization_code",
        "refresh_token",
    ]
    assert services.token_requests[1]["refresh_token"] == "refresh-1"


def test_requests_at_the_same_time_refresh_once(api, services, monkeypatch):
    client = api("ana")
    services.expires_in = 100
    connect(client)
    services.expires_in = 3600
    at_the_lock = threading.Semaphore(0)
    real, answers = redis.lock, []

    def lock(*args, **kwargs):
        at_the_lock.release()
        return real(*args, **kwargs)

    def ask():
        answers.append(client.get("/connections/spotify/playlists").status_code)

    others = [threading.Thread(target=ask) for _ in range(3)]

    def ask_again():  # while the service answers the first request
        services.before = lambda: None
        assert at_the_lock.acquire(timeout=5)  # the first one itself
        # One after the other, because all requests of a test share one database connection.
        for other in others:
            other.start()
            assert at_the_lock.acquire(timeout=5)

    monkeypatch.setattr(redis, "lock", lock)
    services.before = ask_again
    ask()
    for other in others:
        other.join()
    assert answers == [200] * 4
    kinds = [r["grant_type"] for r in services.token_requests]
    assert kinds == ["authorization_code", "refresh_token"]


def test_waiting_too_long_for_another_refresh(api, services, sessions, monkeypatch):
    client = api("ana")
    monkeypatch.setattr(connections, "REFRESH_WAIT_S", 0.1)
    connect(client)
    with redis.lock(f"refresh:{stored(sessions).user_id}:spotify", timeout=10):
        assert client.get("/connections/spotify/playlists").status_code == 200  # no need to wait
        services.expires_in = 100
        connect(client)
        answer = client.get("/connections/spotify/playlists")
        assert (answer.status_code, "not answering" in answer.json()["detail"]) == (503, True)
    assert client.get("/connections/spotify/playlists").status_code == 200


@pytest.mark.parametrize("refused", [False, True])
@pytest.mark.parametrize("newer", [None, "newer"])
def test_what_the_user_does_during_a_refresh_counts(api, services, sessions, refused, newer):
    client = api("ana")
    services.expires_in = 100
    connect(client)
    if refused:
        services.answers = {"/api/token": httpx.Response(400, json={"error": "invalid_grant"})}
    of_ana = Connection.user_id == stored(sessions).user_id

    def change():  # disconnect, or log in again
        with sessions() as session:
            session.execute(
                update(Connection).where(of_ana).values(tokens=newer)
                if newer
                else delete(Connection).where(of_ana)
            )
            session.commit()

    services.before = change
    client.get("/connections/spotify/playlists")
    row = stored(sessions)
    assert (row and row.tokens) == newer


@pytest.mark.parametrize("path", ["/api/token", "/v1/me/playlists"])
def test_a_login_that_the_service_ended(api, services, path):
    client = api("ana")
    services.expires_in = 100
    connect(client)
    # A break at the service doesn't end the login.
    services.answers = {path: httpx.Response(500)}
    assert client.get("/connections/spotify/playlists").status_code == 503
    assert statuses(client)["spotify"] == "on"
    ended = {"/api/token": httpx.Response(400, json={"error": "invalid_grant"})}
    services.answers = {path: ended.get(path, httpx.Response(401))}
    for _ in range(2):
        answer = client.get("/connections/spotify/playlists")
        assert (answer.status_code, answer.json()["detail"]) == (409, "Connect Spotify again")
    connection = client.get("/connections").json()[0]
    assert (connection["status"], connection["account"]) == ("expired", "Ana")
    services.answers = {}
    connect(client)
    assert client.get("/connections/spotify/playlists").status_code == 200


def test_an_old_answer_does_not_end_a_newer_login(api, services, sessions):
    client = api("ana")
    connect(client)
    of_ana = Connection.user_id == stored(sessions).user_id

    def connect_again():  # while the service answers 401 to the old tokens
        with sessions() as session:
            session.execute(update(Connection).where(of_ana).values(tokens="newer"))
            session.commit()

    services.before = connect_again
    services.answers = {"/v1/me/playlists": httpx.Response(401)}
    assert client.get("/connections/spotify/playlists").status_code == 409
    assert stored(sessions).tokens == "newer"


def test_no_database_connection_is_held_while_a_service_answers(api, services, monkeypatch):
    client = api("ana")
    opened = []
    real = services.sessions.class_

    class Watched(real):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            opened.append(self)

    services.sessions.class_ = Watched
    held = []
    services.before = lambda: held.append(any(s.in_transaction() for s in opened))
    services.expires_in = 100  # so every request needs new tokens first
    try:
        connect(client)
        client.get("/connections/spotify/playlists")
        client.get("/connections/spotify/playlists/abc/songs")
    finally:
        services.sessions.class_ = real
    assert len(services.token_requests) == 3
    assert opened and held == [False] * 6


def test_songs_are_compared_with_the_own_tracks_and_the_library(api, services, add_song):
    boss = api("boss", role="admin")
    api("ana")
    marker = "Zz Import Test"  # so nothing in the development database has this artist
    library = add_song("Library", marker)
    own = add_song("Own", marker, owner="boss", isrc="QZTST2600001")
    longer = add_song("Longer", marker, owner="boss", duration_s=242)
    add_song("Private", marker, owner="ana", isrc="QZTST2600002")
    add_song("Failed", marker, owner="boss", status="failed")
    services.songs = [
        song("Library", marker, "B"),
        song("Another name", "Someone", isrc="QZ-TST-26-00001"),
        song("Longer", marker),
        song("Private", marker, isrc="QZTST2600002"),
        song("Failed", marker),
        {"item": None},
    ]
    connect(boss)
    answer = boss.get("/connections/spotify/playlists/abc/songs").json()
    assert answer["cut_off"] is False
    found = [(s["match"], s["reason"], s["track"] and s["track"]["id"]) for s in answer["songs"]]
    assert found == [
        ("strong", None, library),
        ("exact", None, own),
        ("check", "The length differs by 0:42", longer),
        ("none", None, None),  # someone else's upload, also for an admin
        ("none", None, None),
    ]
    first = answer["songs"][0]
    assert (first["title"], first["artist"]) == ("Library", f"{marker}, B")
    assert (first["duration_s"], first["url"]) == (200, "https://open.spotify.com/track/Library")
    assert "audio_path" not in first["track"]


def test_a_playlist_id_cannot_change_the_address(api, services):
    client = api("ana")
    connect(client)
    for wrong in ("a.b", "a%3Fb", "..", "a%20b", "x" * 65, "ю"):
        answer = client.get(f"/connections/spotify/playlists/{wrong}/songs")
        assert answer.status_code in (404, 422), wrong
    services.answers = {"/v1/playlists/gone/items": httpx.Response(404)}
    answer = client.get("/connections/spotify/playlists/gone/songs")
    assert (answer.status_code, "doesn't share" in answer.json()["detail"]) == (404, True)


@pytest.mark.parametrize(
    "odd", [None, [], "text", {}, {"items": None}, {"items": {}, "next": 5}, {"items": ["a"]},
            {"items": [{"name": "No id"}]}, {"items": [{"id": "a", "name": {}}]},
            {"items": [{"item": {"type": "track", "name": 5}}]},
            {"items": [{"item": {"type": "track", "duration_ms": "long"}}]}],
)  # fmt: skip
def test_odd_answers_count_as_no_answer(api, services, odd):
    client = api("ana")
    connect(client)
    odd = httpx.Response(200, json=odd)
    paths = "/v1/me", "/v1/me/playlists", "/v1/playlists/abc/items"
    services.answers = dict.fromkeys(paths, odd)
    body = {"state": start(client)["state"], "code": "the-code"}
    answers = [
        client.post("/connections/finish", json=body),
        client.get("/connections/spotify/playlists"),
        client.get("/connections/spotify/playlists/abc/songs"),
    ]
    for answer in answers:
        if answer.status_code != 200:
            detail = "Spotify is not answering right now, try again later"
            assert (answer.status_code, answer.json()["detail"]) == (503, detail)
    assert 503 in [answer.status_code for answer in answers]


def test_guests_have_no_connections(api, services):
    guest = api()
    assert guest.get("/connections").status_code == 401
    assert guest.post("/connections/spotify").status_code == 401
    assert guest.delete("/connections/spotify").status_code == 401
    assert guest.post("/connections/finish", json={"state": "a", "code": "b"}).status_code == 401
    assert guest.get("/connections/spotify/playlists").status_code == 401
    assert guest.get("/connections/spotify/playlists/abc/songs").status_code == 401


def test_a_deleted_account_takes_its_connections_along(api, services, sessions):
    client = api("ana")
    connect(client)
    user_id = client.get("/auth/me").json()["id"]
    with sessions() as session:
        session.delete(session.get(User, user_id))
        session.commit()
        rows = session.scalars(select(Connection).where(Connection.user_id == user_id))
        assert rows.all() == []
