from __future__ import annotations

import logging

import discord
from discord.ext import commands, tasks

from bot.repositories.profile_repository import ProfileRepository
from bot.repositories.achievement_repository import AchievementRepository
from bot.repositories.xp_repository import XpRepository
from bot.services.achievements.achievement_service import AchievementService
from bot.services.profile.profile_service import ProfileService
from bot.services.xp.xp_service import XpService


class ProfileVoiceEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        repository = ProfileRepository(bot.database)
        self.profile_repository = repository
        self.profile_service = ProfileService(repository)
        self.achievement_service = AchievementService(AchievementRepository(bot.database))
        self.xp_service = XpService(XpRepository(bot.database))
        self._voice_sessions_loaded = False
        self.voice_xp_loop.start()

    def cog_unload(self) -> None:
        self.voice_xp_loop.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._voice_sessions_loaded:
            return

        await self.profile_repository.clear_active_voice_sessions()
        for guild in self.bot.guilds:
            for voice_channel in guild.voice_channels:
                for member in voice_channel.members:
                    if member.bot:
                        continue
                    await self.profile_service.start_voice_session(guild.id, member.id)
        self._voice_sessions_loaded = True

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot:
            return

        if before.channel is None and after.channel is not None:
            total_call_joins = await self.profile_service.increment_call_join_count(member.guild.id, member.id)
            await self.achievement_service.check_voice_achievements(
                member.guild.id,
                member.id,
                total_call_joins,
            )
            await self.profile_service.start_voice_session(member.guild.id, member.id)
            return

        if before.channel is not None and after.channel is None:
            await self.xp_service.award_voice_xp_for_active_sessions()
            await self.profile_service.stop_voice_session(member.guild.id, member.id)
            return

        if before.channel is not None and after.channel is not None and before.channel.id != after.channel.id:
            await self.xp_service.award_voice_xp_for_active_sessions()
            await self.profile_service.restart_voice_session(member.guild.id, member.id)

    @tasks.loop(minutes=1)
    async def voice_xp_loop(self) -> None:
        awarded_users = await self.xp_service.award_voice_xp_for_active_sessions()
        if awarded_users:
            self.logger.info("Awarded voice XP to %s active user(s)", awarded_users)

    @voice_xp_loop.before_loop
    async def before_voice_xp_loop(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProfileVoiceEvents(bot))
