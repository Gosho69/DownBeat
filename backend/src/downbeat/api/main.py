"""FastAPI application. Run with `make dev-api`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from anyio.to_thread import current_default_thread_limiter
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from downbeat import __version__
from downbeat.api import admin, auth, connections, crates, discover, mixes, sets, tracks
from downbeat.core.security import check_secret
from downbeat.streaming.http import ServiceError

# A request keeps its database connection between its steps, and every step needs a thread. If all
# threads wait for a connection, the requests that have one can't go on and nothing moves. The
# default is 40 threads. Waiting threads cost little, so there are more than we get requests.
THREADS = 1000


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Runs once when the server starts."""
    check_secret()
    current_default_thread_limiter().total_tokens = THREADS
    yield


MAX_BODY = 100_000  # bytes, only uploads may be larger. A whole request is read into memory.

app = FastAPI(title="DownBeat API", version=__version__, lifespan=lifespan, max_body_size=MAX_BODY)
app.include_router(auth.router)
app.include_router(tracks.router)
app.include_router(mixes.router)
app.include_router(sets.router)
app.include_router(discover.router)
app.include_router(crates.router)
app.include_router(connections.router)
app.include_router(admin.router)


@app.exception_handler(RedisError)
def redis_down(request: Request, error: RedisError) -> JSONResponse:
    return JSONResponse({"detail": "The server is not ready, try again later"}, status_code=503)


@app.exception_handler(ServiceError)
def service_problem(request: Request, error: ServiceError) -> JSONResponse:
    """Spotify or TIDAL didn't give us what we asked for."""
    return JSONResponse({"detail": error.message}, status_code=error.status)


@app.exception_handler(RequestValidationError)
def wrong_input(request: Request, error: RequestValidationError) -> JSONResponse:
    """What is wrong, without the input itself: it can be a password, or text that can't be sent."""
    errors = [{key: e[key] for key in ("type", "loc", "msg")} for e in error.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/health")
def health() -> dict[str, str]:
    """Says that the server is running. It does not check the database or Redis."""
    return {"status": "ok", "version": __version__}
