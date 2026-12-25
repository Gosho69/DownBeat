import shutil
from collections import namedtuple

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from downbeat.analysis import save
from downbeat.analysis.audio import decode
from downbeat.api import sets
from downbeat.core.files import analysis_path, set_path
from downbeat.db.models import DjSet, Mix, SetTrack, Track, User
from downbeat.mixing import MixError, build_variants
from downbeat.worker import jobs
from downbeat.worker import queue as queue_module

pytestmark = pytest.mark.integration


def new_set(client, *track_ids, name="Friday"):
    set_id = client.post("/sets", json={"name": name}).json()["id"]
    assert put_tracks(client, set_id, *track_ids).status_code == 200
    return set_id


def put_tracks(client, set_id, *track_ids):
    return client.put(f"/sets/{set_id}/tracks", json={"track_ids": track_ids})


def pick(client, set_id, position, number):
    return client.put(f"/sets/{set_id}/choices/{position}", json={"number": number})


def make_mixes(client, set_id):
    return client.post(f"/sets/{set_id}/mixes")


def render(client, set_id):
    return client.post(f"/sets/{set_id}/render")


def read(client, set_id):
    response = client.get(f"/sets/{set_id}")
    assert response.status_code == 200
    return response.json()


def choices(client, set_id):
    return [t["choice"] for t in read(client, set_id)["transitions"]]


def plan(exit_bar, entry_bar, score):
    return {
        "name": "Bass swap", "technique": "bass_swap", "difficulty": "easy", "scored_by": "b0",
        "score": score, "exit_bar": exit_bar, "entry_bar": entry_bar, "length_bars": 8,
        "b_rate": 1.0, "b_beats_per_beat": 1.0, "reasons": [], "ramps": [], "tutorial": [],
    }  # fmt: skip


@pytest.fixture
def add_song(sessions):
    """A library track without files, for the tests that don't make sound."""

    def add(title, **changes):
        fields = dict(source="jamendo", audio_path=f"{title}.mp3", status="ready", bpm=120.0)
        with sessions() as session:
            row = Track(title=title, **(fields | changes))
            session.add(row)
            session.commit()
            return row.id

    return add


@pytest.fixture
def finish_mixes(sessions):
    """Does the work of the worker: gives every waiting mix the same plans.

    A song in the middle has 8 + 4 bars taken after its entry bar, and 4 before its exit bar.
    With the default plans that is only too much for option 2 followed by option 2.
    """

    def finish(*plans):
        plans = plans or (plan(60, 0, 0.9), plan(20, 8, 0.7), plan(60, 0, 0.5))
        with sessions() as session:
            waiting = session.query(Mix).filter_by(status="queued")
            waiting.update({"status": "ready", "problems": [], "plans": list(plans)})
            session.commit()

    return finish


@pytest.fixture
def three(api, add_song, finish_mixes):
    """Ana with a set of three songs and all transitions ready."""
    client = api("ana")
    songs = [add_song("One"), add_song("Two"), add_song("Three")]
    set_id = new_set(client, *songs)
    assert make_mixes(client, set_id).status_code == 202
    finish_mixes()
    return client, set_id, songs


@pytest.fixture
def exported(three, sessions):
    """The same set with a full mix."""
    client, set_id, songs = three
    with sessions() as session:
        session.query(DjSet).update({"status": "ready", "duration_s": 300.0})
        session.query(SetTrack).update({"start_s": 1.0})
        session.commit()
    set_path(set_id).parent.mkdir(parents=True)
    set_path(set_id).write_bytes(b"the full mix")
    return client, set_id, songs


@pytest.fixture
def analyses(three, data_dir, track):
    """Analysis files for the three songs."""
    for song in three[2]:
        save(track(), analysis_path(song))


def full_mix_of(sessions, set_id):
    """Everything that belongs to the full mix of one set."""
    with sessions() as session:
        dj_set = session.get(DjSet, set_id)
        rows = session.query(SetTrack).filter_by(set_id=set_id).order_by(SetTrack.position)
        saved = [(r.track_id, r.mix_id, r.choice, r.start_s) for r in rows]
        file = set_path(set_id)
        sound = file.read_bytes() if file.exists() else None
        return dj_set.status, dj_set.duration_s, saved, sound


def is_exported(client, set_id):
    found = read(client, set_id)
    there = set_path(set_id).exists()
    assert there == (found["status"] == "ready") == (found["duration_s"] is not None)
    assert there == any(t["start_s"] is not None for t in found["tracks"])
    return there


def test_a_song_that_is_too_short_is_named(api, add_track):
    client = api("ana")
    set_id = new_set(client, add_track("One"), add_track("Jingle", bars=10))
    refused = make_mixes(client, set_id)
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Jingle is too short to mix: it has 10 bars and needs 24"


def test_three_songs_become_one_file(api, add_track, run_jobs, data_dir):
    pytest.importorskip("python_stretch")
    client = api("ana")
    songs = [add_track("One", bars=64), add_track("Two", owner="ana", bars=64, bpm=164.0)]
    songs.append(add_track("Three", bars=64))
    set_id = client.post("/sets", json={"name": "  Friday night "}).json()["id"]
    empty = read(client, set_id)
    assert (empty["name"], empty["status"], empty["n_tracks"]) == ("Friday night", "draft", 0)
    assert (empty["tracks"], empty["transitions"]) == ([], [])

    before = put_tracks(client, set_id, *songs).json()
    assert [t["track"]["title"] for t in before["tracks"]] == ["One", "Two", "Three"]
    assert [t["status"] for t in before["transitions"]] == ["missing", "missing"]
    assert render(client, set_id).status_code == 409
    waiting = make_mixes(client, set_id)
    assert waiting.status_code == 202
    assert [t["status"] for t in waiting.json()["transitions"]] == ["queued", "queued"]
    assert waiting.json()["transitions"][0]["options"] == []
    run_jobs()

    made = read(client, set_id)
    assert made["problem"] is None
    for transition in made["transitions"]:
        assert (transition["status"], transition["picked"]) == ("ready", False)
        assert [o["number"] for o in transition["options"]] == [1, 2, 3, 4, 5]
        assert transition["options"][transition["choice"] - 1]["fits"]
        mix = client.get(f"/mixes/{transition['mix_id']}").json()  # a normal mix
        assert mix["plans"][0]["name"] == transition["options"][0]["name"]
    assert client.get(f"/sets/{set_id}/audio").status_code == 409
    queued = render(client, set_id)
    assert (queued.status_code, queued.json()["status"]) == (202, "queued")
    run_jobs()

    done = read(client, set_id)
    assert (done["status"], done["error"]) == ("ready", None)
    starts = [t["start_s"] for t in done["tracks"]]
    assert starts[0] == 0 < starts[1] < starts[2] < done["duration_s"]
    sound = client.get(f"/sets/{set_id}/audio")
    assert (sound.status_code, sound.headers["content-type"]) == (200, "audio/mpeg")
    assert "Friday%20night.mp3" in sound.headers["content-disposition"]
    # The next export has the same address.
    assert sound.headers["cache-control"] == "no-store"
    assert sound.content == (data_dir / f"sets/{set_id}.mp3").read_bytes()
    assert decode(set_path(set_id)).duration == pytest.approx(done["duration_s"], abs=0.1)
    [in_list] = client.get("/sets").json()
    assert (in_list["id"], in_list["status"], in_list["n_tracks"]) == (set_id, "ready", 3)
    assert "tracks" not in in_list


def test_a_set_belongs_to_one_user(exported, api):
    _, set_id, songs = exported
    for other in (api("bob"), api("boss", role="admin")):
        assert other.get("/sets").json() == []
        for response in [
            other.get(f"/sets/{set_id}"),
            other.get(f"/sets/{set_id}/audio"),
            other.patch(f"/sets/{set_id}", json={"name": "Mine"}),
            put_tracks(other, set_id, *songs),
            make_mixes(other, set_id),
            pick(other, set_id, 1, 2),
            render(other, set_id),
            other.delete(f"/sets/{set_id}"),
        ]:
            assert (response.status_code, response.json()["detail"]) == (404, "Set not found")


def test_guests_have_no_sets(api):
    guest = api()
    for response in [
        guest.get("/sets"),
        guest.post("/sets", json={"name": "Friday"}),
        guest.get("/sets/1"),
        guest.get("/sets/1/audio"),
        guest.patch("/sets/1", json={"name": "Friday"}),
        put_tracks(guest, 1),
        make_mixes(guest, 1),
        pick(guest, 1, 1, 1),
        render(guest, 1),
        guest.delete("/sets/1"),
    ]:
        assert response.status_code == 401


def test_only_library_songs_and_own_uploads_go_into_a_set(api, add_song, sessions):
    ana, boss = api("ana"), api("boss", role="admin")
    with sessions() as session:
        ana_id = session.query(User.id).filter_by(email="ana@tests.example.com").scalar()
    library, private = add_song("One"), add_song("Mine", owner_id=ana_id)
    set_id = new_set(ana, library, private)
    boss_set = new_set(boss, library)
    for response in [
        put_tracks(boss, boss_set, library, private),
        put_tracks(boss, boss_set, 2**31 - 1),
    ]:
        assert (response.status_code, response.json()["detail"]) == (404, "Track not found")
    assert read(boss, boss_set)["n_tracks"] == 1
    assert read(ana, set_id)["n_tracks"] == 2


def test_wrong_input_is_refused(api, add_song):
    client = api("ana")
    for name in ["", "   ", "x" * 61, "a\x00b", None]:
        assert client.post("/sets", json={"name": name}).status_code == 422
    songs = [add_song(str(i)) for i in range(11)]
    set_id = new_set(client, *songs[:10])
    assert put_tracks(client, set_id, *songs).status_code == 422
    assert put_tracks(client, set_id, songs[0], songs[0]).status_code == 422
    for wrong in (0, 2**31, "x", None):
        assert put_tracks(client, set_id, wrong).status_code == 422
    for number in (0, 6, "x"):
        assert pick(client, set_id, 1, number).status_code == 422
    assert client.put(f"/sets/{set_id}/choices/1", json={}).status_code == 422
    assert pick(client, set_id, 0, 1).status_code == 422
    assert client.get("/sets/2147483648").status_code == 422
    assert read(client, set_id)["n_tracks"] == 10


def test_a_user_has_at_most_fifty_sets(api, monkeypatch):
    monkeypatch.setattr(sets, "MAX_SETS", 2)
    ana = api("ana")
    first, second = new_set(ana), new_set(ana)
    full = ana.post("/sets", json={"name": "Friday"})
    assert (full.status_code, full.json()["detail"]) == (409, "You can have at most 2 sets")
    assert api("bob").post("/sets", json={"name": "Friday"}).status_code == 201
    assert [s["id"] for s in ana.get("/sets").json()] == [second, first]
    assert ana.delete(f"/sets/{first}").status_code == 204
    assert ana.post("/sets", json={"name": "Friday"}).status_code == 201


def test_songs_that_stay_neighbours_keep_their_transition(three, add_song):
    client, set_id, (one, two, three_) = three
    old = [t["mix_id"] for t in read(client, set_id)["transitions"]]
    assert pick(client, set_id, 2, 3).status_code == 200
    new = put_tracks(client, set_id, two, three_, one).json()
    assert [t["mix_id"] for t in new["transitions"]] == [old[1], None]
    assert [t["status"] for t in new["transitions"]] == ["ready", "missing"]
    # Not all are ready, so nothing is in effect yet and nothing can be ruled out.
    assert [(t["choice"], t["picked"]) for t in new["transitions"]] == [(None, True), (None, False)]
    assert all(o["fits"] for o in new["transitions"][0]["options"])
    assert pick(client, set_id, 1, 1).status_code == 409
    assert render(client, set_id).status_code == 409
    # Only the missing one is made.
    waiting = make_mixes(client, set_id).json()
    assert waiting["transitions"][0]["mix_id"] == old[1]
    assert waiting["transitions"][1]["status"] == "queued"
    assert len(client.get("/mixes").json()) == 3
    make_mixes(client, set_id)  # they are all on their way
    assert len(client.get("/mixes").json()) == 3
    # A song in between separates them.
    split = put_tracks(client, set_id, two, add_song("Four"), three_, one).json()
    assert [t["status"] for t in split["transitions"]] == ["missing", "missing", "queued"]


def test_a_pick_must_leave_room_in_the_song(three):
    client, set_id, _ = three
    assert choices(client, set_id) == [1, 1]  # the highest scores
    assert pick(client, set_id, 1, 2).status_code == 200
    found = read(client, set_id)
    assert [(t["choice"], t["picked"]) for t in found["transitions"]] == [(2, True), (1, False)]
    assert [o["fits"] for o in found["transitions"][1]["options"]] == [True, False, True]
    refused = pick(client, set_id, 2, 2)
    assert (refused.status_code, "too little room" in refused.json()["detail"]) == (409, True)
    assert choices(client, set_id) == [2, 1]
    assert pick(client, set_id, 1, None).status_code == 200
    assert pick(client, set_id, 2, 2).status_code == 200
    assert choices(client, set_id) == [1, 2]
    assert pick(client, set_id, 1, 4).status_code == 404  # these mixes have three plans
    assert pick(client, set_id, 3, 1).status_code == 404


def test_picks_that_no_longer_fit_together_are_ignored(three, sessions):
    client, set_id, _ = three
    with sessions() as session:  # as after a new order
        rows = session.query(SetTrack).filter(SetTrack.position > 0)
        rows.update({"choice": 2})
        session.commit()
    found = read(client, set_id)
    assert [(t["choice"], t["picked"]) for t in found["transitions"]] == [(1, False), (1, False)]
    # The next pick counts alone. The other old one doesn't come back.
    assert pick(client, set_id, 1, 2).status_code == 200
    found = read(client, set_id)
    assert [(t["choice"], t["picked"]) for t in found["transitions"]] == [(2, True), (1, False)]


def test_a_song_without_room_is_named(api, add_song, finish_mixes):
    client = api("ana")
    set_id = new_set(client, add_song("One"), add_song("Jingle"), add_song("Three"))
    make_mixes(client, set_id)
    finish_mixes(plan(19, 0, 0.9))  # 12 bars, 4 alone and 4 before the exit need 20
    found = read(client, set_id)
    assert "Jingle" in found["problem"]
    assert [t["choice"] for t in found["transitions"]] == [None, None]
    assert not found["transitions"][0]["options"][0]["fits"]
    refused = render(client, set_id)
    assert (refused.status_code, refused.json()["detail"]) == (409, found["problem"])
    assert pick(client, set_id, 1, 1).status_code == 409


def test_a_change_deletes_the_full_mix(exported, sessions):
    client, set_id, (one, two, three_) = exported
    # Nothing that you hear changes here.
    assert put_tracks(client, set_id, one, two, three_).status_code == 200
    assert pick(client, set_id, 1, 1).json()["transitions"][0]["picked"]
    assert pick(client, set_id, 1, None).status_code == 200
    assert client.patch(f"/sets/{set_id}", json={"name": "Saturday"}).json()["name"] == "Saturday"
    assert make_mixes(client, set_id).status_code == 202
    assert render(client, set_id).json()["status"] == "ready"
    assert is_exported(client, set_id)

    assert pick(client, set_id, 1, 2).status_code == 200
    assert not is_exported(client, set_id)


def test_a_new_order_deletes_the_full_mix(exported):
    client, set_id, (one, two, three_) = exported
    assert put_tracks(client, set_id, one, two).status_code == 200
    assert not is_exported(client, set_id)


def test_a_full_mix_without_its_file_is_made_again(exported):
    client, set_id, _ = exported
    set_path(set_id).unlink()
    assert client.get(f"/sets/{set_id}/audio").status_code == 404
    assert render(client, set_id).json()["status"] == "queued"


@pytest.mark.parametrize("status", ["queued", "rendering"])
def test_a_set_is_locked_while_its_full_mix_is_made(three, sessions, status):
    client, set_id, songs = three
    with sessions() as session:
        session.get(DjSet, set_id).status = status
        session.commit()
    for response in [
        put_tracks(client, set_id, *songs[:2]),
        make_mixes(client, set_id),
        pick(client, set_id, 1, 2),
        render(client, set_id),
    ]:
        assert response.status_code == 409
    assert client.patch(f"/sets/{set_id}", json={"name": "Saturday"}).status_code == 200
    found = read(client, set_id)
    assert (found["name"], found["status"], found["n_tracks"]) == ("Saturday", status, 3)


@pytest.mark.parametrize("status", ["draft", "queued", "rendering", "ready", "failed"])
def test_a_set_can_always_be_deleted(exported, sessions, status):
    client, set_id, _ = exported
    with sessions() as session:
        session.get(DjSet, set_id).status = status
        session.commit()
    assert client.delete(f"/sets/{set_id}").status_code == 204
    assert not set_path(set_id).exists()
    jobs.render_set(set_id)  # its job may still be in the queue
    assert not set_path(set_id).exists()


def test_a_set_deleted_during_the_render_leaves_no_file(three, monkeypatch, run_jobs, analyses):
    client, set_id, _ = three

    def deleted_meanwhile(tracks, plans, path):
        assert client.delete(f"/sets/{set_id}").status_code == 204
        path.parent.mkdir()
        path.write_bytes(b"the full mix")
        return [0.0, 1.0, 2.0], 3.0

    monkeypatch.setattr(jobs, "write_full_mix", deleted_meanwhile)
    render(client, set_id)
    run_jobs()
    assert not set_path(set_id).exists()


def test_deleting_a_set_keeps_its_mixes(exported):
    client, set_id, _ = exported
    assert client.delete(f"/sets/{set_id}").status_code == 204
    assert not set_path(set_id).exists()
    assert client.get("/sets").json() == []
    assert len(client.get("/mixes").json()) == 2
    assert client.delete(f"/sets/{set_id}").status_code == 404


def test_mixes_need_two_analysed_songs(api, add_song):
    client = api("ana")
    set_id = new_set(client, add_song("One"))
    assert make_mixes(client, set_id).status_code == 409
    assert render(client, set_id).status_code == 409
    put_tracks(client, set_id, add_song("One"), add_song("Two"), add_song("New", status="queued"))
    refused = make_mixes(client, set_id)
    assert (refused.status_code, refused.json()["detail"]) == (409, "New is not analysed yet")
    assert client.get("/mixes").json() == []


def test_a_set_waits_for_the_other_mixes_of_the_user(api, add_song, finish_mixes):
    client = api("ana")
    songs = [add_song(str(i)) for i in range(10)]
    big, small = new_set(client, *songs), new_set(client, *songs[:2])
    assert make_mixes(client, big).status_code == 202  # nine at once
    assert make_mixes(client, big).status_code == 202  # nothing left to queue
    assert make_mixes(client, small).status_code == 429
    assert client.post("/mixes", json={"a_id": songs[0], "b_id": songs[1]}).status_code == 429
    assert len(client.get("/mixes").json()) == 9
    finish_mixes()
    assert make_mixes(client, small).status_code == 202


def test_a_failed_transition_can_be_made_again(three, sessions, finish_mixes):
    client, set_id, _ = three
    pick(client, set_id, 1, 3)
    with sessions() as session:
        mix_id = read(client, set_id)["transitions"][0]["mix_id"]
        session.query(Mix).filter_by(id=mix_id).update({"status": "failed", "error": "Broken"})
        session.commit()
    failed = read(client, set_id)["transitions"][0]
    assert (failed["status"], failed["error"], failed["options"]) == ("failed", "Broken", [])
    again = make_mixes(client, set_id).json()["transitions"][0]
    assert (again["status"], again["picked"]) == ("queued", False)
    assert again["mix_id"] != mix_id
    finish_mixes()  # the old pick was a plan of the failed mix
    again = read(client, set_id)["transitions"][0]
    assert (again["status"], again["picked"]) == ("ready", False)


def test_a_user_has_at_most_two_full_mixes_waiting(api, add_song, finish_mixes, sessions):
    ana, bob = api("ana"), api("bob")
    songs = [add_song("One"), add_song("Two")]
    mine, theirs = [new_set(ana, *songs) for _ in range(3)], new_set(bob, *songs)
    for client, set_id in [*[(ana, s) for s in mine], (bob, theirs)]:
        assert make_mixes(client, set_id).status_code == 202
    finish_mixes()
    assert render(ana, mine[0]).status_code == 202
    with sessions() as session:
        session.get(DjSet, mine[0]).status = "rendering"  # still counts
        session.commit()
    assert [render(ana, s).status_code for s in mine[1:]] == [202, 429]
    assert render(bob, theirs).status_code == 202


def test_nothing_is_made_on_a_full_disk(three, monkeypatch):
    client, set_id, songs = three
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(1, 1, 2**30))
    assert render(client, set_id).status_code == 507
    a, _, c = songs
    assert client.post("/mixes", json={"a_id": a, "b_id": c}).status_code == 507
    assert make_mixes(client, new_set(client, a, c)).status_code == 507
    assert len(client.get("/mixes").json()) == 2
    assert read(client, set_id)["status"] == "draft"


def test_without_redis_nothing_half_made_stays(three, sessions, redis_down, add_song):
    client, set_id, songs = three
    with sessions() as session:
        dj_set = session.get(DjSet, set_id)
        dj_set.status, dj_set.error = "failed", "The full mix failed."
        session.commit()
    assert render(client, set_id).status_code == 503
    found = read(client, set_id)
    assert (found["status"], found["error"]) == ("failed", "The full mix failed.")
    new = new_set(client, songs[2], songs[0])
    assert make_mixes(client, new).status_code == 503
    assert read(client, new)["transitions"][0]["status"] == "missing"
    assert len(client.get("/mixes").json()) == 2


def test_mixes_queued_before_redis_stopped_stay(api, add_song, monkeypatch):
    client = api("ana")
    set_id = new_set(client, *[add_song(str(i)) for i in range(5)])
    real, calls = sets.enqueue_mix, []

    def stops_after_two(mix_id):
        calls.append(mix_id)
        if len(calls) > 2:
            raise RedisConnectionError("down")
        real(mix_id)

    monkeypatch.setattr(sets, "enqueue_mix", stops_after_two)
    assert make_mixes(client, set_id).status_code == 503
    found = read(client, set_id)["transitions"]
    assert [t["status"] for t in found] == ["queued", "queued", "missing", "missing"]
    assert [m["id"] for m in client.get("/mixes").json()] == calls[1::-1]
    monkeypatch.setattr(sets, "enqueue_mix", real)
    assert make_mixes(client, set_id).status_code == 202
    assert len(queue_module.queue.jobs) == 4


def test_a_deleted_track_leaves_a_missing_transition(exported, sessions):
    client, set_id, (one, two, three_) = exported
    with sessions() as session:
        session.query(Track).filter_by(id=two).delete()
        session.commit()
    found = read(client, set_id)
    assert [t["track"]["title"] for t in found["tracks"]] == ["One", "Three"]
    assert [t["status"] for t in found["transitions"]] == ["missing"]
    assert render(client, set_id).status_code == 409
    assert make_mixes(client, set_id).json()["transitions"][0]["status"] == "queued"
    assert not is_exported(client, set_id)  # it still had the deleted song


def test_a_mix_from_another_song_is_not_used(three, sessions):
    client, set_id, songs = three
    with sessions() as session:
        first = session.query(SetTrack).filter_by(set_id=set_id, position=1).one()
        last = session.query(SetTrack).filter_by(set_id=set_id, position=2).one()
        last.mix_id = first.mix_id
        session.commit()
    assert [t["status"] for t in read(client, set_id)["transitions"]] == ["ready", "missing"]


def test_errors_of_the_full_mix_name_the_song(three, analyses, run_jobs, monkeypatch):
    client, set_id, songs = three

    def no_room(tracks, plans, path):
        raise MixError(f"{tracks[1].file}: no room")

    monkeypatch.setattr(jobs, "write_full_mix", no_room)
    render(client, set_id)
    run_jobs()
    failed = read(client, set_id)
    assert (failed["status"], failed["error"]) == ("failed", "Two: no room")

    def crash(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(jobs, "write_full_mix", crash)
    render(client, set_id)
    run_jobs()
    failed = read(client, set_id)
    assert (failed["status"], failed["error"]) == ("failed", "The full mix failed.")
    assert put_tracks(client, set_id, *songs[:2]).json()["error"] is None


def test_the_worker_gets_the_chosen_plans(three, sessions, run_jobs, monkeypatch, track):
    """The full mix must use the same plans as the previews, with every field."""
    client, set_id, songs = three
    analyses = [track(file=f"{i}.mp3") for i in range(3)]
    for song, analysis in zip(songs, analyses, strict=True):
        save(analysis, analysis_path(song))
    plans = build_variants(analyses[0], analyses[1])
    with sessions() as session:
        session.query(Mix).update({"plans": [jobs.plan_json(p) for p in plans]})
        session.commit()
    given = []

    def fake(tracks, plans, path):
        given.append(([t.file for t in tracks], plans, path))
        return [0.0, 100.0, 200.0], 300.0

    monkeypatch.setattr(jobs, "write_full_mix", fake)
    numbers = choices(client, set_id)
    render(client, set_id)
    jobs.render_set(set_id)
    jobs.render_set(set_id)  # the same job again finds nothing to do
    [(files, used, path)] = given
    assert path == set_path(set_id)
    for i, (number, plan_) in enumerate(zip(numbers, used, strict=True)):
        expected = plans[number - 1].to_dict() | {"a": files[i], "b": files[i + 1]}
        assert plan_.to_dict() == expected
        assert type(plan_.ramps[0]) is type(plans[0].ramps[0])
    found = read(client, set_id)
    assert (found["status"], found["duration_s"]) == ("ready", 300.0)
    assert [t["start_s"] for t in found["tracks"]] == [0.0, 100.0, 200.0]


def test_a_job_for_a_deleted_set_does_nothing(sessions, data_dir):
    jobs.render_set(2**31 - 1)
    assert not (data_dir / "sets").exists()


def test_a_set_that_lost_a_track_while_waiting_fails(three, sessions):
    client, set_id, (_, two, _) = three
    render(client, set_id)
    with sessions() as session:
        session.query(Track).filter_by(id=two).delete()
        session.commit()
    jobs.render_set(set_id)
    found = read(client, set_id)
    assert (found["status"], found["error"]) == ("failed", "Not all transitions are ready.")


def test_a_restarted_worker_continues_with_the_sets(three, sessions, monkeypatch):
    client, set_id, _ = three
    render(client, set_id)
    queue_module.queue.empty()  # as if Redis forgot it
    jobs.queue_waiting()
    queued = [(job.func_name.split(".")[-1], job.args[0]) for job in queue_module.queue.jobs]
    assert queued.count(("render_set", set_id)) == 1
    with sessions() as session:
        session.get(DjSet, set_id).status = "rendering"
        session.commit()
    set_path(set_id).parent.mkdir()
    unfinished, other = set_path(set_id).with_suffix(".tmp.mp3"), set_path(set_id + 1)
    unfinished.write_bytes(b"half a mix")
    other.write_bytes(b"a full mix")
    jobs.fail_interrupted()
    assert not unfinished.exists() and other.exists()
    found = read(client, set_id)
    assert (found["status"], found["error"]) == ("failed", "The full mix was interrupted.")
    assert render(client, set_id).status_code == 202


def test_a_change_in_one_set_leaves_the_others_alone(exported, api, sessions):
    ana, first, songs = exported
    bob = api("bob")
    second, theirs = new_set(ana, *songs), new_set(bob, *songs)
    with sessions() as session:
        for i, set_id in enumerate((second, theirs)):
            row = session.get(DjSet, set_id)
            row.status, row.duration_s = "ready", 100.0 + i
            session.query(SetTrack).filter_by(set_id=set_id).update({"start_s": 2.0 + i})
            set_path(set_id).write_bytes(b"another mix")
        session.commit()
    before = [full_mix_of(sessions, s) for s in (second, theirs)]
    assert pick(ana, first, 1, 2).status_code == 200
    assert put_tracks(ana, first, songs[2], songs[0], songs[1]).status_code == 200
    assert make_mixes(ana, first).status_code == 202
    assert ana.delete(f"/sets/{first}").status_code == 204
    assert [full_mix_of(sessions, s) for s in (second, theirs)] == before


def test_a_render_changes_only_its_own_set(three, sessions, monkeypatch, run_jobs, analyses):
    client, first, songs = three
    second = new_set(client, *songs)  # with the same mixes
    before = full_mix_of(sessions, second)

    def fake(tracks, plans, path):
        path.parent.mkdir()
        path.write_bytes(b"the full mix")
        return [0.0, 1.0, 2.0], 3.0

    monkeypatch.setattr(jobs, "write_full_mix", fake)
    render(client, first)
    run_jobs()
    status, duration, rows, sound = full_mix_of(sessions, first)
    assert (status, duration, sound) == ("ready", 3.0, b"the full mix")
    assert [start for *_, start in rows] == [0, 1, 2]
    assert full_mix_of(sessions, second) == before


def test_new_neighbours_get_the_mix_the_user_already_has(three, api, sessions, finish_mixes):
    ana, set_id, (one, two, three_) = three
    pick(ana, set_id, 1, 2)
    old = [t["mix_id"] for t in read(ana, set_id)["transitions"]]
    put_tracks(ana, set_id, one, three_, two)
    undone = put_tracks(ana, set_id, one, two, three_).json()["transitions"]
    assert [(t["mix_id"], t["picked"]) for t in undone] == [(old[0], False), (old[1], False)]

    # The newest one that didn't fail, for example from the studio.
    newer, broken = (
        ana.post("/mixes", json={"a_id": one, "b_id": two}).json()["id"] for _ in range(2)
    )
    with sessions() as session:
        session.get(Mix, broken).status = "failed"
        session.commit()
    second = new_set(ana, one, two, three_)
    found = read(ana, second)["transitions"]
    assert [(t["mix_id"], t["status"]) for t in found] == [(newer, "queued"), (old[1], "ready")]
    # The order of the songs counts, and so does the user.
    assert read(ana, new_set(ana, two, one))["transitions"][0]["status"] == "missing"
    bob = api("bob")
    assert read(bob, new_set(bob, one, two))["transitions"][0]["status"] == "missing"


def test_a_mix_in_two_sets_can_be_replaced_in_one(three, sessions, redis_down):
    client, first, songs = three
    second = new_set(client, *songs)
    shared = read(client, first)["transitions"][0]["mix_id"]
    with sessions() as session:
        session.get(Mix, shared).status = "failed"
        session.commit()
    assert make_mixes(client, first).status_code == 503  # only the new mix is deleted
    assert read(client, first)["transitions"][0]["status"] == "missing"
    assert read(client, second)["transitions"][0]["mix_id"] == shared


def test_after_a_new_analysis_the_transitions_are_made_again(exported, sessions, api, run_jobs):
    client, set_id, (one, two, three_) = exported
    other = client.post("/mixes", json={"a_id": three_, "b_id": one}).json()["id"]
    with sessions() as session:
        session.get(Mix, other).status = "ready"
        session.get(Mix, other).plans = []
        session.commit()
    boss = api("boss", role="admin")
    assert boss.post(f"/admin/tracks/{two}/reanalyse").status_code == 202
    assert client.get(f"/sets/{set_id}").json()["transitions"][0]["status"] == "ready"
    run_jobs()

    found = read(client, set_id)
    for transition in found["transitions"]:  # into the song and out of it
        assert (transition["status"], transition["error"]) == (
            "failed",
            "A song was analysed again",
        )
        assert (transition["options"], transition["problems"]) == ([], [])
    mix = client.get(f"/mixes/{found['transitions'][0]['mix_id']}").json()
    assert (mix["plans"], mix["problems"]) == (None, None)
    assert client.get(f"/mixes/{other}").json()["status"] == "ready"  # without this song
    # The old full mix still plays, until the transitions are made again.
    assert found["status"] == "ready"
    assert client.get(f"/sets/{set_id}/audio").status_code == 200
    refused = render(client, set_id)
    assert (refused.status_code, refused.json()["detail"]) == (409, "Make all transitions first")
    again = make_mixes(client, set_id).json()
    assert [t["status"] for t in again["transitions"]] == ["queued", "queued"]
    assert not is_exported(client, set_id)


def test_mixes_stay_when_a_new_analysis_fails(exported, monkeypatch, sessions, data_dir, track):
    client, set_id, (one, _, _) = exported
    save(track(), analysis_path(one))
    old = analysis_path(one).read_bytes()
    with sessions() as session:
        session.get(Track, one).status = "queued"
        session.commit()

    def crash(*args, **kwargs):
        raise RuntimeError("no preview")

    monkeypatch.setattr(jobs, "make_preview", crash)
    with pytest.raises(RuntimeError):
        jobs.analyse_track(one)
    assert analysis_path(one).read_bytes() == old
    assert [t["status"] for t in read(client, set_id)["transitions"]] == ["ready", "ready"]


def test_redis_down_does_not_bring_back_a_deleted_set(three, monkeypatch):
    client, set_id, _ = three

    def deleted_meanwhile(row_id):
        assert client.delete(f"/sets/{set_id}").status_code == 204
        raise RedisConnectionError("down")

    monkeypatch.setattr(sets, "enqueue_set", deleted_meanwhile)
    assert render(client, set_id).status_code == 503
    assert client.get(f"/sets/{set_id}").status_code == 404
