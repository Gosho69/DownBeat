"""Checks that the Supabase database (with pgvector) and Redis are reachable."""

import pytest
from redis import Redis
from sqlalchemy import text

from downbeat.core.settings import settings
from downbeat.db.models import Base
from downbeat.db.session import engine

pytestmark = pytest.mark.integration


def test_postgres_has_pgvector():
    with engine.connect() as conn:
        version = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar()
    assert version is not None


def test_supabase_cannot_serve_our_tables():
    """Migration 0001 says why. A new table without row level security would be public."""
    with engine.connect() as conn:
        protected = conn.scalars(text("SELECT relname FROM pg_class WHERE relrowsecurity")).all()
    assert {*Base.metadata.tables, "alembic_version"} <= set(protected)


def test_redis_ping():
    assert Redis.from_url(settings.redis_url).ping()
