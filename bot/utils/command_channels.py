from __future__ import annotations

import discord
from discord.ext import commands


class CommandChannelRestricted(commands.CheckFailure):
    def __init__(self, channel_id: int) -> None:
        super().__init__("Command used outside the configured command channel.")
        self.channel_id = channel_id


def is_administrator(user: discord.abc.User) -> bool:
    return isinstance(user, discord.Member) and user.guild_permissions.administrator


async def get_command_channel_id(bot: commands.Bot, guild_id: int) -> int | None:
    settings = await bot.guild_settings_repository.get_guild_settings(guild_id)
    if settings is None:
        settings = await bot.ensure_guild_settings(guild_id)
    return settings.command_channel_id


async def assert_command_channel_allowed(
    *,
    bot: commands.Bot,
    guild_id: int | None,
    channel_id: int | None,
    user: discord.abc.User,
) -> None:
    if guild_id is None or channel_id is None:
        return

    if is_administrator(user):
        return

    configured_channel_id = await get_command_channel_id(bot, guild_id)
    if configured_channel_id is None:
        return

    if channel_id != configured_channel_id:
        raise CommandChannelRestricted(configured_channel_id)
