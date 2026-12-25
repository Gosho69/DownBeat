"""Real database and Redis, but nothing stays behind.

Every test runs inside one database transaction that is rolled back at the end, so it is safe
on the development database. Files go to a temporary folder and jobs go to a separate queue,
which run_jobs() empties with a real RQ worker.
"""

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from rq import Queue, SimpleWorker
from sqlalchemy.orm import sessionmaker

from downbeat.analysis import Analysis
from downbeat.api.main import app
from downbeat.core.settings import settings
from downbeat.db.models import User
from downbeat.db.session import engine, get_db
from downbeat.worker import jobs
from downbeat.worker import queue as queue_module

PASSWORD = "correct horse"


@pytest.fixture
def sessions(monkeypatch):
    """Sessions on one connection. Their commits are undone by the rollback at the end."""
    with engine.connect() as connection:
        transaction = connection.begin()
        maker = sessionmaker(connection, join_transaction_mode="create_savepoint")

        def override():
            with maker() as session:
                yield session

        monkeypatch.setitem(app.dependency_overrides, get_db, override)
        monkeypatch.setattr(jobs, "SessionLocal", maker)
        yield maker
        transaction.rollback()


@pytest.fixture
def db(sessions):
    with sessions() as session:
        yield session


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "use_mixscorer", False)  # whatever .env says
    return tmp_path


@pytest.fixture
def analysed(monkeypatch):
    """Replaces the real analysis, which has its own tests. Returns the files it was given."""
    files = []

    def fake_analyse(path, genre_group=None):
        files.append(path)
        return Analysis(
            file=str(path), duration_s=200.0, genre_group=genre_group, bpm=124.0, offset_s=0.1,
            steady_tempo=True, grid_error_ms=5.0, octave_fix="none", downbeat_agreement=1.0,
            key="A minor", camelot="8A", key_confidence=0.9, lufs=-9.5, peak_db=0.0,
            beats=[0.1], downbeats=[0.1], bars=[0.1], phrases=[0.1],
        )  # fmt: skip

    def fake_preview(analysis, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"a preview")

    monkeypatch.setattr(jobs, "analyse", fake_analyse)
    monkeypatch.setattr(jobs, "make_preview", fake_preview)
    return files


@pytest.fixture
def run_jobs(monkeypatch, analysed):
    queue = Queue("downbeat-tests", connection=queue_module.redis)
    monkeypatch.setattr(queue_module, "queue", queue)
    # burst: stop when the queue is empty
    yield lambda: SimpleWorker([queue], connection=queue.connection).work(burst=True)
    for registry in (queue, queue.finished_job_registry, queue.failed_job_registry):
        for job_id in registry.get_job_ids():
            queue.fetch_job(job_id).delete()


@pytest.fixture
def api(sessions, data_dir, run_jobs, monkeypatch):
    """Makes a client per user: api("ana") is logged in, api() is a guest."""
    monkeypatch.setattr(settings, "jwt_secret", "a secret for the tests, long enough")
    monkeypatch.setattr(settings, "cookie_secure", True)

    def make(name: str | None = None, role: str = "user") -> TestClient:
        # https, because the cookies are only sent over https.
        client = TestClient(app, base_url="https://testserver")
        if name:
            account = {"email": email(name), "password": PASSWORD}
            assert client.post("/auth/register", json=account).status_code == 201
            assert client.post("/auth/login", json=account).status_code == 200
            with sessions() as session:
                session.query(User).filter_by(email=email(name)).update({"role": role})
                session.commit()
        return client

    yield make
    for key in queue_module.redis.scan_iter("login:*@tests.example.com"):
        queue_module.redis.delete(key)


@pytest.fixture
def redis_down(monkeypatch):
    def fail(row_id):
        raise RedisConnectionError("down")

    monkeypatch.setattr("downbeat.api.tracks.enqueue_analysis", fail)
    monkeypatch.setattr("downbeat.api.mixes.enqueue_mix", fail)
    monkeypatch.setattr("downbeat.api.admin.enqueue_analysis", fail)


def email(name: str) -> str:
    return f"{name}@tests.example.com"
