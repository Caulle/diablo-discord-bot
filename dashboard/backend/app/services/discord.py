from typing import Any
import asyncio
import logging
from time import monotonic

import httpx
from fastapi import HTTPException, status
from pydantic import BaseModel

from app.config import get_settings

ADMINISTRATOR = 0x0000000000000008
MANAGE_GUILD = 0x0000000000000020
logger = logging.getLogger("dashboard.discord")
_CACHE_TTL_SECONDS = 300.0
_BOT_GUILD_CACHE_TTL_SECONDS = 60.0
TEXT_LIKE_CHANNEL_TYPES = {0, 5, 10, 11, 12, 15, 16}
_manageable_guild_cache: dict[str, tuple[float, "ManageableGuildResult"]] = {}
_manageable_guild_locks: dict[str, asyncio.Lock] = {}
_bot_guild_cache: tuple[float, set[str]] | None = None


class DashboardGuild(BaseModel):
    id: str
    name: str
    icon: str | None = None
    owner: bool = False
    permissions: str
    can_manage: bool
    bot_present: bool


class ManageableGuildResult(BaseModel):
    guilds: list[DashboardGuild]
    bot_lookup_configured: bool
    total_user_manageable: int


class DiscordChannel(BaseModel):
    id: str
    name: str
    type: int


class DiscordRole(BaseModel):
    id: str
    name: str
    position: int
    managed: bool
    is_default: bool


def _response_excerpt(response: httpx.Response) -> str:
    text = response.text.replace("\r", " ").replace("\n", " ").strip()
    return text[:500] if text else "<empty>"


def _rate_limit_hint(response: httpx.Response) -> str:
    retry_after = response.headers.get("retry-after")
    remaining = response.headers.get("x-ratelimit-remaining")
    reset_after = response.headers.get("x-ratelimit-reset-after")
    return f"retry_after={retry_after} remaining={remaining} reset_after={reset_after}"


def _raise_discord_gateway_error(action: str, response: httpx.Response) -> None:
    logger.warning(
        "Discord API request failed: action=%s status=%s %s body=%s",
        action,
        response.status_code,
        _rate_limit_hint(response),
        _response_excerpt(response),
    )
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Could not complete Discord request: {action}.",
    )


def user_can_manage_guild(permissions: str, owner: bool = False) -> bool:
    if owner:
        return True

    try:
        permission_bits = int(permissions)
    except ValueError:
        return False

    return bool(permission_bits & ADMINISTRATOR or permission_bits & MANAGE_GUILD)


def _serialize_user_guild(payload: dict[str, Any], bot_guild_ids: set[str]) -> DashboardGuild:
    guild_id = str(payload["id"])
    permissions = str(payload.get("permissions", "0"))
    owner = bool(payload.get("owner", False))

    return DashboardGuild(
        id=guild_id,
        name=str(payload["name"]),
        icon=payload.get("icon"),
        owner=owner,
        permissions=permissions,
        can_manage=user_can_manage_guild(permissions, owner),
        bot_present=guild_id in bot_guild_ids,
    )


async def fetch_user_guilds(access_token: str) -> list[dict[str, Any]]:
    settings = get_settings()
    logger.info("Discord user guild fetch started")
    async with httpx.AsyncClient(base_url=settings.discord_api_base_url, timeout=10.0) as client:
        response = await client.get(
            "/users/@me/guilds",
            headers={"Authorization": f"Bearer {access_token}"},
        )

    if response.status_code == status.HTTP_401_UNAUTHORIZED:
        logger.warning("Discord user guild fetch unauthorized")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Discord session expired.",
        )

    if response.status_code >= 400:
        _raise_discord_gateway_error("fetch_user_guilds", response)

    guilds = list(response.json())
    logger.info("Discord user guild fetch completed: count=%s", len(guilds))
    return guilds


async def fetch_bot_guild_ids() -> set[str]:
    global _bot_guild_cache

    settings = get_settings()
    bot_token = settings.discord_bot_token.get_secret_value()
    if not bot_token:
        logger.warning("Discord bot guild fetch skipped: bot token missing")
        return set()

    now = monotonic()
    if _bot_guild_cache and _bot_guild_cache[0] > now:
        logger.info("Discord bot guild fetch served from cache: count=%s", len(_bot_guild_cache[1]))
        return set(_bot_guild_cache[1])

    logger.info("Discord bot guild fetch started")
    async with httpx.AsyncClient(base_url=settings.discord_api_base_url, timeout=10.0) as client:
        response = await client.get(
            "/users/@me/guilds",
            headers={"Authorization": f"Bot {bot_token}"},
        )

    if response.status_code >= 400:
        _raise_discord_gateway_error("fetch_bot_guilds", response)

    guild_ids = {str(guild["id"]) for guild in response.json()}
    _bot_guild_cache = (now + _BOT_GUILD_CACHE_TTL_SECONDS, set(guild_ids))
    logger.info("Discord bot guild fetch completed: count=%s", len(guild_ids))
    return guild_ids


async def fetch_guild_channels(guild_id: str) -> list[DiscordChannel]:
    settings = get_settings()
    bot_token = settings.discord_bot_token.get_secret_value()
    logger.info("Discord guild channel fetch started: guild_id=%s", guild_id)
    async with httpx.AsyncClient(base_url=settings.discord_api_base_url, timeout=10.0) as client:
        response = await client.get(
            f"/guilds/{guild_id}/channels",
            headers={"Authorization": f"Bot {bot_token}"},
        )

    if response.status_code >= 400:
        _raise_discord_gateway_error(f"fetch_guild_channels guild_id={guild_id}", response)

    channels = [
        DiscordChannel(id=str(channel["id"]), name=str(channel["name"]), type=int(channel["type"]))
        for channel in response.json()
        if int(channel["type"]) in TEXT_LIKE_CHANNEL_TYPES
    ]
    sorted_channels = sorted(channels, key=lambda channel: channel.name.lower())
    logger.info("Discord guild channel fetch completed: guild_id=%s count=%s", guild_id, len(sorted_channels))
    return sorted_channels


async def fetch_channel(channel_id: str) -> DiscordChannel | None:
    settings = get_settings()
    bot_token = settings.discord_bot_token.get_secret_value()
    logger.info("Discord channel fetch started: channel_id=%s", channel_id)
    async with httpx.AsyncClient(base_url=settings.discord_api_base_url, timeout=10.0) as client:
        response = await client.get(
            f"/channels/{channel_id}",
            headers={"Authorization": f"Bot {bot_token}"},
        )

    if response.status_code == status.HTTP_404_NOT_FOUND:
        logger.warning("Discord channel fetch not found: channel_id=%s", channel_id)
        return None

    if response.status_code >= 400:
        _raise_discord_gateway_error(f"fetch_channel channel_id={channel_id}", response)

    payload = response.json()
    channel_type = int(payload["type"])
    if channel_type not in TEXT_LIKE_CHANNEL_TYPES:
        logger.warning(
            "Discord channel fetch skipped unsupported type: channel_id=%s type=%s",
            channel_id,
            channel_type,
        )
        return DiscordChannel(
            id=str(payload["id"]),
            name=f"{payload.get('name', channel_id)} (tipo {channel_type})",
            type=channel_type,
        )

    channel = DiscordChannel(
        id=str(payload["id"]),
        name=str(payload.get("name") or channel_id),
        type=channel_type,
    )
    logger.info(
        "Discord channel fetch completed: channel_id=%s type=%s name=%s",
        channel.id,
        channel.type,
        channel.name,
    )
    return channel


async def fetch_guild_roles(guild_id: str) -> list[DiscordRole]:
    settings = get_settings()
    bot_token = settings.discord_bot_token.get_secret_value()
    logger.info("Discord guild role fetch started: guild_id=%s", guild_id)
    async with httpx.AsyncClient(base_url=settings.discord_api_base_url, timeout=10.0) as client:
        response = await client.get(
            f"/guilds/{guild_id}/roles",
            headers={"Authorization": f"Bot {bot_token}"},
        )

    if response.status_code >= 400:
        _raise_discord_gateway_error(f"fetch_guild_roles guild_id={guild_id}", response)

    roles = [
        DiscordRole(
            id=str(role["id"]),
            name=str(role["name"]),
            position=int(role.get("position", 0)),
            managed=bool(role.get("managed", False)),
            is_default=str(role["id"]) == guild_id,
        )
        for role in response.json()
    ]
    sorted_roles = sorted(roles, key=lambda role: role.position, reverse=True)
    logger.info("Discord guild role fetch completed: guild_id=%s count=%s", guild_id, len(sorted_roles))
    return sorted_roles


async def fetch_guild_role(guild_id: str, role_id: str) -> DiscordRole | None:
    settings = get_settings()
    bot_token = settings.discord_bot_token.get_secret_value()
    logger.info("Discord guild role fetch started: guild_id=%s role_id=%s", guild_id, role_id)
    async with httpx.AsyncClient(base_url=settings.discord_api_base_url, timeout=10.0) as client:
        response = await client.get(
            f"/guilds/{guild_id}/roles/{role_id}",
            headers={"Authorization": f"Bot {bot_token}"},
        )

    if response.status_code == status.HTTP_404_NOT_FOUND:
        logger.warning("Discord guild role fetch not found: guild_id=%s role_id=%s", guild_id, role_id)
        return None

    if response.status_code >= 400:
        _raise_discord_gateway_error(f"fetch_guild_role guild_id={guild_id} role_id={role_id}", response)

    payload = response.json()
    role = DiscordRole(
        id=str(payload["id"]),
        name=str(payload["name"]),
        position=int(payload.get("position", 0)),
        managed=bool(payload.get("managed", False)),
        is_default=str(payload["id"]) == guild_id,
    )
    logger.info(
        "Discord guild role fetch completed: guild_id=%s role_id=%s managed=%s",
        guild_id,
        role.id,
        role.managed,
    )
    return role


async def list_manageable_guilds(access_token: str) -> ManageableGuildResult:
    now = monotonic()
    cached = _manageable_guild_cache.get(access_token)
    if cached and cached[0] > now:
        logger.info(
            "Manageable guild list served from cache: guilds=%s total_user_manageable=%s",
            len(cached[1].guilds),
            cached[1].total_user_manageable,
        )
        return cached[1]

    lock = _manageable_guild_locks.setdefault(access_token, asyncio.Lock())
    async with lock:
        now = monotonic()
        cached = _manageable_guild_cache.get(access_token)
        if cached and cached[0] > now:
            logger.info(
                "Manageable guild list served from cache after wait: guilds=%s total_user_manageable=%s",
                len(cached[1].guilds),
                cached[1].total_user_manageable,
            )
            return cached[1]

        settings = get_settings()
        try:
            user_guilds = await fetch_user_guilds(access_token)
            bot_guild_ids = await fetch_bot_guild_ids()
        except HTTPException as exc:
            cached = _manageable_guild_cache.get(access_token)
            if cached and exc.status_code == status.HTTP_502_BAD_GATEWAY:
                _manageable_guild_cache[access_token] = (monotonic() + 60.0, cached[1])
                logger.warning(
                    "Manageable guild list served from stale cache after Discord failure: guilds=%s",
                    len(cached[1].guilds),
                )
                return cached[1]
            raise

        guilds = [_serialize_user_guild(guild, bot_guild_ids) for guild in user_guilds]
        user_manageable = [guild for guild in guilds if guild.can_manage]
        manageable_with_bot = [guild for guild in user_manageable if guild.bot_present]

        result = ManageableGuildResult(
            guilds=sorted(manageable_with_bot, key=lambda guild: guild.name.lower()),
            bot_lookup_configured=bool(settings.discord_bot_token.get_secret_value()),
            total_user_manageable=len(user_manageable),
        )
        _manageable_guild_cache[access_token] = (monotonic() + _CACHE_TTL_SECONDS, result)
        logger.info(
            "Manageable guild list computed: guilds=%s total_user_manageable=%s bot_lookup_configured=%s",
            len(result.guilds),
            result.total_user_manageable,
            result.bot_lookup_configured,
        )
        return result
