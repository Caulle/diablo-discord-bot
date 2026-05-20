import logging

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.routes.guilds import _get_access_token
from app.services.discord import (
    DiscordChannel,
    DiscordRole,
    fetch_channel,
    fetch_guild_channels,
    fetch_guild_role,
    fetch_guild_roles,
    list_manageable_guilds,
)
from app.services.settings_store import (
    GuildSettingsRecord,
    LogSettingsRecord,
    PokemonSettingsRecord,
    ensure_guild_settings,
    ensure_pokemon_settings,
    get_log_settings,
    update_log_settings,
    update_guild_settings,
    update_pokemon_settings,
)

router = APIRouter(prefix="/guilds/{guild_id}", tags=["settings"])
logger = logging.getLogger("dashboard.settings")


class GuildResourcesResponse(BaseModel):
    channels: list[DiscordChannel]
    roles: list[DiscordRole]


async def _include_saved_channel(
    channels: list[DiscordChannel],
    channel_id: str | None,
) -> list[DiscordChannel]:
    if not channel_id or any(channel.id == channel_id for channel in channels):
        return channels

    channel = await fetch_channel(channel_id)
    if not channel:
        return channels

    return [channel, *channels]


async def _include_saved_role(
    roles: list[DiscordRole],
    guild_id: str,
    role_id: str | None,
) -> list[DiscordRole]:
    if not role_id or any(role.id == role_id for role in roles):
        return roles

    role = await fetch_guild_role(guild_id, role_id)
    if not role:
        return roles

    return [role, *roles]


class GuildSettingsPatch(BaseModel):
    prefix: str | None = Field(default=None, max_length=5)
    command_channel_id: str | None = None
    log_channel_id: str | None = None
    auto_role_id: str | None = None
    dj_role_id: str | None = None
    clear_command_channel: bool = False
    clear_log_channel: bool = False
    clear_auto_role: bool = False
    clear_dj_role: bool = False


class LogSettingsPatch(BaseModel):
    events: dict[str, bool]


class PokemonSettingsPatch(BaseModel):
    spawn_channel_id: str | None = None
    clear_spawn_channel: bool = False
    check_interval_seconds: int | None = Field(default=None, ge=60, le=86400)
    base_spawn_chance: int | None = Field(default=None, ge=0, le=100)
    spawn_chance_increment: int | None = Field(default=None, ge=0, le=100)
    min_seconds_between_spawns: int | None = Field(default=None, ge=0, le=86400)
    capture_window_seconds: int | None = Field(default=None, ge=15, le=3600)


async def require_manageable_guild(request: Request, guild_id: str) -> None:
    token = _get_access_token(request)
    logger.info("Guild permission check started: guild_id=%s", guild_id)
    result = await list_manageable_guilds(token)
    if not any(guild.id == guild_id for guild in result.guilds):
        logger.warning("Guild permission check rejected: guild_id=%s", guild_id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Guild not found or not manageable.",
        )
    logger.info("Guild permission check completed: guild_id=%s", guild_id)


@router.get("/settings", response_model=GuildSettingsRecord)
async def get_settings(guild_id: str, request: Request) -> GuildSettingsRecord:
    logger.info("Guild settings requested: guild_id=%s", guild_id)
    await require_manageable_guild(request, guild_id)
    settings = await ensure_guild_settings(int(guild_id))
    logger.info("Guild settings loaded: guild_id=%s prefix=%s", guild_id, settings.prefix)
    return settings


@router.get("/logs", response_model=LogSettingsRecord)
async def get_logs(guild_id: str, request: Request) -> LogSettingsRecord:
    logger.info("Guild log settings requested: guild_id=%s", guild_id)
    await require_manageable_guild(request, guild_id)
    settings = await get_log_settings(int(guild_id))
    logger.info("Guild log settings loaded: guild_id=%s events=%s", guild_id, len(settings.events))
    return settings


@router.patch("/logs", response_model=LogSettingsRecord)
async def patch_logs(
    guild_id: str,
    payload: LogSettingsPatch,
    request: Request,
) -> LogSettingsRecord:
    logger.info("Guild log settings update requested: guild_id=%s events=%s", guild_id, len(payload.events))
    await require_manageable_guild(request, guild_id)
    try:
        settings = await update_log_settings(int(guild_id), payload.events)
    except ValueError as exc:
        logger.warning("Guild log settings update rejected: guild_id=%s error=%s", guild_id, exc)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    logger.info("Guild log settings update completed: guild_id=%s", guild_id)
    return settings


@router.get("/pokemon", response_model=PokemonSettingsRecord)
async def get_pokemon(guild_id: str, request: Request) -> PokemonSettingsRecord:
    logger.info("Pokemon settings requested: guild_id=%s", guild_id)
    await require_manageable_guild(request, guild_id)
    return await ensure_pokemon_settings(int(guild_id))


@router.patch("/pokemon", response_model=PokemonSettingsRecord)
async def patch_pokemon(
    guild_id: str,
    payload: PokemonSettingsPatch,
    request: Request,
) -> PokemonSettingsRecord:
    logger.info("Pokemon settings update requested: guild_id=%s", guild_id)
    await require_manageable_guild(request, guild_id)
    return await update_pokemon_settings(
        int(guild_id),
        spawn_channel_id=payload.spawn_channel_id,
        clear_spawn_channel=payload.clear_spawn_channel,
        check_interval_seconds=payload.check_interval_seconds,
        base_spawn_chance=payload.base_spawn_chance,
        spawn_chance_increment=payload.spawn_chance_increment,
        min_seconds_between_spawns=payload.min_seconds_between_spawns,
        capture_window_seconds=payload.capture_window_seconds,
    )


@router.patch("/settings", response_model=GuildSettingsRecord)
async def patch_settings(
    guild_id: str,
    payload: GuildSettingsPatch,
    request: Request,
) -> GuildSettingsRecord:
    logger.info(
        "Guild settings update requested: guild_id=%s prefix_changed=%s command_channel_changed=%s "
        "log_channel_changed=%s auto_role_changed=%s dj_role_changed=%s clear_command_channel=%s "
        "clear_log_channel=%s clear_auto_role=%s clear_dj_role=%s",
        guild_id,
        payload.prefix is not None,
        payload.command_channel_id is not None,
        payload.log_channel_id is not None,
        payload.auto_role_id is not None,
        payload.dj_role_id is not None,
        payload.clear_command_channel,
        payload.clear_log_channel,
        payload.clear_auto_role,
        payload.clear_dj_role,
    )
    await require_manageable_guild(request, guild_id)
    prefix = payload.prefix.strip() if payload.prefix is not None else None
    if prefix is not None and not prefix:
        logger.warning("Guild settings update rejected: guild_id=%s reason=invalid_prefix", guild_id)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid prefix.")

    settings = await update_guild_settings(
        int(guild_id),
        prefix=prefix,
        command_channel_id=payload.command_channel_id,
        log_channel_id=payload.log_channel_id,
        auto_role_id=payload.auto_role_id,
        dj_role_id=payload.dj_role_id,
        clear_command_channel=payload.clear_command_channel,
        clear_log_channel=payload.clear_log_channel,
        clear_auto_role=payload.clear_auto_role,
        clear_dj_role=payload.clear_dj_role,
    )
    logger.info("Guild settings update completed: guild_id=%s prefix=%s", guild_id, settings.prefix)
    return settings


@router.get("/resources", response_model=GuildResourcesResponse)
async def get_resources(guild_id: str, request: Request) -> GuildResourcesResponse:
    logger.info("Guild resources requested: guild_id=%s", guild_id)
    await require_manageable_guild(request, guild_id)
    channels = await fetch_guild_channels(guild_id)
    roles = await fetch_guild_roles(guild_id)
    settings = await ensure_guild_settings(int(guild_id))
    pokemon_settings = await ensure_pokemon_settings(int(guild_id))
    channels = await _include_saved_channel(channels, settings.command_channel_id)
    channels = await _include_saved_channel(channels, settings.log_channel_id)
    channels = await _include_saved_channel(channels, pokemon_settings.spawn_channel_id)
    roles = await _include_saved_role(roles, guild_id, settings.auto_role_id)
    roles = await _include_saved_role(roles, guild_id, settings.dj_role_id)
    channel_ids = {channel.id for channel in channels}
    role_ids = {role.id for role in roles}
    logger.info(
        "Guild resources loaded: guild_id=%s channels=%s roles=%s command_channel_present=%s "
        "log_channel_present=%s auto_role_present=%s dj_role_present=%s",
        guild_id,
        len(channels),
        len(roles),
        bool(settings.command_channel_id and settings.command_channel_id in channel_ids),
        bool(settings.log_channel_id and settings.log_channel_id in channel_ids),
        bool(settings.auto_role_id and settings.auto_role_id in role_ids),
        bool(settings.dj_role_id and settings.dj_role_id in role_ids),
    )
    return GuildResourcesResponse(channels=channels, roles=roles)
