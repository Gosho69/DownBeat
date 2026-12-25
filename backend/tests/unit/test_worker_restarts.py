from types import SimpleNamespace

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError, ProgrammingError

from downbeat.worker import main


@pytest.fixture
def waits(monkeypatch):
    """No real waiting. Returns the waits that were asked for."""
    seconds = []
    monkeypatch.setattr("time.sleep", seconds.append)
    return seconds


def start_clean(monkeypatch, *errors):
    left = list(errors)

    def queue_waiting():
        if left:
            raise left.pop(0)

    monkeypatch.setattr(main, "fail_interrupted", lambda: None)
    monkeypatch.setattr(main, "queue_waiting", queue_waiting)
    main.Worker.start_clean(SimpleNamespace(_stop_requested=False))
    assert not left


def test_the_worker_waits_until_redis_and_the_database_are_back(monkeypatch, waits):
    database_down = OperationalError("SELECT", {}, Exception("connection refused"))
    start_clean(monkeypatch, RedisConnectionError("down"), database_down)
    assert waits == [main.RETRY_WAIT_S] * 2


def test_a_mistake_in_our_code_is_not_tried_again(monkeypatch, waits):
    with pytest.raises(ProgrammingError):
        start_clean(monkeypatch, ProgrammingError("SELECT", {}, Exception("no such column")))
    assert waits == []
