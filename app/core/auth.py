"""Stateless Google sign-in: signed cookie sessions and OAuth state tokens."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings

SESSION_COOKIE = "qalbu_session"
STATE_COOKIE = "qalbu_oauth_state"
STATE_TTL_SECONDS = 600


@dataclass(frozen=True)
class AuthUser:
    sub: str
    email: str
    name: str | None = None
    picture: str | None = None

    def to_public(self) -> dict[str, str | None]:
        return {
            "email": self.email,
            "name": self.name,
            "picture": self.picture,
        }


def safe_next_path(value: str | None) -> str:
    """Allow only same-site absolute paths so login cannot become an open redirect."""
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    if "\\" in value or any(ord(char) < 0x20 for char in value):
        return "/"
    return value


def new_oauth_state() -> str:
    return secrets.token_urlsafe(32)


def issue_state(settings: Settings, state: str, next_path: str) -> str:
    return _sign(
        {
            "state": state,
            "next": safe_next_path(next_path),
            "exp": int(time.time()) + STATE_TTL_SECONDS,
        },
        settings.session_secret or "",
    )


def read_state(settings: Settings, token: str) -> tuple[str, str] | None:
    payload = _verify(token, settings.session_secret or "")
    if payload is None:
        return None
    state = payload.get("state")
    next_path = payload.get("next")
    if not isinstance(state, str) or not isinstance(next_path, str):
        return None
    return state, safe_next_path(next_path)


def issue_session(settings: Settings, user: AuthUser) -> str:
    return _sign(
        {
            "sub": user.sub,
            "email": user.email,
            "name": user.name,
            "picture": user.picture,
            "exp": int(time.time()) + settings.session_ttl_seconds,
        },
        settings.session_secret or "",
    )


def read_session(settings: Settings, token: str | None) -> AuthUser | None:
    if not token:
        return None
    payload = _verify(token, settings.session_secret or "")
    if payload is None:
        return None
    sub = payload.get("sub")
    email = payload.get("email")
    if not isinstance(sub, str) or not isinstance(email, str):
        return None
    name = payload.get("name")
    picture = payload.get("picture")
    return AuthUser(
        sub=sub,
        email=email,
        name=name if isinstance(name, str) else None,
        picture=picture if isinstance(picture, str) else None,
    )


def _sign(payload: dict[str, Any], secret: str) -> str:
    body = _b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{body}.{_b64encode(signature)}"


def _verify(token: str, secret: str) -> dict[str, Any] | None:
    if not token or not secret:
        return None
    body, separator, signature = token.partition(".")
    if not separator or not body or not signature:
        return None
    expected = hmac.new(
        secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        provided = _b64decode(signature)
    except (binascii.Error, ValueError):
        return None
    if not hmac.compare_digest(expected, provided):
        return None
    try:
        payload = json.loads(_b64decode(body))
    except (binascii.Error, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    try:
        expires_at = int(payload["exp"])
    except (KeyError, TypeError, ValueError):
        return None
    if expires_at < int(time.time()):
        return None
    return payload


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
