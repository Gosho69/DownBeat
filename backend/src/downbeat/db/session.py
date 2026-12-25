"""Database connection."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from downbeat.core.settings import settings

# pool_pre_ping tests a connection before using it, because Supabase closes idle ones.
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(engine)


def get_db() -> Iterator[Session]:
    """One session per request, closed before the response is sent (see Db in api/deps.py)."""
    with SessionLocal() as db:
        yield db
