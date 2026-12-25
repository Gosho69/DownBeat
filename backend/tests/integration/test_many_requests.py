import asyncio

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from downbeat.api.deps import Db, current_user
from downbeat.api.main import app, lifespan
from downbeat.core.settings import settings
from downbeat.db.models import User
from downbeat.db.session import get_db

pytestmark = pytest.mark.integration


def test_many_requests_at_once_do_not_block_each_other(monkeypatch):
    """With too few threads they all wait for a connection, see THREADS in api/main.py."""
    # The last request waits for its turn about 10 s with Supabase, which takes 0.07 s per
    # question. The normal limit of 30 s is enough for that, so don't set a shorter one here.
    few_connections = create_engine(settings.database_url, pool_size=2, max_overflow=0)

    def db():
        with Session(few_connections) as session:
            yield session

    def user(db: Db):  # like current_user, but without an account in the database
        db.execute(text("SELECT 1"))
        return User(id=0)

    monkeypatch.setitem(app.dependency_overrides, get_db, db)
    monkeypatch.setitem(app.dependency_overrides, current_user, user)
    monkeypatch.setattr(settings, "jwt_secret", "a secret for the tests, long enough")

    async def ask():
        transport = httpx.ASGITransport(app, raise_app_exceptions=False)
        async with lifespan(app), httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await asyncio.gather(*(c.get("/tracks?limit=1") for _ in range(60)))

    try:
        assert {response.status_code for response in asyncio.run(ask())} == {200}
    finally:
        few_connections.dispose()
