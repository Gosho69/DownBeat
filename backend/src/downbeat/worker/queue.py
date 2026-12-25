"""The job queue in Redis. The API adds jobs and the worker runs them."""

from redis import Redis
from rq import Queue

from downbeat.core.settings import settings

redis = Redis.from_url(settings.redis_url)
queue = Queue("default", connection=redis)

ANALYSE_TIMEOUT = "15m"
MIX_TIMEOUT = "15m"
# At most 10 songs of 15 minutes, so 2.5 hours of music to decode, join and write as an MP3.
SET_TIMEOUT = "45m"


def enqueue_analysis(track_id: int) -> None:
    # The job is given by name, so the API doesn't have to load the analysis code.
    queue.enqueue("downbeat.worker.jobs.analyse_track", track_id, job_timeout=ANALYSE_TIMEOUT)


def enqueue_mix(mix_id: int) -> None:
    queue.enqueue("downbeat.worker.jobs.mix_tracks", mix_id, job_timeout=MIX_TIMEOUT)


def enqueue_set(set_id: int) -> None:
    queue.enqueue("downbeat.worker.jobs.render_set", set_id, job_timeout=SET_TIMEOUT)


def clear_queue() -> None:
    queue.empty()
