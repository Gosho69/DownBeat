import subprocess

import pytest
from sqlalchemy import URL, create_engine

from downbeat.core.settings import settings
from downbeat.db import backup as backup_module
from downbeat.db.backup import BackupError, backup, newest_backup


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    url = URL.create("postgresql+psycopg", "ana", "p@ss", "db.example.com", 5432, "postgres")
    monkeypatch.setattr(backup_module, "engine", create_engine(url))


def fake_pg_dump(monkeypatch, exit_code):
    calls = []

    def run(command, env, check):
        calls.append((command, env))
        file = next(arg for arg in command if arg.startswith("--file="))
        with open(file.removeprefix("--file="), "w") as f:
            f.write("rows")
        if exit_code:
            raise subprocess.CalledProcessError(exit_code, command)

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_password_is_not_in_the_arguments(monkeypatch):
    calls = fake_pg_dump(monkeypatch, 0)
    assert backup().read_text() == "rows"
    [(command, env)] = calls
    assert "--dbname=postgresql://ana@db.example.com:5432/postgres" in command
    assert env["PGPASSWORD"] == "p@ss"


def test_failed_backup_leaves_no_file(monkeypatch, tmp_path):
    fake_pg_dump(monkeypatch, 1)
    with pytest.raises(BackupError):
        backup()
    assert list((tmp_path / "backups").iterdir()) == []


def test_newest_backup(tmp_path):
    with pytest.raises(BackupError, match="make backup"):
        newest_backup()
    (tmp_path / "backups").mkdir()
    for day in ("2027-01-02-090000", "2026-12-31-100000"):
        (tmp_path / "backups" / f"downbeat-{day}.dump").touch()
    assert newest_backup().name == "downbeat-2027-01-02-090000.dump"
