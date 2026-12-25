"""FastAPI application. Run with `make dev-api`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from downbeat import __version__
from downbeat.api import admin, auth, mixes, tracks
from downbeat.core.security import check_secret


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Runs once when the server starts."""
    check_secret()
    yield


app = FastAPI(title="DownBeat API", version=__version__, lifespan=lifespan)
app.include_router(auth.router)
app.include_router(tracks.router)
app.include_router(mixes.router)
app.include_router(admin.router)


@app.exception_handler(RedisError)
def redis_down(request: Request, error: RedisError) -> JSONResponse:
    return JSONResponse({"detail": "The server is not ready, try again later"}, status_code=503)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by the web and mobile apps and by CI."""
    return {"status": "ok", "version": __version__}
