"""Database connection."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from downbeat.core.settings import settings

# pool_pre_ping tests a connection before using it, because Supabase closes idle ones.
# hide_parameters keeps emails and password hashes out of the log when a query fails.
# At most 10 connections, 5 of them kept open: Supabase allows 15, and the worker needs some too.
engine = create_engine(
    settings.database_url, pool_pre_ping=True, hide_parameters=True, pool_size=5, max_overflow=5
)
SessionLocal = sessionmaker(engine)


def get_db() -> Iterator[Session]:
    """One session per request, closed before the response is sent (see Db in api/deps.py)."""
    with SessionLocal() as db:
        yield db
