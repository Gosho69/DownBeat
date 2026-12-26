from uuid import uuid4

import pytest
from sqlalchemy import event, func, select, update

from downbeat.api import crates
from downbeat.db.models import Crate, CrateTrack, Swipe, Track, User
from downbeat.db.session import engine

pytestmark = pytest.mark.integration


@pytest.fixture
def add_track(sessions):
    """Puts a track into the library, or gives it to a user."""

    def add(title, owner=None, status="ready"):
        with sessions() as session:
            owner_id = None
            if owner:
                email = f"{owner}@tests.example.com"
                owner_id = session.scalar(select(User.id).where(User.email == email))
            track = Track(
                title=title, source="jamendo", audio_path="a.mp3", status=status, owner_id=owner_id
            )
            session.add(track)
            session.commit()
            return track.id

    return add


@pytest.fixture
def only_these_tracks(sessions):
    """Hides the library of the development database. The rollback brings it back."""
    with sessions() as session:
        session.execute(update(Track).values(status="queued"))
        session.commit()


def twice(client, method, url, **kwargs):
    """Like the phone when it never saw the first answer. Both answers must be 204."""
    codes = [client.request(method, url, **kwargs).status_code for _ in range(2)]
    assert codes == [204, 204]


def swipe(client, track_id, liked=True):
    twice(client, "PUT", f"/swipes/{track_id}", json={"liked": liked})


def make_crate(client, name="Warm up"):
    crate_id = str(uuid4())
    twice(client, "PUT", f"/crates/{crate_id}", json={"name": name})
    return crate_id


def ids(client, url):
    return [track["id"] for track in client.get(url).json()]


def in_crates(client):
    return {c["name"]: [t["id"] for t in c["tracks"]] for c in client.get("/crates").json()}


def test_discover_leaves_out_what_is_decided_or_in_a_crate(api, add_track, only_these_tracks):
    ana, bob = api("ana"), api("bob")
    new, liked, passed, filed = (add_track(t) for t in ("New", "Liked", "Passed", "Filed"))
    add_track("Not analysed", status="queued")
    add_track("Upload of Ana", owner="ana")
    add_track("Upload of Bob", owner="bob")
    swipe(ana, liked)
    swipe(ana, passed, liked=False)
    twice(ana, "PUT", f"/crates/{make_crate(ana)}/tracks/{filed}")
    assert ids(ana, "/discover") == [new]
    # What Ana decides changes nothing for Bob.
    assert sorted(ids(bob, "/discover")) == [new, liked, passed, filed]
    assert len(ids(bob, "/discover?limit=2")) == 2
    assert bob.get("/discover?limit=0").status_code == 422
    assert bob.get("/discover?limit=101").status_code == 422


def test_discover_is_in_random_order(api, add_track, only_these_tracks):
    client = api("ana")
    for number in range(10):
        add_track(f"Song {number}")
    assert len({tuple(ids(client, "/discover")) for _ in range(5)}) > 1


def test_inbox_has_the_liked_tracks_oldest_first(api, add_track):
    client = api("ana")
    first, second, passed = add_track("One"), add_track("Two"), add_track("Three")
    swipe(client, second)
    swipe(client, first)
    swipe(client, passed, liked=False)
    swipe(client, second)  # the same decision again keeps its place
    assert ids(client, "/inbox") == [second, first]


def test_a_new_decision_replaces_the_old_one(api, add_track, db):
    client = api("ana")
    one, two = add_track("One"), add_track("Two")
    swipe(client, one)
    swipe(client, two)
    swipe(client, one, liked=False)
    assert ids(client, "/inbox") == [two]
    swipe(client, one)
    assert ids(client, "/inbox") == [two, one]  # decided last
    assert db.scalar(select(func.count()).where(Swipe.track_id == one)) == 1


def test_undo_brings_a_track_back(api, add_track, only_these_tracks):
    client = api("ana")
    track_id = add_track("One")
    swipe(client, track_id)
    assert ids(client, "/discover") == []
    twice(client, "DELETE", f"/swipes/{track_id}")
    assert ids(client, "/discover") == [track_id]
    assert ids(client, "/inbox") == []


def test_only_visible_tracks_can_be_used(api, add_track):
    ana, bob = api("ana"), api("bob")
    private = add_track("Mine", owner="ana")
    swipe(ana, private)  # your own uploads are fine
    assert ids(ana, "/inbox") == [private]
    crate_id = make_crate(bob)
    for track_id in (private, 2**31 - 1):
        assert bob.put(f"/swipes/{track_id}", json={"liked": True}).status_code == 404
        assert bob.put(f"/crates/{crate_id}/tracks/{track_id}").status_code == 404
    assert bob.put(f"/swipes/{2**31}", json={"liked": True}).status_code == 422
    assert ids(bob, "/inbox") == []
    assert in_crates(bob) == {"Warm up": []}


def test_a_crate_is_made_renamed_and_deleted(api):
    client = api("ana")
    crate_id = make_crate(client)
    make_crate(client, "Peak time")
    twice(client, "PUT", f"/crates/{crate_id}", json={"name": "Opening"})
    [first, second] = client.get("/crates").json()
    assert (first["id"], first["name"], first["tracks"]) == (crate_id, "Opening", [])
    assert second["name"] == "Peak time"
    twice(client, "DELETE", f"/crates/{crate_id}")
    assert in_crates(client) == {"Peak time": []}


def test_tracks_keep_the_order_they_were_added_in(api, add_track):
    client = api("ana")
    one, two, three = add_track("One"), add_track("Two"), add_track("Three")
    crate_id, other = make_crate(client), make_crate(client, "Other")
    for track_id in (three, one, two, three):  # adding a track again does not move it
        twice(client, "PUT", f"/crates/{crate_id}/tracks/{track_id}")
    twice(client, "PUT", f"/crates/{other}/tracks/{one}")  # a track can be in two crates
    assert in_crates(client) == {"Warm up": [three, one, two], "Other": [one]}
    twice(client, "DELETE", f"/crates/{crate_id}/tracks/{one}")
    assert in_crates(client) == {"Warm up": [three, two], "Other": [one]}


def test_a_track_leaves_the_inbox_while_it_is_in_a_crate(api, add_track):
    client = api("ana")
    liked, not_liked = add_track("Liked"), add_track("Not liked")
    swipe(client, liked)
    crate_id, other = make_crate(client), make_crate(client, "Other")
    for track_id in (liked, not_liked):
        twice(client, "PUT", f"/crates/{crate_id}/tracks/{track_id}")
    twice(client, "PUT", f"/crates/{other}/tracks/{liked}")
    assert ids(client, "/inbox") == []
    twice(client, "DELETE", f"/crates/{crate_id}")
    assert ids(client, "/inbox") == []  # still in the other crate
    twice(client, "DELETE", f"/crates/{other}")
    assert ids(client, "/inbox") == [liked]


def test_users_cannot_see_or_change_each_others_crates(api, add_track):
    ana, bob = api("ana"), api("bob")
    track_id, other = add_track("One"), add_track("Two")
    crate_id = make_crate(ana)
    twice(ana, "PUT", f"/crates/{crate_id}/tracks/{track_id}")
    swipe(ana, other)

    assert bob.get("/crates").json() == ids(bob, "/inbox") == []
    assert bob.put(f"/crates/{crate_id}", json={"name": "Stolen"}).status_code == 404
    assert bob.put(f"/crates/{crate_id}/tracks/{other}").status_code == 404
    # The answer to a DELETE is always the same, so it doesn't tell that the crate exists.
    twice(bob, "DELETE", f"/crates/{crate_id}/tracks/{track_id}")
    twice(bob, "DELETE", f"/crates/{crate_id}")
    twice(bob, "DELETE", f"/swipes/{other}")
    assert in_crates(ana) == {"Warm up": [track_id]}
    assert ids(ana, "/inbox") == [other]
    # An admin may see every track, but crates are personal.
    boss = api("boss", role="admin")
    assert boss.get("/crates").json() == []
    assert boss.put(f"/crates/{crate_id}", json={"name": "Mine now"}).status_code == 404


def test_an_admin_cannot_keep_the_uploads_of_others(api, add_track):
    boss = api("boss", role="admin")
    api("ana")
    upload = add_track("Private", owner="ana")
    assert boss.get(f"/tracks/{upload}").status_code == 200
    assert boss.put(f"/swipes/{upload}", json={"liked": True}).status_code == 404
    assert boss.put(f"/crates/{make_crate(boss)}/tracks/{upload}").status_code == 404


def test_crate_names_are_trimmed_and_checked(api):
    client = api("ana")
    make_crate(client, f"  {'x' * 60}\n")
    assert in_crates(client) == {"x" * 60: []}
    for name in ("", "   ", "\u200b", "x" * 61, "a\0b", None):
        answer = client.put(f"/crates/{uuid4()}", json={"name": name})
        assert answer.status_code == 422, repr(name)
    # Half of an emoji is valid JSON, but Postgres can't store it.
    half = r'{"name": "\ud83d"}'
    assert client.put(f"/crates/{uuid4()}", content=half).status_code == 422
    assert client.put("/crates/not-a-uuid", json={"name": "One"}).status_code == 422
    assert len(client.get("/crates").json()) == 1


def test_the_number_of_crates_is_limited(api, monkeypatch):
    monkeypatch.setattr(crates, "MAX_CRATES", 2)
    client = api("ana")
    first = make_crate(client, "One")
    make_crate(client, "Two")
    assert client.put(f"/crates/{uuid4()}", json={"name": "Three"}).status_code == 409
    twice(client, "PUT", f"/crates/{first}", json={"name": "Renamed"})
    assert in_crates(client) == {"Renamed": [], "Two": []}
    make_crate(api("bob"))


def test_the_number_of_tracks_in_a_crate_is_limited(api, add_track, monkeypatch):
    monkeypatch.setattr(crates, "MAX_CRATE_TRACKS", 1)
    client = api("ana")
    crate_id, track_id = make_crate(client), add_track("One")
    twice(client, "PUT", f"/crates/{crate_id}/tracks/{track_id}")
    assert client.put(f"/crates/{crate_id}/tracks/{add_track('Two')}").status_code == 409
    assert in_crates(client) == {"Warm up": [track_id]}


def test_a_crate_can_be_made_with_its_songs(api, add_track):
    client = api("ana")
    # Many, because the database writes several rows within one microsecond.
    track_ids = [add_track(f"Song {n}") for n in range(60)] + [add_track("Mine", owner="ana")]
    track_ids = track_ids[::2] + track_ids[1::2]
    answer = client.post("/crates", json={"name": " Summer ", "track_ids": track_ids})
    assert answer.status_code == 201
    crate = answer.json()
    assert (crate["name"], [t["id"] for t in crate["tracks"]]) == ("Summer", track_ids)
    last = add_track("Added later")
    twice(client, "PUT", f"/crates/{crate['id']}/tracks/{last}")
    assert in_crates(client) == {"Summer": [*track_ids, last]}


def test_a_crate_is_not_made_with_songs_that_are_not_allowed(api, add_track):
    ana, boss = api("ana"), api("boss", role="admin")
    library, private = add_track("Library"), add_track("Private", owner="ana")
    for client, track_ids, status in (
        (boss, [library, private], 404),  # an admin can see it, but not keep it
        (ana, [library, 2**31 - 1], 404),
        (ana, [library, library], 422),
        (ana, [], 422),
        (ana, [2**31], 422),
        (ana, list(range(1, 202)), 422),
    ):
        answer = client.post("/crates", json={"name": "One", "track_ids": track_ids})
        assert answer.status_code == status, track_ids
    assert ana.post("/crates", json={"name": " ", "track_ids": [library]}).status_code == 422
    assert api().post("/crates", json={"name": "One", "track_ids": [library]}).status_code == 401
    assert in_crates(ana) == in_crates(boss) == {}


def test_crates_with_songs_count_for_the_limit(api, add_track, monkeypatch):
    monkeypatch.setattr(crates, "MAX_CRATES", 1)
    client, body = api("ana"), {"name": "One", "track_ids": [add_track("One")]}
    assert [client.post("/crates", json=body).status_code for _ in range(2)] == [201, 409]
    assert len(in_crates(client)) == 1


def test_more_crates_do_not_need_more_queries(api, add_track):
    client = api("ana")
    track_id = add_track("One")

    def count_queries():
        queries = []

        def count(connection, cursor, statement, *args):
            if statement.startswith("SELECT"):
                queries.append(statement)

        event.listen(engine, "before_cursor_execute", count)
        client.get("/crates")
        event.remove(engine, "before_cursor_execute", count)
        return len(queries)

    counts = []
    for _ in range(2):
        for _ in range(3):
            twice(client, "PUT", f"/crates/{make_crate(client)}/tracks/{track_id}")
        counts.append(count_queries())
    assert counts == [3, 3]  # the user, the crates, the tracks


def test_a_deleted_track_or_account_leaves_nothing_behind(api, add_track, db):
    client = api("ana")
    track_id, other = add_track("One"), add_track("Two")
    crate_id = make_crate(client)
    for t in (track_id, other):
        swipe(client, t)
        twice(client, "PUT", f"/crates/{crate_id}/tracks/{t}")

    def rows():
        in_crate = select(CrateTrack).where(CrateTrack.crate_id == crate_id)
        own = [select(table).where(table.user_id == user_id) for table in (Crate, Swipe)]
        return [len(db.scalars(query).all()) for query in (in_crate, *own)]

    user_id = client.get("/auth/me").json()["id"]
    assert rows() == [2, 1, 2]
    db.delete(db.get(Track, track_id))
    db.commit()
    assert rows() == [1, 1, 1]
    assert in_crates(client) == {"Warm up": [other]}
    db.delete(db.get(User, user_id))
    db.commit()
    assert rows() == [0, 0, 0]


def test_guests_have_no_crates(api):
    guest = api()
    for url in ("/discover", "/inbox", "/crates"):
        assert guest.get(url).status_code == 401
    for url, body in (
        ("/swipes/1", {"liked": True}),
        (f"/crates/{uuid4()}", {"name": "One"}),
        (f"/crates/{uuid4()}/tracks/1", None),
    ):
        assert guest.put(url, json=body).status_code == 401
        assert guest.delete(url).status_code == 401
