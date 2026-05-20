from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import os

from dotenv import load_dotenv

from bot.app_paths import DATA_DIR

load_dotenv()


@dataclass(frozen=True, slots=True)
class Settings:
    discord_token: str
    command_prefix: str
    log_level: str
    database_url: str
    enable_members_intent: bool
    enable_message_content_intent: bool
    enable_presence_intent: bool
    sync_app_commands: bool
    enable_pokemon_spawns: bool
    ffmpeg_path: str
    ytdlp_cookies_path: str | None
    audius_api_key: str | None
    jamendo_client_id: str | None
    lavalink_uri: str | None
    lavalink_password: str | None
    lavalink_identifier: str
    lavalink_search_prefix: str
    lavalink_default_volume: int
    lavalink_inactive_timeout: int
    music_backend_mode: str
    music_backend_start_timeout: int
    music_backend_idle_shutdown_seconds: int
    music_backend_helper: str
    dashboard_public_url: str


def _get_bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default

    try:
        return int(value.strip())
    except ValueError:
        return default


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Environment variable DISCORD_TOKEN is required.")

    database_url = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(DATA_DIR / 'bot.sqlite3').as_posix()}",
    ).strip()

    music_backend_mode = os.getenv("MUSIC_BACKEND_MODE", "always_on").strip().lower() or "always_on"
    if music_backend_mode not in {"always_on", "on_demand"}:
        music_backend_mode = "always_on"

    return Settings(
        discord_token=token,
        command_prefix=os.getenv("COMMAND_PREFIX", "d_").strip() or "d_",
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        database_url=database_url,
        enable_members_intent=_get_bool_env("ENABLE_MEMBERS_INTENT", False),
        enable_message_content_intent=_get_bool_env("ENABLE_MESSAGE_CONTENT_INTENT", False),
        enable_presence_intent=_get_bool_env("ENABLE_PRESENCE_INTENT", False),
        sync_app_commands=_get_bool_env("SYNC_APP_COMMANDS", True),
        enable_pokemon_spawns=_get_bool_env("ENABLE_POKEMON_SPAWNS", True),
        ffmpeg_path=os.getenv("FFMPEG_PATH", "ffmpeg").strip() or "ffmpeg",
        ytdlp_cookies_path=os.getenv("YTDLP_COOKIES_PATH", "").strip() or None,
        audius_api_key=os.getenv("AUDIUS_API_KEY", "").strip() or None,
        jamendo_client_id=os.getenv("JAMENDO_CLIENT_ID", "").strip() or None,
        lavalink_uri=os.getenv("LAVALINK_URI", "").strip() or None,
        lavalink_password=os.getenv("LAVALINK_PASSWORD", "").strip() or None,
        lavalink_identifier=os.getenv("LAVALINK_IDENTIFIER", "main").strip() or "main",
        lavalink_search_prefix=os.getenv("LAVALINK_SEARCH_PREFIX", "ytsearch").strip() or "ytsearch",
        lavalink_default_volume=_get_int_env("LAVALINK_DEFAULT_VOLUME", 100),
        lavalink_inactive_timeout=_get_int_env("LAVALINK_INACTIVE_TIMEOUT", 300),
        music_backend_mode=music_backend_mode,
        music_backend_start_timeout=_get_int_env("MUSIC_BACKEND_START_TIMEOUT", 90),
        music_backend_idle_shutdown_seconds=_get_int_env("MUSIC_BACKEND_IDLE_SHUTDOWN_SECONDS", 600),
        music_backend_helper=(
            os.getenv("MUSIC_BACKEND_HELPER", "/usr/local/sbin/diablo-music-backend").strip()
            or "/usr/local/sbin/diablo-music-backend"
        ),
        dashboard_public_url=(
            os.getenv("DASHBOARD_PUBLIC_URL", "http://163.176.55.27").strip().rstrip("/")
            or "http://163.176.55.27"
        ),
    )
