"""One request to Spotify or TIDAL, and what can go wrong with it."""

import logging
import time

import httpx

TIMEOUT_S = 10
MAX_WAIT_S = 5  # the browser is waiting too

# httpx logs every address, and those hold the ids of the user's playlists and songs.
logging.getLogger("httpx").setLevel(logging.WARNING)


class ServiceError(Exception):
    """api/main.py turns it into an answer with this status and message."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class LoginExpired(ServiceError):
    """The service doesn't accept our tokens any more, for example because the user removed us."""

    def __init__(self, name: str):
        super().__init__(409, f"Connect {name} again")


def not_answering(name: str) -> ServiceError:
    return ServiceError(503, f"{name} is not answering right now, try again later")


def open_client(api_url: str, access_token: str) -> httpx.Client:
    """A new client for each of our requests, so no cookie of one user is sent for another.

    It keeps its connection open, which makes 20 pages in a row much faster.
    """
    headers = {"Authorization": f"Bearer {access_token}"}
    return httpx.Client(base_url=api_url, headers=headers, timeout=TIMEOUT_S)


def get(
    client: httpx.Client,
    name: str,
    path: str,
    params: dict | None = None,
    messages: dict[int, str] | None = None,
) -> dict:
    """The JSON answer. `messages` says what some error codes mean for this request."""
    try:
        response = client.get(path, params=params)
        wait = response.headers.get("retry-after", "")
        if response.status_code == 429 and wait.isdecimal() and int(wait) <= MAX_WAIT_S:
            time.sleep(int(wait))
            response = client.get(path, params=params)
        if response.status_code == 200:
            return response.json()
    except (httpx.HTTPError, ValueError):  # no connection, too slow, or not JSON
        raise not_answering(name) from None
    if response.status_code == 401:
        raise LoginExpired(name)
    if response.status_code == 429:
        raise ServiceError(503, f"{name} asks us to slow down, try again in a few minutes")
    if messages and response.status_code in messages:
        raise ServiceError(response.status_code, messages[response.status_code])
    raise not_answering(name)
