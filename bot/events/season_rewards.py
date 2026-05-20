from __future__ import annotations

import logging

import discord
from discord.ext import commands, tasks

from bot.repositories.season_repository import SeasonRepository
from bot.services.seasons.season_service import SeasonService


class SeasonRewardEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self.season_service = SeasonService(SeasonRepository(bot.database))
        self.season_rollover_loop.start()

    def cog_unload(self) -> None:
        self.season_rollover_loop.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        for guild in self.bot.guilds:
            await self.season_service.initialize_guild_state(guild.id)
            await self.season_service.process_monthly_rollover(guild)

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self.season_service.initialize_guild_state(guild.id)

    @tasks.loop(hours=1)
    async def season_rollover_loop(self) -> None:
        for guild in self.bot.guilds:
            try:
                await self.season_service.process_monthly_rollover(guild)
            except discord.Forbidden:
                self.logger.warning(
                    "Missing permissions to manage season reward roles in guild %s",
                    guild.id,
                )
            except Exception:
                self.logger.exception("Failed to process season rollover for guild %s", guild.id)

    @season_rollover_loop.before_loop
    async def before_season_rollover_loop(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SeasonRewardEvents(bot))
