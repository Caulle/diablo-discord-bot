from __future__ import annotations

import logging

import aiohttp
import discord


LOGGER = logging.getLogger(__name__)
SPRITE_URL_TEMPLATE = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/{pokemon_id}.png"
SHINY_SPRITE_URL_TEMPLATE = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/shiny/{pokemon_id}.png"
_FAILED_EMOJI_CREATIONS: set[tuple[int, str]] = set()


async def resolve_pokemon_icon_emoji(
    *,
    guild: discord.Guild,
    pokemon_id: int,
    is_shiny: bool,
) -> str | None:
    emoji_name = _emoji_name(pokemon_id, is_shiny)
    existing = discord.utils.get(guild.emojis, name=emoji_name)
    if existing is not None:
        return str(existing)

    failure_key = (guild.id, emoji_name)
    if failure_key in _FAILED_EMOJI_CREATIONS:
        return None

    member = guild.me
    if member is None:
        _FAILED_EMOJI_CREATIONS.add(failure_key)
        return None

    permissions = member.guild_permissions
    can_manage_emojis = (
        getattr(permissions, "manage_emojis_and_stickers", False)
        or getattr(permissions, "manage_expressions", False)
        or getattr(permissions, "manage_emojis", False)
    )
    if not can_manage_emojis:
        _FAILED_EMOJI_CREATIONS.add(failure_key)
        return None

    image_bytes = await _fetch_sprite_bytes(pokemon_id=pokemon_id, is_shiny=is_shiny)
    if image_bytes is None:
        _FAILED_EMOJI_CREATIONS.add(failure_key)
        return None

    try:
        emoji = await guild.create_custom_emoji(
            name=emoji_name,
            image=image_bytes,
            reason="Pokemon collection icon for Diablo bot.",
        )
    except discord.HTTPException:
        LOGGER.info("Could not create pokemon icon emoji %s in guild %s", emoji_name, guild.id, exc_info=True)
        _FAILED_EMOJI_CREATIONS.add(failure_key)
        return None

    return str(emoji)


def pokemon_sprite_url(*, pokemon_id: int, is_shiny: bool) -> str:
    template = SHINY_SPRITE_URL_TEMPLATE if is_shiny else SPRITE_URL_TEMPLATE
    return template.format(pokemon_id=pokemon_id)


def _emoji_name(pokemon_id: int, is_shiny: bool) -> str:
    prefix = "pokes" if is_shiny else "poke"
    return f"{prefix}_{pokemon_id}"


async def _fetch_sprite_bytes(*, pokemon_id: int, is_shiny: bool) -> bytes | None:
    timeout = aiohttp.ClientTimeout(total=12, connect=4)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.get(pokemon_sprite_url(pokemon_id=pokemon_id, is_shiny=is_shiny)) as response:
                if response.status != 200:
                    return None
                return await response.read()
        except aiohttp.ClientError:
            return None
