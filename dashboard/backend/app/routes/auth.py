from typing import Any
from urllib.parse import urlencode, urlsplit
import logging
import secrets

import httpx
from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel
from starlette.responses import RedirectResponse

from app.config import get_settings
from app.services.session_tokens import (
    consume_oauth_state,
    delete_access_token,
    get_access_token,
    get_login_ticket,
    get_token_user,
    store_access_token,
    store_login_ticket,
    store_oauth_state,
)

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("dashboard.auth")


class DiscordUser(BaseModel):
    id: str
    username: str
    discriminator: str | None = None
    global_name: str | None = None
    avatar: str | None = None


class AuthMeResponse(BaseModel):
    authenticated: bool
    user: DiscordUser | None = None
    dashboard_session_key: str | None = None


class AuthConfigResponse(BaseModel):
    discord_login_available: bool
    discord_client_id_configured: bool
    discord_client_secret_configured: bool
    discord_redirect_uri_configured: bool
    discord_bot_token_configured: bool
    discord_bot_invite_url: str | None = None


class CompleteLoginRequest(BaseModel):
    ticket: str


def _discord_is_configured() -> bool:
    settings = get_settings()
    return bool(
        settings.discord_client_id
        and settings.discord_client_secret
        and settings.discord_redirect_uri
    )


def _build_bot_invite_url() -> str | None:
    settings = get_settings()
    if not settings.discord_client_id:
        return None

    query = urlencode(
        {
            "client_id": settings.discord_client_id,
            "permissions": "8",
            "scope": "bot applications.commands",
        }
    )
    return f"https://discord.com/oauth2/authorize?{query}"


def _require_discord_configured() -> None:
    if not _discord_is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Discord OAuth is not configured.",
        )


def _safe_return_to(value: str | None) -> str | None:
    if not value:
        return None

    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc:
        return None
    if not value.startswith("/") or value.startswith("//"):
        return None
    return value


def _frontend_redirect(
    params: dict[str, str] | None = None,
    request: Request | None = None,
) -> RedirectResponse:
    settings = get_settings()
    redirect_url = settings.frontend_auth_success_url
    if request is not None:
        redirect_url = _safe_return_to(request.session.pop("auth_return_to", None)) or redirect_url

    if not params:
        return RedirectResponse(redirect_url)

    separator = "&" if "?" in redirect_url else "?"
    return RedirectResponse(f"{redirect_url}{separator}{urlencode(params)}")


def _serialize_discord_user(payload: dict[str, Any]) -> dict[str, str | None]:
    return {
        "id": str(payload["id"]),
        "username": str(payload["username"]),
        "discriminator": payload.get("discriminator"),
        "global_name": payload.get("global_name"),
        "avatar": payload.get("avatar"),
    }


@router.get("/config", response_model=AuthConfigResponse)
def auth_config() -> AuthConfigResponse:
    settings = get_settings()
    response = AuthConfigResponse(
        discord_login_available=_discord_is_configured(),
        discord_client_id_configured=bool(settings.discord_client_id),
        discord_client_secret_configured=bool(settings.discord_client_secret),
        discord_redirect_uri_configured=bool(settings.discord_redirect_uri),
        discord_bot_token_configured=bool(settings.discord_bot_token.get_secret_value()),
        discord_bot_invite_url=_build_bot_invite_url(),
    )
    logger.info(
        "OAuth config checked: login_available=%s client_id=%s client_secret=%s redirect_uri=%s bot_token=%s",
        response.discord_login_available,
        response.discord_client_id_configured,
        response.discord_client_secret_configured,
        response.discord_redirect_uri_configured,
        response.discord_bot_token_configured,
    )
    return response


@router.get("/discord/login")
def discord_login(request: Request, return_to: str | None = None) -> RedirectResponse:
    if not _discord_is_configured():
        logger.warning("OAuth login blocked: missing config")
        return _frontend_redirect({"auth_error": "missing_oauth_config"}, request)

    settings = get_settings()
    state = secrets.token_urlsafe(32)
    request.session["discord_oauth_state"] = state
    if safe_return_to := _safe_return_to(return_to):
        request.session["auth_return_to"] = safe_return_to
    store_oauth_state(state)
    logger.info(
        "OAuth login started: state_saved_in_session=%s state_saved_server_side=%s",
        bool(request.session.get("discord_oauth_state")),
        True,
    )

    query = urlencode(
        {
            "client_id": settings.discord_client_id,
            "redirect_uri": settings.discord_redirect_uri,
            "response_type": "code",
            "scope": settings.discord_oauth_scope,
            "state": state,
        }
    )

    return RedirectResponse(f"{settings.discord_api_base_url}/oauth2/authorize?{query}")


@router.get("/discord/callback")
async def discord_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
) -> RedirectResponse:
    if error:
        logger.warning("OAuth callback returned Discord error: error=%s", error)
        return _frontend_redirect(
            {
                "auth_error": error,
                "auth_error_description": error_description or "Discord authorization failed.",
            },
            request,
        )

    if not code or not state:
        logger.warning(
            "OAuth callback rejected: missing fields code_present=%s state_present=%s",
            bool(code),
            bool(state),
        )
        return _frontend_redirect({"auth_error": "missing_oauth_callback"}, request)

    if not _discord_is_configured():
        logger.warning("OAuth callback rejected: missing config")
        return _frontend_redirect({"auth_error": "missing_oauth_config"}, request)

    settings = get_settings()
    expected_state = request.session.pop("discord_oauth_state", None)

    session_state_valid = bool(expected_state and secrets.compare_digest(expected_state, state))
    stored_state_valid = consume_oauth_state(state)
    logger.info(
        "OAuth callback state check: code_present=%s session_state_present=%s session_state_valid=%s stored_state_valid=%s",
        bool(code),
        bool(expected_state),
        session_state_valid,
        stored_state_valid,
    )

    if not session_state_valid and not stored_state_valid:
        logger.warning("OAuth callback rejected: invalid state")
        return _frontend_redirect({"auth_error": "invalid_oauth_state"}, request)

    async with httpx.AsyncClient(base_url=settings.discord_api_base_url, timeout=10.0) as client:
        logger.info("OAuth token exchange started")
        token_response = await client.post(
            "/oauth2/token",
            data={
                "client_id": settings.discord_client_id,
                "client_secret": settings.discord_client_secret,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.discord_redirect_uri,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        if token_response.status_code >= 400:
            logger.warning(
                "OAuth token exchange failed: discord_status=%s",
                token_response.status_code,
            )
            return _frontend_redirect({"auth_error": "discord_rejected_code"}, request)

        token_payload = token_response.json()
        access_token = token_payload.get("access_token")
        logger.info(
            "OAuth token exchange completed: status=%s access_token_present=%s",
            token_response.status_code,
            bool(access_token),
        )
        if not access_token:
            logger.warning("OAuth token exchange failed: missing access token")
            return _frontend_redirect({"auth_error": "missing_access_token"}, request)

        logger.info("OAuth user fetch started")
        user_response = await client.get(
            "/users/@me",
            headers={"Authorization": f"Bearer {access_token}"},
        )

        if user_response.status_code >= 400:
            logger.warning("OAuth user fetch failed: discord_status=%s", user_response.status_code)
            return _frontend_redirect({"auth_error": "discord_user_fetch_failed"}, request)

    user = _serialize_discord_user(user_response.json())
    request.session["user"] = user
    token_key = store_access_token(access_token, user)
    request.session["discord_access_token_key"] = token_key
    login_ticket = store_login_ticket(user, access_token)
    logger.info(
        "OAuth login completed: user_session_stored=%s token_key_stored=%s login_ticket_created=%s",
        bool(request.session.get("user")),
        bool(request.session.get("discord_access_token_key")),
        bool(login_ticket),
    )
    return _frontend_redirect({"auth_ticket": login_ticket}, request)


@router.post("/complete", response_model=AuthMeResponse)
def complete_login(payload: CompleteLoginRequest, request: Request) -> AuthMeResponse:
    ticket_payload = get_login_ticket(payload.ticket)
    if not ticket_payload:
        existing_user = request.session.get("user")
        if existing_user:
            token_key = request.session.get("discord_access_token_key")
            logger.info("OAuth login completion skipped: existing session already authenticated")
            return AuthMeResponse(
                authenticated=True,
                user=DiscordUser.model_validate(existing_user),
                dashboard_session_key=token_key,
            )

        logger.warning("OAuth login completion failed: invalid ticket")
        return AuthMeResponse(authenticated=False)

    user, access_token = ticket_payload
    token_key = store_access_token(access_token, user)
    request.session["user"] = user
    request.session["discord_access_token_key"] = token_key
    logger.info(
        "OAuth login completion stored session: user_session_stored=%s token_key_stored=%s header_session_ready=%s",
        bool(request.session.get("user")),
        bool(request.session.get("discord_access_token_key")),
        bool(token_key),
    )
    return AuthMeResponse(
        authenticated=True,
        user=DiscordUser.model_validate(user),
        dashboard_session_key=token_key,
    )


@router.get("/me", response_model=AuthMeResponse)
def me(request: Request) -> AuthMeResponse:
    user = request.session.get("user")
    token_key = request.session.get("discord_access_token_key")
    if not user:
        header_token_key = request.headers.get("x-dashboard-session")
        header_user = get_token_user(header_token_key)
        if header_user:
            request.session["user"] = header_user
            request.session["discord_access_token_key"] = header_token_key
            logger.info("Auth session checked: authenticated=True source=header")
            return AuthMeResponse(
                authenticated=True,
                user=DiscordUser.model_validate(header_user),
                dashboard_session_key=header_token_key,
            )

        logger.info("Auth session checked: authenticated=False")
        return AuthMeResponse(authenticated=False)

    if not get_access_token(token_key):
        header_token_key = request.headers.get("x-dashboard-session")
        header_user = get_token_user(header_token_key)
        if header_user:
            request.session["user"] = header_user
            request.session["discord_access_token_key"] = header_token_key
            logger.info("Auth session checked: authenticated=True source=header_after_stale_cookie")
            return AuthMeResponse(
                authenticated=True,
                user=DiscordUser.model_validate(header_user),
                dashboard_session_key=header_token_key,
            )

        request.session.clear()
        logger.info("Auth session checked: authenticated=False reason=missing_access_token")
        return AuthMeResponse(authenticated=False)

    logger.info("Auth session checked: authenticated=True")
    return AuthMeResponse(
        authenticated=True,
        user=DiscordUser.model_validate(user),
        dashboard_session_key=token_key,
    )


@router.post("/logout", response_model=AuthMeResponse)
def logout(request: Request) -> AuthMeResponse:
    logger.info("Logout requested: authenticated_before=%s", bool(request.session.get("user")))
    delete_access_token(request.session.get("discord_access_token_key"))
    delete_access_token(request.headers.get("x-dashboard-session"))
    request.session.clear()
    return AuthMeResponse(authenticated=False)
