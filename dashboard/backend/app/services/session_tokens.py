import json
import sqlite3
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import time

from app.config import get_settings

_TOKENS: dict[str, str] = {}
_TOKEN_USERS: dict[str, dict[str, str | None]] = {}
_OAUTH_STATES: dict[str, float] = {}
_LOGIN_TICKETS: dict[str, tuple[dict[str, str | None], str, float]] = {}
_STORE_LOCK = Lock()
OAUTH_STATE_TTL_SECONDS = 600
LOGIN_TICKET_TTL_SECONDS = 120


def _store_path() -> Path:
    configured_path = Path(get_settings().dashboard_session_store_path)
    if configured_path.is_absolute():
        return configured_path

    backend_root = Path(__file__).resolve().parents[2]
    return backend_root / configured_path


def _connect() -> sqlite3.Connection:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10.0)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS dashboard_sessions (
            token_key TEXT PRIMARY KEY,
            access_token TEXT NOT NULL,
            user_json TEXT,
            created_at REAL NOT NULL
        )
        """
    )
    return connection


def store_access_token(access_token: str, user: dict[str, str | None] | None = None) -> str:
    token_key = token_urlsafe(32)
    _TOKENS[token_key] = access_token
    if user:
        _TOKEN_USERS[token_key] = user
    with _STORE_LOCK, _connect() as connection:
        connection.execute(
            """
            INSERT OR REPLACE INTO dashboard_sessions (token_key, access_token, user_json, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (token_key, access_token, json.dumps(user) if user else None, time()),
        )
    return token_key


def get_access_token(token_key: str | None) -> str | None:
    if not token_key:
        return None

    if token := _TOKENS.get(token_key):
        return token

    with _STORE_LOCK, _connect() as connection:
        row = connection.execute(
            "SELECT access_token, user_json FROM dashboard_sessions WHERE token_key = ?",
            (token_key,),
        ).fetchone()

    if not row:
        return None

    access_token, user_json = row
    _TOKENS[token_key] = str(access_token)
    if user_json:
        _TOKEN_USERS[token_key] = json.loads(str(user_json))
    return str(access_token)


def get_token_user(token_key: str | None) -> dict[str, str | None] | None:
    if not token_key or not get_access_token(token_key):
        return None

    if user := _TOKEN_USERS.get(token_key):
        return user

    with _STORE_LOCK, _connect() as connection:
        row = connection.execute(
            "SELECT user_json FROM dashboard_sessions WHERE token_key = ?",
            (token_key,),
        ).fetchone()

    if not row or not row[0]:
        return None

    user = json.loads(str(row[0]))
    _TOKEN_USERS[token_key] = user
    return user


def delete_access_token(token_key: str | None) -> None:
    if token_key:
        _TOKENS.pop(token_key, None)
        _TOKEN_USERS.pop(token_key, None)
        with _STORE_LOCK, _connect() as connection:
            connection.execute(
                "DELETE FROM dashboard_sessions WHERE token_key = ?",
                (token_key,),
            )


def store_oauth_state(state: str) -> None:
    _OAUTH_STATES[state] = time() + OAUTH_STATE_TTL_SECONDS


def consume_oauth_state(state: str | None) -> bool:
    if not state:
        return False

    expires_at = _OAUTH_STATES.pop(state, None)
    if not expires_at:
        return False

    return expires_at >= time()


def store_login_ticket(user: dict[str, str | None], access_token: str) -> str:
    ticket = token_urlsafe(32)
    _LOGIN_TICKETS[ticket] = (user, access_token, time() + LOGIN_TICKET_TTL_SECONDS)
    return ticket


def get_login_ticket(ticket: str | None) -> tuple[dict[str, str | None], str] | None:
    if not ticket:
        return None

    payload = _LOGIN_TICKETS.get(ticket)
    if not payload:
        return None

    user, access_token, expires_at = payload
    if expires_at < time():
        _LOGIN_TICKETS.pop(ticket, None)
        return None

    return user, access_token
