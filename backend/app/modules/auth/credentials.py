"""Select one explicit authentication channel without falling back to another cookie."""

import re
from dataclasses import dataclass, field
from typing import Literal

from ...errors import ApiError

PI_COOKIE_SECONDS = 365 * 24 * 60 * 60
PI_AUTH_PATHS = frozenset({"/api/v1/pi/me", "/api/v1/pi/auth/login", "/api/v1/pi/auth/logout"})
PI_MEDIA_PATH = re.compile(r"^/api/v1/media/[^/]+/content$")


@dataclass(frozen=True)
class SessionCredential:
    token: str | None = field(repr=False)
    channel: Literal["web", "pi"] = "web"


def token_value(credential):
    return credential.token if isinstance(credential, SessionCredential) else credential


def credential_channel(credential):
    return credential.channel if isinstance(credential, SessionCredential) else "web"


def session_matches(credential, session):
    if not session:
        return False
    channel = "pi" if session.get("policy", "web").startswith("pi_") else "web"
    return channel == credential_channel(credential)


def resolve_credential(request, settings):
    cached = getattr(request.state, "auth_credential", None)
    if cached is not None:
        return cached
    path = request.scope["path"]
    pi_auth = path in PI_AUTH_PATHS
    selectors = request.headers.getlist("x-qingjuan-client")
    # Set the error-cookie target before validation so errors never clear the other identity.
    pi = pi_auth or selectors == ["pi"]
    request.state.auth_cookie_name = settings.pi_cookie_name if pi else settings.cookie_name
    if len(selectors) > 1 or selectors and selectors != ["pi"]:
        raise ApiError(
            "VALIDATION_ERROR",
            fields=[
                {
                    "field": "X-Qingjuan-Client",
                    "code": "invalid_client",
                    "message": "客户端标识必须唯一且为 pi",
                }
            ],
        )
    shared = path.startswith("/api/v1/student/") or PI_MEDIA_PATH.fullmatch(path)
    if pi and not (pi_auth or shared):
        raise ApiError("FORBIDDEN")
    result = SessionCredential(
        request.cookies.get(request.state.auth_cookie_name), "pi" if pi else "web"
    )
    request.state.auth_credential = result
    return result
