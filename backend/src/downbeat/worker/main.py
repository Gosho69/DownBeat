"""RQ worker. Run with `make dev-worker`.

SimpleWorker runs jobs in the same process (no fork). This avoids a known
macOS fork crash and keeps ML models loaded in memory between jobs.
"""

from rq import SimpleWorker

from downbeat.worker.jobs import fail_interrupted
from downbeat.worker.queue import queue


def main() -> None:
    fail_interrupted()
    SimpleWorker([queue], connection=queue.connection).work()


if __name__ == "__main__":
    main()
