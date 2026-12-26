"""Login at Spotify or TIDAL: OAuth 2 with an authorization code and PKCE.

The user logs in on the page of the service, so we never see the password. The service sends the
browser back with a code, and we swap the code for two tokens. The access token goes with every
request and is valid for about an hour, the refresh token gets us the next one.

Anyone who sees the code on its way through the browser could try to swap it too. That is what
PKCE is for: at the start we send only the hash of a random text, the verifier, and with the code
we send the text itself. Only we know it, so nobody else can use the code.
"""

import base64
import hashlib
import json
import time
from types import ModuleType
from urllib.parse import urlencode

import httpx

from downbeat.core.settings import settings
from downbeat.streaming.http import TIMEOUT_S, LoginExpired, ServiceError, not_answering

# Get a new access token this long before the old one ends, so it lasts for a whole playlist.
MARGIN_S = 5 * 60


def client_id(service: ModuleType) -> str:
    """Our public name at the service, empty if it is not in .env."""
    return getattr(settings, service.CLIENT_ID_SETTING)


def login_address(service: ModuleType, state: str, verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    params = {
        "response_type": "code",
        "client_id": client_id(service),
        "redirect_uri": settings.oauth_redirect_url,
        "scope": service.SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{service.LOGIN_URL}?{urlencode(params)}"


def first_tokens(service: ModuleType, code: str, verifier: str) -> str:
    try:
        return ask_for_tokens(
            service,
            grant_type="authorization_code",
            code=code,
            redirect_uri=settings.oauth_redirect_url,
            code_verifier=verifier,
        )
    except LoginExpired:  # the code is wrong, too old or was used before
        raise ServiceError(400, f"The login at {service.NAME} didn't work, try again") from None


def needs_refresh(tokens: str) -> bool:
    return json.loads(tokens)["expires_at"] < time.time() + MARGIN_S


def refresh(service: ModuleType, tokens: str) -> str:
    """New tokens. The old refresh token stays if the service doesn't send another one."""
    old = json.loads(tokens)["refresh"]
    if not old:
        raise LoginExpired(service.NAME)
    return ask_for_tokens(service, old, grant_type="refresh_token", refresh_token=old)


def ask_for_tokens(service: ModuleType, old_refresh: str | None = None, **form: str) -> str:
    """The tokens as JSON text, ready to be encrypted."""
    form["client_id"] = client_id(service)
    try:
        response = httpx.post(service.TOKEN_URL, data=form, timeout=TIMEOUT_S)
        answer = response.json()
        if response.status_code == 200:
            return json.dumps(
                {
                    "access": answer["access_token"],
                    "refresh": answer.get("refresh_token") or old_refresh,
                    "expires_at": time.time() + answer.get("expires_in", 3600),
                }
            )
        error = answer.get("error")
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise not_answering(service.NAME) from None  # no answer, or not in the form we know
    if response.status_code < 500 and error == "invalid_grant":
        raise LoginExpired(service.NAME)
    # For example "invalid_client". The user's tokens can still be fine, so they are kept.
    if response.status_code in (400, 401, 403):
        setting = service.CLIENT_ID_SETTING.upper()
        raise ServiceError(503, f"{service.NAME} refused DownBeat, check {setting} in .env")
    raise not_answering(service.NAME)


def access_token(tokens: str) -> str:
    return json.loads(tokens)["access"]
