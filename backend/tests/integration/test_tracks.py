import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from downbeat.analysis import AudioError
from downbeat.analysis.audio import Tags
from downbeat.api import tracks
from downbeat.db.models import Track, User
from downbeat.worker import jobs
from downbeat.worker.queue import enqueue_analysis

pytestmark = pytest.mark.integration


def upload(client, filename="Night Drive.mp3", body=b"some audio", **params):
    return client.post("/tracks", params={"filename": filename, **params}, content=body)


def stored_files(data_dir):
    return list((data_dir / "uploads").glob("*"))


def own_tracks(client):
    """Without the library, which may be filled in the development database."""
    return [t for t in client.get("/tracks").json() if t["owner_id"] is not None]


def add_library_track(sessions, **values) -> int:
    with sessions() as session:
        track = Track(title="Library song", source="jamendo", audio_path="audio/1.mp3", **values)
        session.add(track)
        session.commit()
        return track.id


def test_upload_is_stored_and_analysed(api, analysed, data_dir, run_jobs):
    client = api("ana")
    response = upload(client, artist="Ana")
    assert response.status_code == 202
    track_id = response.json()["id"]
    assert client.get(f"/tracks/{track_id}").json()["status"] == "queued"
    run_jobs()

    track = client.get(f"/tracks/{track_id}").json()
    assert (track["title"], track["artist"], track["status"]) == ("Night Drive", "Ana", "ready")
    assert (track["bpm"], track["key_camelot"], track["lufs"]) == (124.0, "8A", -9.5)
    assert "audio_path" not in track

    [stored] = stored_files(data_dir)
    assert stored.read_bytes() == b"some audio"
    assert "Night" not in stored.name
    assert analysed == [stored]

    analysis = client.get(f"/tracks/{track_id}/analysis").json()
    assert analysis["bars"] == [0.1] * 24
    assert analysis["preview_start_s"] == 0
    assert "file" not in analysis
    part = client.get(f"/tracks/{track_id}/audio", headers={"Range": "bytes=0-3"})
    assert (part.status_code, part.content) == (206, b"some")
    assert part.headers["cache-control"] == "no-store"  # or the next user could open it


def test_upload_gets_a_preview_and_keeps_its_genre(api, run_jobs):
    client = api("ana")
    track_id = upload(client, genre="latin").json()["id"]
    assert client.get(f"/tracks/{track_id}/preview").status_code == 409
    run_jobs()
    preview = client.get(f"/tracks/{track_id}/preview")
    assert (preview.content, preview.headers["cache-control"]) == (b"a preview", "no-store")
    assert client.get(f"/tracks/{track_id}").json()["genre"] == "latin"
    assert client.get(f"/tracks/{track_id}/analysis").json()["genre_group"] == "latin"
    assert upload(client, genre="polka").status_code == 422


@pytest.mark.parametrize(
    "tags, given, expected",
    [
        (Tags("One", "Ana", "USRC17607839"), {}, ("One", "Ana", "USRC17607839")),
        # What the user typed stays.
        (Tags("One", "Ana", "USRC17607839"), {"artist": "Me"}, ("Me - Two", "Me", "USRC17607839")),
        # The file name can still name the artist, so a title alone doesn't replace it.
        (Tags(title="One"), {}, ("Me - Two", None, None)),
        (Tags(artist="Ana"), {}, ("Me - Two", "Ana", None)),
        (Tags(), {}, ("Me - Two", None, None)),
    ],
)
def test_the_tags_of_the_file_fill_in_what_is_missing(
    api, sessions, run_jobs, monkeypatch, tags, given, expected
):
    monkeypatch.setattr(jobs, "read_tags", lambda path: tags)
    track_id = upload(api("ana"), "Me - Two.mp3", **given).json()["id"]
    run_jobs()
    with sessions() as session:
        track = session.get(Track, track_id)
        assert (track.title, track.artist, track.isrc) == expected
        assert track.status == "ready"


def test_bad_uploads_are_refused_and_not_kept(api, data_dir, monkeypatch):
    monkeypatch.setattr(tracks, "MAX_BYTES", 1000)
    client = api("ana")
    assert upload(client, "virus.exe").status_code == 400
    assert upload(client, "../../etc/passwd").status_code == 400
    assert upload(client, "empty.mp3", b"").status_code == 400
    assert upload(client, "big.mp3", b"x" * 1001).status_code == 413
    assert upload(client, genre="polka").status_code == 422
    assert upload(client, title="x" * 201).status_code == 422
    assert stored_files(data_dir) == []
    assert own_tracks(client) == []


def test_one_user_can_have_only_a_few_waiting_uploads(api, data_dir, run_jobs, monkeypatch):
    monkeypatch.setattr(tracks, "MAX_WAITING", 2)
    ana, bob = api("ana"), api("bob")
    assert [upload(ana).status_code for _ in range(3)] == [202, 202, 429]
    assert len(stored_files(data_dir)) == 2
    assert upload(bob).status_code == 202
    run_jobs()
    assert upload(ana).status_code == 202


def test_uploads_stop_before_the_disk_is_full(api, data_dir, monkeypatch):
    monkeypatch.setattr(tracks, "MIN_FREE_BYTES", 2**60)
    assert upload(api("ana")).status_code == 507
    assert stored_files(data_dir) == []


def test_an_upload_stops_when_the_disk_fills_up_on_the_way(db, data_dir, monkeypatch):
    class Request:
        async def stream(self):
            yield b"first part"
            monkeypatch.setattr(tracks, "MIN_FREE_BYTES", 2**60)  # other uploads took the space
            yield b"second part"

    with pytest.raises(HTTPException) as refused:
        asyncio.run(tracks.save_upload(Request(), db, user=User(id=1), filename="a.mp3"))
    assert refused.value.status_code == 507
    assert stored_files(data_dir) == []


def test_a_nul_character_is_refused(api, data_dir):
    client = api("ana")
    assert client.get("/tracks", params={"q": "a\0b"}).status_code == 422
    assert upload(client, "a\0b.mp3").status_code == 422
    assert upload(client, title="a\0b").status_code == 422
    assert upload(client, artist="a\0b").status_code == 422
    assert stored_files(data_dir) == []


def test_a_slow_upload_does_not_hold_a_database_connection(db, data_dir):
    held = []

    class SlowRequest:
        async def stream(self):
            held.append(db.in_transaction())
            yield b"some audio"

    db.scalar(select(1))  # like the login check, which takes a connection
    asyncio.run(tracks.save_upload(SlowRequest(), db, user=User(id=1), filename="a.mp3"))
    assert held == [False]


def test_file_that_is_not_audio_fails_with_a_reason(api, run_jobs, monkeypatch):
    def refuse(path, genre_group):
        raise AudioError(f"not an audio file: {path.name}")

    monkeypatch.setattr(jobs, "analyse", refuse)
    client = api("ana")
    track_id = upload(client).json()["id"]
    run_jobs()
    track = client.get(f"/tracks/{track_id}").json()
    assert track["status"] == "failed"
    assert track["error"] == "not an audio file: Night Drive"
    assert client.get(f"/tracks/{track_id}/analysis").status_code == 409


def test_unexpected_error_marks_the_track_failed(api, run_jobs, monkeypatch):
    def crash(path, genre_group):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(jobs, "analyse", crash)
    client = api("ana")
    track_id = upload(client).json()["id"]
    run_jobs()
    track = client.get(f"/tracks/{track_id}").json()
    assert (track["status"], track["error"]) == ("failed", "The analysis failed.")


def test_upload_without_redis_leaves_nothing_behind(api, data_dir, redis_down):
    client = api("ana")
    assert upload(client).status_code == 503
    assert stored_files(data_dir) == []
    assert own_tracks(client) == []


def test_upload_without_the_database_leaves_no_file(db, data_dir, monkeypatch):
    def fail(*args, **kwargs):
        raise OperationalError("SELECT", None, Exception("down"))

    track = Track(title="One", source="upload", audio_path="uploads/one.mp3")
    path = data_dir / track.audio_path
    path.parent.mkdir()
    path.write_bytes(b"some audio")
    monkeypatch.setattr(db, "refresh", fail)
    with pytest.raises(OperationalError):
        tracks.upload_track(db, User(), track)
    assert stored_files(data_dir) == []


def test_a_track_that_could_not_be_deleted_keeps_its_file(db, data_dir, redis_down, monkeypatch):
    """The worker queues it again when it starts, and then it needs the file."""
    user = User(email="ana@tests.example.com", password_hash="x")
    db.add(user)
    db.commit()

    def fail(*args):
        raise OperationalError("DELETE", None, Exception("down"))

    track = Track(owner_id=user.id, title="One", source="upload", audio_path="uploads/one.mp3")
    path = data_dir / track.audio_path
    path.parent.mkdir()
    path.write_bytes(b"some audio")
    monkeypatch.setattr(db, "delete", fail)
    with pytest.raises(OperationalError):
        tracks.upload_track(db, user, track)
    assert db.get(Track, track.id).status == "queued"
    assert stored_files(data_dir) == [path]


def test_guests_can_only_log_in(api, data_dir):
    guest = api()
    assert upload(guest).status_code == 401
    assert not (data_dir / "uploads").exists()
    for url in [
        "/tracks",
        "/tracks/1",
        "/tracks/1/analysis",
        "/tracks/1/audio",
        "/tracks/1/preview",
    ]:
        assert guest.get(url).status_code == 401
    assert guest.get("/admin/jobs").status_code == 401
    assert guest.post("/admin/tracks/1/reanalyse").status_code == 401


def test_users_cannot_reach_each_others_tracks(api):
    track_id = upload(api("ana")).json()["id"]
    bob = api("bob")
    for part in ["", "/analysis", "/audio", "/preview"]:
        assert bob.get(f"/tracks/{track_id}{part}").status_code == 404
    assert own_tracks(bob) == []
    assert bob.get("/tracks/99999999999").status_code == 422  # too large for an id


def test_everyone_sees_the_library(api, sessions):
    track_id = add_library_track(sessions)
    assert api("ana").get(f"/tracks/{track_id}").json()["owner_id"] is None
    ids = [t["id"] for t in api("bob").get("/tracks").json()]
    assert track_id in ids


def test_a_user_can_list_only_their_own_tracks(api, sessions):
    library_id = add_library_track(sessions)
    client = api("ana")
    track_id = upload(client).json()["id"]
    upload(api("bob"))
    assert library_id in [t["id"] for t in client.get("/tracks").json()]
    assert [t["id"] for t in client.get("/tracks", params={"mine": True}).json()] == [track_id]


def test_search_and_pages(api):
    client = api("ana")
    for name in ["One.mp3", "Two.mp3", "100%.mp3"]:
        upload(client, name, artist="Search Test")

    def titles(**params):
        return [t["title"] for t in client.get("/tracks", params=params).json()]

    assert titles(q="search test") == ["100%", "Two", "One"]  # newest first
    assert titles(q="search test", limit=1, offset=1) == ["Two"]
    assert titles(q="%") == ["100%"]  # % is a normal character here
    assert client.get("/tracks", params={"limit": 1000}).status_code == 422
    assert client.get("/tracks", params={"offset": 2**63}).status_code == 422


def test_admin_endpoints_need_an_admin(api, analysed, run_jobs):
    ana = api("ana")
    track_id = upload(ana).json()["id"]
    run_jobs()
    assert ana.get("/admin/jobs").status_code == 403
    assert ana.post(f"/admin/tracks/{track_id}/reanalyse").status_code == 403

    admin = api("boss", role="admin")
    assert admin.get(f"/tracks/{track_id}").status_code == 200
    assert admin.post(f"/admin/tracks/{track_id}/reanalyse").status_code == 202
    run_jobs()
    assert len(analysed) == 2


def test_reanalyse_without_redis_keeps_the_track_ready(api, sessions, redis_down):
    track_id = add_library_track(sessions, status="ready")
    admin = api("boss", role="admin")
    assert admin.post(f"/admin/tracks/{track_id}/reanalyse").status_code == 503
    assert admin.get(f"/tracks/{track_id}").json()["status"] == "ready"


def test_admin_sees_failed_tracks(api, sessions):
    track_id = add_library_track(sessions, status="failed", error="no beats")
    jobs_list = api("boss", role="admin").get("/admin/jobs").json()
    assert track_id in [t["id"] for t in jobs_list]


def test_a_job_that_runs_twice_does_the_work_once(api, analysed, run_jobs):
    track_id = upload(api("ana")).json()["id"]
    enqueue_analysis(track_id)
    run_jobs()
    assert len(analysed) == 1


def test_a_restarted_worker_fails_the_interrupted_track(sessions):
    track_id = add_library_track(sessions, status="analysing")
    jobs.fail_interrupted()
    with sessions() as session:
        track = session.get(Track, track_id)
        assert (track.status, track.error) == ("failed", "The analysis was interrupted.")
