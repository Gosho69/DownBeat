"""FastAPI application. Run with `make dev-api`."""

from fastapi import FastAPI

from downbeat import __version__

app = FastAPI(title="DownBeat API", version=__version__)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by the web and mobile apps and by CI."""
    return {"status": "ok", "version": __version__}
