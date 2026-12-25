import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.responses import FileResponse

from downbeat.analysis import AudioError, save
from downbeat.api import auth, mixes
from downbeat.api.main import app
from downbeat.api.mixes import read_analysis
from downbeat.core.files import analysis_path
from downbeat.db.models import Mix, Track, User
from downbeat.db.session import get_db
from downbeat.worker import jobs
from downbeat.worker import queue as queue_module
from downbeat.worker.queue import enqueue_mix

pytestmark = pytest.mark.integration

SR = 44100


@pytest.fixture
def add_track(sessions, data_dir, track):
    """Puts an analysed track with real sound into the library, or gives it to a user."""

    def add(title, owner=None, bars=24, status="ready", **analysis):
        audio = f"audio/{title}.wav"
        result = track(song=[("verse", bars)], file="/old/place.wav", **{"bpm": 160.0} | analysis)
        t = np.arange(int(result.duration_s * SR)) / SR
        (data_dir / "audio").mkdir(exist_ok=True)
        sf.write(data_dir / audio, 0.2 * np.sin(2 * np.pi * 220 * t), SR)
        with sessions() as session:
            owner_id = None
            if owner:
                email = f"{owner}@tests.example.com"
                owner_id = session.query(User.id).filter_by(email=email).scalar()
            row = Track(
                title=title, source="upload", audio_path=audio, status=status, owner_id=owner_id
            )
            session.add(row)
            session.commit()
            save(result, analysis_path(row.id))
            return row.id

    return add


def ask(client, a, b):
    return client.post("/mixes", json={"a_id": a, "b_id": b})


def test_two_tracks_give_five_mixes(api, add_track, run_jobs, data_dir):
    client = api("ana")
    a, b = add_track("One"), add_track("Two", owner="ana")
    response = ask(client, a, b)
    assert response.status_code == 202
    mix_id = response.json()["id"]
    waiting = client.get(f"/mixes/{mix_id}").json()
    assert (waiting["status"], waiting["plans"]) == ("queued", None)
    assert client.get(f"/mixes/{mix_id}/audio/1").status_code == 409
    run_jobs()

    mix = client.get(f"/mixes/{mix_id}").json()
    assert (mix["status"], mix["a"]["title"], mix["b"]["title"]) == ("ready", "One", "Two")
    assert mix["problems"] == []
    assert len(mix["plans"]) == 5
    assert mix["plans"][0]["score"] >= mix["plans"][4]["score"]
    for plan in mix["plans"]:
        assert plan["name"] and plan["reasons"] and plan["tutorial"] and plan["ramps"]
    assert str(data_dir) not in json.dumps(mix)
    for number in range(1, 6):
        sound = client.get(f"/mixes/{mix_id}/audio/{number}")
        assert (sound.status_code, sound.headers["content-type"]) == (200, "audio/mpeg")
        assert sound.headers["cache-control"] == "no-store"
        technique = mix["plans"][number - 1]["technique"]
        file = data_dir / f"mixes/app/{mix_id}/{number}-{technique}.mp3"
        assert sound.content == file.read_bytes()
    assert client.get(f"/mixes/{mix_id}/audio/6").status_code == 422
    [in_list] = client.get("/mixes").json()
    assert (in_list["id"], in_list["status"]) == (mix_id, "ready")
    assert "plans" not in in_list


def test_songs_that_do_not_fit_are_mixed_with_a_warning(api, add_track, run_jobs):
    client = api("ana")
    mix_id = ask(client, add_track("One"), add_track("Two", bpm=125.0, camelot="3B")).json()["id"]
    run_jobs()
    mix = client.get(f"/mixes/{mix_id}").json()
    assert (mix["status"], len(mix["plans"])) == ("ready", 5)
    assert "160 and 125 BPM" in mix["problems"][0]


def test_a_short_track_fails_with_its_title(api, add_track, run_jobs):
    client = api("ana")
    mix_id = ask(client, add_track("One"), add_track("Jingle", bars=10)).json()["id"]
    run_jobs()
    mix = client.get(f"/mixes/{mix_id}").json()
    error = "Jingle is too short to mix: it has 10 bars and needs 24"
    assert (mix["status"], mix["error"]) == ("failed", error)


def test_unexpected_error_marks_the_mix_failed(api, add_track, run_jobs, monkeypatch):
    def crash(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(jobs, "write_variants", crash)
    client = api("ana")
    mix_id = ask(client, add_track("One"), add_track("Two")).json()["id"]
    run_jobs()
    mix = client.get(f"/mixes/{mix_id}").json()
    assert (mix["status"], mix["error"]) == ("failed", "The mix failed.")


def test_only_two_different_analysed_tracks_can_be_mixed(api, add_track):
    client = api("ana")
    a = add_track("One")
    assert ask(client, a, a).status_code == 400
    assert ask(client, a, add_track("New", status="queued")).status_code == 409
    assert ask(client, a, 2**31 - 1).status_code == 404
    assert ask(client, a, 2**31).status_code == 422
    assert client.get("/mixes").json() == []
    assert client.get("/mixes", params={"offset": 2**63}).status_code == 422


def test_a_mix_belongs_to_one_user(api, add_track, run_jobs):
    ana, bob = api("ana"), api("bob")
    a, b, private = add_track("One"), add_track("Two"), add_track("Mine", owner="ana")
    mix_id = ask(ana, a, b).json()["id"]
    run_jobs()
    assert bob.get(f"/mixes/{mix_id}").status_code == 404
    assert bob.get(f"/mixes/{mix_id}/audio/1").status_code == 404
    assert bob.get("/mixes").json() == []
    assert ask(bob, a, private).status_code == 404
    assert api("boss", role="admin").get(f"/mixes/{mix_id}").status_code == 200


def test_a_missing_audio_file_is_named_by_its_title(api, add_track, run_jobs, data_dir):
    client = api("ana")
    # The file name of the first track is the end of the file name of the second one.
    a, b = add_track("234"), add_track("1234")
    (data_dir / "audio/1234.wav").unlink()
    mix_id = ask(client, a, b).json()["id"]
    run_jobs()
    assert client.get(f"/mixes/{mix_id}").json()["error"] == "file not found: 1234"


def test_a_damaged_audio_file_is_named_by_its_title():
    titles = {Path("audio/234.mp3"): "One", Path("audio/1234.mp3"): "Two"}
    error = AudioError("not an audio file: 1234.mp3")
    assert jobs.with_titles(error, titles) == "not an audio file: Two"


def test_a_track_that_was_analysed_again_is_read_again(data_dir, track):
    save(track(bpm=120.0), analysis_path(1))
    assert read_analysis(1).bpm == 120.0
    save(track(bpm=130.0), analysis_path(1))
    assert read_analysis(1).bpm == 130.0


def test_missing_files_give_404(api, add_track, run_jobs, data_dir):
    client = api("ana")
    a, b = add_track("One"), add_track("Two")
    mix_id = ask(client, a, b).json()["id"]
    run_jobs()
    shutil.rmtree(data_dir / "mixes")
    (data_dir / "audio/Two.wav").unlink()
    analysis_path(b).unlink()
    for url in [
        f"/mixes/{mix_id}/audio/1",
        f"/tracks/{b}/audio",
        f"/tracks/{b}/preview",
        f"/tracks/{b}/analysis",
        f"/tracks/{b}/matches",
    ]:
        assert client.get(url).status_code == 404
    found = client.get(f"/tracks/{a}/matches")  # the other songs can still be compared
    assert found.status_code == 200
    assert b not in [m["track"]["id"] for m in found.json()]


def test_sending_audio_does_not_hold_a_database_connection(api, add_track, monkeypatch):
    client = api("ana")
    track_id = add_track("One")
    get_test_db = app.dependency_overrides[get_db]
    events = []

    def watched_db():
        yield from get_test_db()
        events.append("connection closed")

    class WatchedResponse(FileResponse):
        async def __call__(self, scope, receive, send):
            events.append("sending")
            await super().__call__(scope, receive, send)

    monkeypatch.setitem(app.dependency_overrides, get_db, watched_db)
    monkeypatch.setattr("downbeat.api.deps.FileResponse", WatchedResponse)
    assert client.get(f"/tracks/{track_id}/audio").status_code == 200
    assert events == ["connection closed", "sending"]


def test_slow_work_does_not_hold_a_database_connection(api, add_track, sessions, monkeypatch):
    client = api("ana")
    track_id, _ = add_track("One"), add_track("Two")
    requests, holding = [], []

    def watched_db():
        with sessions() as session:
            requests.append(session)
            yield session

    def watch(module, name):
        real = getattr(module, name)

        def watched(*args):
            holding.append((name, requests[-1].in_transaction()))
            return real(*args)

        monkeypatch.setattr(module, name, watched)

    monkeypatch.setitem(app.dependency_overrides, get_db, watched_db)
    watch(auth, "verify_password")
    watch(mixes, "song_fit")
    account = {"email": "ana@tests.example.com", "password": "correct horse"}
    assert client.post("/auth/login", json=account).status_code == 200
    assert len(client.get(f"/tracks/{track_id}/matches").json()) == 1
    assert holding == [("verify_password", False), ("song_fit", False)]


def test_guests_cannot_mix(api):
    guest = api()
    assert ask(guest, 1, 2).status_code == 401
    for url in ["/mixes", "/mixes/1", "/mixes/1/audio/1", "/tracks/1/matches"]:
        assert guest.get(url).status_code == 401


def test_without_redis_no_mix_is_kept(api, add_track, redis_down):
    client = api("ana")
    assert ask(client, add_track("One"), add_track("Two")).status_code == 503
    assert client.get("/mixes").json() == []


def test_the_newest_mix_comes_first(api, add_track):
    client = api("ana")
    a, b = add_track("One"), add_track("Two")
    first, second = ask(client, a, b).json()["id"], ask(client, b, a).json()["id"]
    assert [m["id"] for m in client.get("/mixes").json()] == [second, first]
    assert [m["id"] for m in client.get("/mixes", params={"offset": 1}).json()] == [first]


def test_a_job_for_a_deleted_mix_does_nothing(sessions):
    jobs.mix_tracks(2**31 - 1)


def test_a_restarted_worker_fails_the_interrupted_mix(api, add_track, sessions):
    mix_id = ask(api("ana"), add_track("One"), add_track("Two")).json()["id"]
    with sessions() as session:
        session.get(Mix, mix_id).status = "mixing"
        session.commit()
    jobs.fail_interrupted()
    with sessions() as session:
        mix = session.get(Mix, mix_id)
        assert (mix.status, mix.error) == ("failed", "The mix was interrupted.")


def test_a_user_has_at_most_five_unfinished_mixes(api, add_track, run_jobs):
    ana, bob = api("ana"), api("bob")
    a, b = add_track("One"), add_track("Two")
    assert [ask(ana, a, b).status_code for _ in range(6)] == [202] * 5 + [429]
    assert ask(bob, a, b).status_code == 202
    run_jobs()
    assert ask(ana, a, b).status_code == 202


def test_a_restarted_worker_queues_lost_jobs_again(api, add_track, run_jobs):
    client = api("ana")
    a, b = add_track("One"), add_track("Two")
    lost, kept = ask(client, a, b).json()["id"], ask(client, b, a).json()["id"]
    lost_track = add_track("New", status="queued")
    queue_module.queue.jobs[0].delete()  # as if Redis forgot it
    jobs.queue_waiting()
    queued = [(job.func_name.split(".")[-1], job.args[0]) for job in queue_module.queue.jobs]
    for job in [("mix_tracks", lost), ("mix_tracks", kept), ("analyse_track", lost_track)]:
        assert queued.count(job) == 1


def test_a_mix_job_that_runs_twice_does_the_work_once(api, add_track, run_jobs, monkeypatch):
    calls = []
    real = jobs.write_variants
    monkeypatch.setattr(jobs, "write_variants", lambda *args: calls.append(1) or real(*args))
    mix_id = ask(api("ana"), add_track("One"), add_track("Two")).json()["id"]
    enqueue_mix(mix_id)
    run_jobs()
    assert len(calls) == 1


def test_matches_are_songs_that_fit(api, add_track, sessions, data_dir):
    ana, bob = api("ana"), api("bob")
    with sessions() as session:  # tracks of the real library have no files in the test folder
        session.query(Track).filter(Track.owner_id.is_(None)).update({"status": "queued"})
        session.commit()
    a = add_track("One", camelot="8A")
    same = add_track("Same", camelot="8A")
    minor = add_track("Relative major", camelot="8B")
    add_track("Wrong key", camelot="2A")
    add_track("Wrong tempo", bpm=125.0)
    add_track("Too short", bars=23)
    waiting = add_track("Not ready", status="queued")
    mine = add_track("Mine", owner="ana", camelot="9A")

    def matches(client, **params):
        return [m["track"]["id"] for m in client.get(f"/tracks/{a}/matches", params=params).json()]

    assert set(matches(ana)) == {same, mine, minor}
    assert matches(ana)[-1] == minor  # major against minor counts as another mood
    assert mine not in matches(bob)
    assert len(matches(ana, limit=1)) == 1
    assert ana.get(f"/tracks/{waiting}/matches").status_code == 409
