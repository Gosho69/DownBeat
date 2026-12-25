"""The real worker loop, when Redis or the database goes away in the middle of it."""

import os
import signal

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from rq import SimpleWorker
from rq.timeouts import JobTimeoutException
from sqlalchemy.exc import OperationalError

from downbeat.db.models import Track
from downbeat.worker import jobs, main
from downbeat.worker import queue as queue_module

pytestmark = pytest.mark.integration


@pytest.fixture
def tracks(sessions, data_dir, run_jobs, monkeypatch):
    """Two waiting tracks, and nothing else for the worker to do."""
    monkeypatch.setattr(main, "queue", queue_module.queue)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    with sessions() as session:
        session.query(Track).filter_by(status="queued").update({"status": "failed"})
        rows = [
            Track(title=name, source="upload", audio_path=f"audio/{name}.mp3", status="queued")
            for name in ("one", "two")
        ]
        session.add_all(rows)
        session.commit()
        return [row.id for row in rows]


@pytest.fixture
def after_job(monkeypatch):
    """Calls the given function at the end of every job. The last one asks the worker to stop."""
    real = SimpleWorker.perform_job
    done = []

    def set_up(jobs_to_do, action=lambda number: None):
        def perform_job(self, *args):
            result = real(self, *args)
            done.append(1)
            if len(done) == jobs_to_do:
                os.kill(os.getpid(), signal.SIGTERM)  # like Ctrl+C in the terminal
            action(len(done))
            return result

        monkeypatch.setattr(SimpleWorker, "perform_job", perform_job)

    return set_up


def break_database(monkeypatch, sessions, failures):
    """The database can't be reached for this many tries, from the end of the analysis on."""
    left = [OperationalError("UPDATE", {}, Exception("connection refused"))] * failures
    real_preview = jobs.make_preview

    def broken():
        if left:
            raise left.pop()
        return sessions()

    def make_preview(*args):
        real_preview(*args)
        monkeypatch.setattr(jobs, "SessionLocal", broken)

    monkeypatch.setattr(jobs, "make_preview", make_preview)


def statuses(sessions, tracks):
    with sessions() as session:
        return [session.get(Track, track_id).status for track_id in tracks]


def test_the_worker_goes_on_after_redis_stopped(sessions, tracks, analysed, after_job):
    def lose_redis(number):
        if number == 1:
            queue_module.queue.empty()  # it comes back without its jobs
            raise RedisConnectionError("down")

    after_job(2, lose_redis)
    main.main()
    assert statuses(sessions, tracks) == ["ready", "ready"]
    assert len(analysed) == 2  # nothing ran twice


def test_the_worker_finds_waiting_songs_when_redis_lost_its_jobs(
    sessions, tracks, analysed, after_job
):
    after_job(2, lambda number: number == 1 and queue_module.queue.empty())
    main.main()
    assert statuses(sessions, tracks) == ["ready", "ready"]
    assert len(analysed) == 2


def test_the_worker_stops_when_asked_while_redis_is_away(sessions, tracks, after_job, monkeypatch):
    def lose_redis(number):
        raise RedisConnectionError("down")

    after_job(1, lose_redis)
    main.main()
    assert statuses(sessions, tracks) == ["ready", "queued"]


def test_a_database_break_does_not_lose_the_result(
    sessions, tracks, analysed, after_job, monkeypatch
):
    break_database(monkeypatch, sessions, failures=20)
    after_job(2)
    main.main()
    assert statuses(sessions, tracks) == ["ready", "ready"]
    assert len(analysed) == 2


def test_a_job_that_could_not_save_does_not_stay_half_done(
    sessions, tracks, after_job, monkeypatch
):
    real = jobs.store

    def time_is_up(write):  # the database was away until the time limit of the job
        monkeypatch.setattr(jobs, "store", real)
        raise JobTimeoutException

    monkeypatch.setattr(jobs, "store", time_is_up)
    after_job(2)
    main.main()
    assert statuses(sessions, tracks) == ["failed", "ready"]


def test_the_worker_waits_for_the_database_at_the_start(sessions, tracks, after_job, monkeypatch):
    left = [OperationalError("UPDATE", {}, Exception("connection refused"))] * 3

    def broken():
        if left:
            raise left.pop()
        return sessions()

    monkeypatch.setattr(jobs, "SessionLocal", broken)
    after_job(2)
    main.main()
    assert statuses(sessions, tracks) == ["ready", "ready"]
