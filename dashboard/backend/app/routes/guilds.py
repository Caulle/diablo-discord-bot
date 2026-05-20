import logging

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from app.services.discord import DashboardGuild, list_manageable_guilds
from app.services.session_tokens import get_access_token

router = APIRouter(prefix="/guilds", tags=["guilds"])
logger = logging.getLogger("dashboard.guilds")


class GuildListResponse(BaseModel):
    guilds: list[DashboardGuild]
    bot_lookup_configured: bool
    total_user_manageable: int


def _get_access_token(request: Request) -> str:
    token_key = request.session.get("discord_access_token_key") or request.headers.get(
        "x-dashboard-session"
    )
    token = get_access_token(token_key)
    if not token:
        logger.warning("Guild access rejected: missing dashboard access token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if not request.session.get("discord_access_token_key") and token_key:
        request.session["discord_access_token_key"] = token_key
        logger.info("Guild access accepted through dashboard session header")

    return str(token)


@router.get("", response_model=GuildListResponse)
async def list_guilds(request: Request) -> GuildListResponse:
    token = _get_access_token(request)
    logger.info("Guild list requested")
    result = await list_manageable_guilds(token)
    logger.info(
        "Guild list loaded: guilds=%s bot_lookup_configured=%s total_user_manageable=%s",
        len(result.guilds),
        result.bot_lookup_configured,
        result.total_user_manageable,
    )
    return GuildListResponse(
        guilds=result.guilds,
        bot_lookup_configured=result.bot_lookup_configured,
        total_user_manageable=result.total_user_manageable,
    )


@router.get("/{guild_id}", response_model=DashboardGuild)
async def get_guild(guild_id: str, request: Request) -> DashboardGuild:
    token = _get_access_token(request)
    logger.info("Guild detail requested: guild_id=%s", guild_id)
    result = await list_manageable_guilds(token)

    for guild in result.guilds:
        if guild.id == guild_id:
            logger.info("Guild detail loaded: guild_id=%s bot_present=%s", guild_id, guild.bot_present)
            return guild

    logger.warning("Guild detail rejected: guild_id=%s reason=not_manageable_or_not_found", guild_id)
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Guild not found or not manageable.",
    )
