"""RQ worker. Run with `make dev-worker`.

SimpleWorker runs jobs in the same process (no fork). This avoids a known
macOS fork crash and keeps ML models loaded in memory between jobs.
"""

import logging
import time

from redis.exceptions import RedisError
from rq import SimpleWorker
from sqlalchemy.exc import OperationalError

from downbeat.scorer.pick import warm_up
from downbeat.worker.jobs import fail_interrupted, queue_waiting
from downbeat.worker.queue import queue

log = logging.getLogger(__name__)

RETRY_WAIT_S = 5


class Worker(SimpleWorker):
    """RQ's worker ends when Redis is away at the end of a job. This one waits for it."""

    # When Redis is away between two jobs, RQ waits longer after every try, up to a minute.
    max_connection_wait_time = RETRY_WAIT_S

    def subscribe(self) -> None:
        """Skip RQ's remote commands. We send none, and the thread that waits for them sometimes
        delays the end of the worker by a minute."""

    def perform_job(self, *args) -> bool:
        done = jobs_left = False
        try:
            done = super().perform_job(*args)
            jobs_left = not queue.is_empty()
        except RedisError as e:
            log.warning("Lost Redis during a job: %s", e)
        # Redis or the database may have been away. An empty queue is normal at the end, but it
        # can also mean that Redis came back without its jobs, so look in the database.
        if not (done and jobs_left):
            self.start_clean()
        return done

    def start_clean(self) -> None:
        """Fail what is half done and queue what is waiting, as soon as both can be reached."""
        while not self._stop_requested:  # RQ sets this on Ctrl+C
            try:
                fail_interrupted()
                queue_waiting()
                return
            except (RedisError, OperationalError) as e:
                log.warning("No connection, trying again in %d seconds: %s", RETRY_WAIT_S, e)
                time.sleep(RETRY_WAIT_S)


def main() -> None:
    # The worker comes first: it raises the time limit of new Redis connections from 5 seconds to
    # 7 minutes, which is longer than it waits for a job. Older connections keep the 5 seconds.
    worker = Worker([queue], connection=queue.connection)
    worker.start_clean()
    warm_up()
    worker.work()


if __name__ == "__main__":
    main()
