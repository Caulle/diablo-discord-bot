from __future__ import annotations

import logging

import discord


class NukeError(Exception):
    """Base nuke service error."""


class InvalidChannelError(NukeError):
    """Raised when the target channel cannot be nuked."""


class MissingBotPermissionsError(NukeError):
    """Raised when the bot lacks the required permissions."""


class NukeService:
    def __init__(self) -> None:
        self.logger = logging.getLogger(self.__class__.__name__)

    async def reset_channel(
        self,
        *,
        guild: discord.Guild,
        actor: discord.Member,
        channel: discord.abc.GuildChannel,
        reason: str | None = None,
    ) -> discord.abc.GuildChannel:
        if not isinstance(channel, (discord.TextChannel, discord.VoiceChannel)):
            raise InvalidChannelError("Only text and voice channels can be reset with this command.")

        me = guild.me
        if me is None:
            raise MissingBotPermissionsError("Could not resolve the bot member in this server.")

        channel_permissions = channel.permissions_for(me)
        missing_permissions = []
        if not channel_permissions.manage_channels:
            missing_permissions.append("Manage Channels")
        if not channel_permissions.view_channel:
            missing_permissions.append("View Channel")

        if missing_permissions:
            raise MissingBotPermissionsError(
                "Bot is missing required permissions in the target channel: "
                + ", ".join(missing_permissions)
            )

        audit_reason = reason or f"Nuked by {actor} ({actor.id})"

        self.logger.info(
            "Resetting channel %s (%s) in guild %s (%s) requested by %s (%s)",
            channel.name,
            channel.id,
            guild.name,
            guild.id,
            actor,
            actor.id,
        )

        cloned_channel = await channel.clone(reason=audit_reason)
        await cloned_channel.edit(position=channel.position)
        await channel.delete(reason=audit_reason)
        return cloned_channel
