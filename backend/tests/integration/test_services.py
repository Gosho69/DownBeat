"""Checks that the Supabase database (with pgvector) and Redis are reachable."""

import pytest
from redis import Redis
from sqlalchemy import create_engine, text

from downbeat.core.settings import settings

pytestmark = pytest.mark.integration


def test_postgres_has_pgvector():
    engine = create_engine(settings.database_url)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        version = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar()
    assert version is not None


def test_redis_ping():
    assert Redis.from_url(settings.redis_url).ping()
