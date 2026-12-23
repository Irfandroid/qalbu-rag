"""Google OAuth sign-in: authorization code flow, session cookie, and profile."""

import hmac
import logging
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.core.auth import (
    SESSION_COOKIE,
    STATE_COOKIE,
    STATE_TTL_SECONDS,
    AuthUser,
    issue_session,
    issue_state,
    new_oauth_state,
    read_session,
    read_state,
    safe_next_path,
)
from app.core.config import Settings, get_settings

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_SCOPE = "openid email profile"


class GoogleAuthError(Exception):
    """Google rejected the code exchange or returned an unusable profile."""


@router.get("/google/start", name="google_start")
async def google_start(
    request: Request,
    next: str | None = Query(default=None),
) -> RedirectResponse:
    settings = get_settings()
    if not settings.google_auth_enabled:
        raise HTTPException(
            status_code=404,
            detail={"code": "AUTH_DISABLED", "message": "Login Google belum dikonfigurasi."},
        )
    state = new_oauth_state()
    query = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": _redirect_uri(request, settings),
            "response_type": "code",
            "scope": GOOGLE_SCOPE,
            "state": state,
            "prompt": "select_account",
        }
    )
    response = RedirectResponse(f"{GOOGLE_AUTH_URL}?{query}", status_code=302)
    _set_state_cookie(
        response,
        settings,
        issue_state(settings, state, safe_next_path(next)),
        _secure_cookies(request, settings),
    )
    return response


@router.get("/google/callback", name="google_callback")
async def google_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    settings = get_settings()
    if not settings.google_auth_enabled:
        raise HTTPException(
            status_code=404,
            detail={"code": "AUTH_DISABLED", "message": "Login Google belum dikonfigurasi."},
        )

    stored = read_state(settings, request.cookies.get(STATE_COOKIE, ""))
    if stored is None or not state or not hmac.compare_digest(stored[0], state):
        return _error_redirect("state")
    next_path = stored[1]
    if error or not code:
        return _error_redirect("denied" if error == "access_denied" else "exchange")

    try:
        profile = await _fetch_profile(settings, code, _redirect_uri(request, settings))
    except (GoogleAuthError, httpx.HTTPError, ValueError):
        logger.warning("google_oauth_exchange_failed")
        return _error_redirect("exchange")

    email = profile.get("email")
    subject = profile.get("sub")
    if not isinstance(email, str) or not isinstance(subject, str):
        return _error_redirect("exchange")
    if not _email_verified(profile.get("email_verified")):
        return _error_redirect("email")

    name = profile.get("name")
    picture = profile.get("picture")
    user = AuthUser(
        sub=subject,
        email=email,
        name=name if isinstance(name, str) else None,
        picture=picture if isinstance(picture, str) else None,
    )

    response = RedirectResponse(next_path, status_code=302)
    response.delete_cookie(STATE_COOKIE, path="/")
    response.set_cookie(
        SESSION_COOKIE,
        issue_session(settings, user),
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=_secure_cookies(request, settings),
        path="/",
    )
    return response


@router.get("/me")
async def me(request: Request) -> dict[str, Any]:
    settings = get_settings()
    if not settings.google_auth_enabled:
        return {"enabled": False, "user": None}
    user = read_session(settings, request.cookies.get(SESSION_COOKIE))
    return {"enabled": True, "user": user.to_public() if user else None}


@router.post("/logout")
async def logout() -> JSONResponse:
    response = JSONResponse({"ok": True})
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


def _redirect_uri(request: Request, settings: Settings) -> str:
    if settings.google_redirect_uri:
        return settings.google_redirect_uri
    return f"{str(request.base_url).rstrip('/')}/api/v1/auth/google/callback"


def _secure_cookies(request: Request, settings: Settings) -> bool:
    """Only mark cookies Secure when the browser actually uses HTTPS."""
    if settings.google_redirect_uri:
        return settings.google_redirect_uri.startswith("https://")
    return request.url.scheme == "https"


def _set_state_cookie(
    response: RedirectResponse, settings: Settings, token: str, secure: bool
) -> None:
    response.set_cookie(
        STATE_COOKIE,
        token,
        max_age=STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


def _error_redirect(code: str) -> RedirectResponse:
    response = RedirectResponse(f"/?auth_error={code}", status_code=302)
    response.delete_cookie(STATE_COOKIE, path="/")
    return response


def _email_verified(value: object) -> bool:
    return value is True or value == "true"


async def _fetch_profile(
    settings: Settings, code: str, redirect_uri: str
) -> dict[str, Any]:
    """Exchange the code and read the profile from Google's userinfo endpoint."""
    async with httpx.AsyncClient(timeout=10) as client:
        token_response = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_response.status_code != 200:
            raise GoogleAuthError("token exchange rejected")
        access_token = token_response.json().get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise GoogleAuthError("token response has no access token")

        profile_response = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if profile_response.status_code != 200:
            raise GoogleAuthError("userinfo rejected")
        profile = profile_response.json()

    if not isinstance(profile, dict):
        raise GoogleAuthError("userinfo is not an object")
    return profile
