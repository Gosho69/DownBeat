"""A backup and a restore between two throwaway databases on this computer.

The database in .env is not used. Skipped without a Postgres on localhost, see README, Backup
and demo.
"""

import os
import shutil
import subprocess

import psycopg
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from downbeat.core.settings import ROOT_DIR
from downbeat.db.models import Mix, Track, TrackEmbedding, User

pytestmark = pytest.mark.integration

NAMES = ("downbeat_test_from", "downbeat_test_to")


@pytest.fixture
def databases():
    """The addresses of two databases with empty tables."""
    if not shutil.which("pg_dump"):
        pytest.skip("pg_dump is not installed")
    try:
        server = psycopg.connect("host=localhost dbname=postgres", autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("no Postgres on localhost")
    with server:
        for name in NAMES:
            server.execute(f"DROP DATABASE IF EXISTS {name}")
            server.execute(f"CREATE DATABASE {name}")
        urls = [f"postgresql+psycopg://localhost/{name}" for name in NAMES]
        for url in urls:
            run(url, "alembic", "upgrade", "head")
        yield urls
        for name in NAMES:
            server.execute(f"DROP DATABASE {name} WITH (FORCE)")


def run(url, *command, **env):
    return subprocess.run(
        command, cwd=ROOT_DIR / "backend", env=os.environ | {"DATABASE_URL": url} | env,
        capture_output=True, text=True, check=command[0] == "alembic",
    )  # fmt: skip


def test_backup_and_restore(databases, tmp_path):
    old, new = databases
    with Session(create_engine(old)) as db:
        user = User(email="ana@example.com", password_hash="x")
        songs = [Track(title=t, source="jamendo", audio_path=t) for t in ("Първа", "Two\n\t'\\")]
        db.add_all([user, *songs])
        db.flush()
        db.add(Mix(user_id=user.id, a_id=songs[0].id, b_id=songs[1].id, plans=[{"score": 0.5}]))
        db.add(TrackEmbedding(track_id=songs[0].id, embedding=[0.25] * 1024))
        db.commit()

    made = run(old, "downbeat", "backup", DATA_DIR=str(tmp_path))
    assert made.returncode == 0, made.stderr
    restored = run(new, "downbeat", "restore", DATA_DIR=str(tmp_path))
    assert restored.returncode == 0, restored.stderr
    assert "1 users, 2 tracks, 1 mixes" in restored.stdout

    with Session(create_engine(new)) as db:
        assert db.scalars(select(Track.title).order_by(Track.id)).all() == ["Първа", "Two\n\t'\\"]
        assert db.scalar(select(Mix.plans)) == [{"score": 0.5}]
        assert db.scalar(select(TrackEmbedding.embedding))[1023] == 0.25
        db.add(User(email="new@example.com", password_hash="x"))  # gets the next id
        db.commit()

    again = run(new, "downbeat", "restore", DATA_DIR=str(tmp_path))
    assert again.returncode == 1
    assert "already has data" in again.stderr
    with Session(create_engine(new)) as db:
        assert db.scalar(select(func.count(User.id))) == 2
