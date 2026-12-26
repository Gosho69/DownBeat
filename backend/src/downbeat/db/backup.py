"""Save the rows of all tables to one file with pg_dump, and load them with pg_restore.

A backup has only rows, no tables. The tables come from the migrations, so the same file fits
Supabase and a Postgres on this Mac, which keep the vector extension in different places.
"""

import os
import subprocess
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import ProgrammingError

from downbeat.core.files import data_path
from downbeat.db.models import Base
from downbeat.db.session import engine


class BackupError(Exception):
    pass


def backup() -> Path:
    """Write a new file to data/backups/. It only reads from the database."""
    path = data_path("backups") / f"downbeat-{datetime.now():%Y-%m-%d-%H%M%S}.dump"
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_suffix(".tmp")  # so that a half written file never counts as a backup
    try:
        # alembic_version is left out, because the migrations fill it in themselves.
        run(
            "pg_dump", "--format=custom", "--data-only", "--schema=public",
            "--exclude-table=alembic_version", f"--file={unfinished}",
        )  # fmt: skip
        unfinished.rename(path)
    finally:
        unfinished.unlink(missing_ok=True)
    return path


def newest_backup() -> Path:
    files = sorted(data_path("backups").glob("downbeat-*.dump"))  # the date in the name sorts them
    if not files:
        raise BackupError("There is no backup in data/backups/. Run make backup first.")
    return files[-1]


def restore(path: Path) -> None:
    """Load a backup into empty tables. All of it or, after an error, nothing."""
    if not path.is_file():
        raise BackupError(f"There is no file {path}")
    try:
        rows = count_rows()
    except ProgrammingError:
        raise BackupError("The tables are missing or too old. Run make migrate first.") from None
    if any(rows.values()):
        raise BackupError("This database already has data. A backup only goes into empty tables.")
    run("pg_restore", "--data-only", "--single-transaction", str(path))


def count_rows() -> dict[str, int]:
    with engine.connect() as db:
        return {
            name: db.scalar(select(func.count()).select_from(table))
            for name, table in Base.metadata.tables.items()
        }


def run(program: str, *args: str) -> None:
    """Run a Postgres program on the database of the app."""
    url = engine.url.set(drivername="postgresql")
    # Every program on the Mac can read the arguments, so the password goes another way.
    address = url._replace(password=None).render_as_string()
    env = os.environ | {"PGPASSWORD": url.password or ""}
    try:
        subprocess.run(
            [program, "--no-password", f"--dbname={address}", *args], env=env, check=True
        )
    except FileNotFoundError:
        raise BackupError(f"{program} is missing (see README, Backup and demo)") from None
    except subprocess.CalledProcessError:
        raise BackupError(f"{program} failed, its message is above") from None
