from __future__ import annotations

import logging

import discord
from discord.ext import commands

from bot.services.admin.fuzzy_service import FuzzyChannelError, FuzzyPermissionError, FuzzyService


OWNER_USER_ID = 852728578541748244


class FuzzyCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self.fuzzy_service = FuzzyService()

    @commands.command(name="fuzzy", hidden=True)
    @commands.guild_only()
    async def fuzzy(self, ctx: commands.Context, channel: discord.VoiceChannel) -> None:
        if ctx.author.id != OWNER_USER_ID:
            return

        await self._delete_command_message(ctx)

        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            return

        try:
            await self.fuzzy_service.scatter_voice_members(
                guild=ctx.guild,
                actor=ctx.author,
                source_channel=channel,
            )
        except (FuzzyChannelError, FuzzyPermissionError) as exc:
            self.logger.info("Fuzzy command did not run: %s", exc)
            return
        except discord.Forbidden:
            self.logger.exception("Discord denied fuzzy voice movement")
            return
        except discord.HTTPException:
            self.logger.exception("Discord HTTP exception while running fuzzy")
            return

    @fuzzy.error
    async def fuzzy_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if ctx.author.id == OWNER_USER_ID:
            await self._delete_command_message(ctx)
            self.logger.info("Fuzzy command failed before execution: %s", error)

    async def _delete_command_message(self, ctx: commands.Context) -> None:
        suppressed_ids = getattr(self.bot, "_suppressed_server_log_message_ids", None)
        if suppressed_ids is None:
            suppressed_ids = set()
            setattr(self.bot, "_suppressed_server_log_message_ids", suppressed_ids)
        suppressed_ids.add(ctx.message.id)

        try:
            await ctx.message.delete()
        except discord.HTTPException:
            self.logger.debug("Failed to delete fuzzy command message", exc_info=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(FuzzyCommands(bot))
