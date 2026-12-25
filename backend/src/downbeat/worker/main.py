"""RQ worker. Run with `make dev-worker`.

SimpleWorker runs jobs in the same process (no fork). This avoids a known
macOS fork crash and keeps ML models loaded in memory between jobs.
"""

from rq import SimpleWorker

from downbeat.scorer.pick import warm_up
from downbeat.worker.jobs import fail_interrupted, queue_waiting
from downbeat.worker.queue import queue


def main() -> None:
    fail_interrupted()
    queue_waiting()
    warm_up()
    SimpleWorker([queue], connection=queue.connection).work()


if __name__ == "__main__":
    main()
