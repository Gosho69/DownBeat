"""RQ worker. Run with `make dev-worker`.

SimpleWorker runs jobs in the same process (no fork). This avoids a known
macOS fork crash and keeps ML models loaded in memory between jobs.
"""

from redis import Redis
from rq import Queue, SimpleWorker

from downbeat.core.settings import settings


def main() -> None:
    redis = Redis.from_url(settings.redis_url)
    worker = SimpleWorker([Queue("default", connection=redis)], connection=redis)
    worker.work()


if __name__ == "__main__":
    main()
