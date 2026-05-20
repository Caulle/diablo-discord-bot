from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import secrets
import time
from typing import Any


class GameTokenError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class GameTokenPayload:
    guild_id: int
    user_id: int
    nonce: str
    expires_at: int


def create_game_token(
    *,
    secret: str,
    guild_id: int,
    user_id: int,
    ttl_seconds: int = 3600,
    now: int | None = None,
    nonce: str | None = None,
) -> str:
    issued_at = int(time.time()) if now is None else now
    payload = {
        "guild_id": guild_id,
        "user_id": user_id,
        "nonce": nonce or secrets.token_urlsafe(18),
        "exp": issued_at + ttl_seconds,
    }
    body = _encode_json(payload)
    signature = _sign(body, secret)
    return f"{body}.{signature}"


def verify_game_token(*, token: str, secret: str, now: int | None = None) -> GameTokenPayload:
    try:
        body, signature = token.split(".", 1)
    except ValueError as exc:
        raise GameTokenError("Invalid game token format.") from exc

    expected_signature = _sign(body, secret)
    if not hmac.compare_digest(signature, expected_signature):
        raise GameTokenError("Invalid game token signature.")

    payload = _decode_json(body)
    expires_at = _as_int(payload.get("exp"), field="exp")
    current_time = int(time.time()) if now is None else now
    if current_time > expires_at:
        raise GameTokenError("Game token expired.")

    return GameTokenPayload(
        guild_id=_as_int(payload.get("guild_id"), field="guild_id"),
        user_id=_as_int(payload.get("user_id"), field="user_id"),
        nonce=str(payload.get("nonce") or ""),
        expires_at=expires_at,
    )


def _sign(body: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).digest()
    return _b64encode(digest)


def _encode_json(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _b64encode(raw)


def _decode_json(value: str) -> dict[str, Any]:
    try:
        decoded = _b64decode(value)
        payload = json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GameTokenError("Invalid game token payload.") from exc

    if not isinstance(payload, dict):
        raise GameTokenError("Invalid game token payload.")
    return payload


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}")


def _as_int(value: Any, *, field: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise GameTokenError(f"Invalid game token field: {field}.") from exc
