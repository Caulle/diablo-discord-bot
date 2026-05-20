from __future__ import annotations

from discord.ext import commands

from bot.repositories.achievement_repository import AchievementRepository
from bot.repositories.profile_repository import ProfileRepository
from bot.repositories.season_repository import SeasonRepository
from bot.services.achievements.achievement_service import AchievementService
from bot.services.profile.profile_service import ProfileService
from bot.services.seasons.season_service import SeasonService
from bot.repositories.xp_repository import XpRepository
from bot.services.xp.xp_service import XpService


class XpTrackingEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.xp_service = XpService(XpRepository(bot.database))
        self.profile_service = ProfileService(ProfileRepository(bot.database))
        self.achievement_service = AchievementService(AchievementRepository(bot.database))
        self.season_repository = SeasonRepository(bot.database)

    @commands.Cog.listener()
    async def on_message(self, message) -> None:
        if message.author.bot:
            return

        if message.guild is None:
            return

        if not message.content.strip():
            return

        total_messages = await self.profile_service.increment_message_count(
            guild_id=message.guild.id,
            user_id=message.author.id,
        )
        await self.achievement_service.check_message_achievements(
            guild_id=message.guild.id,
            user_id=message.author.id,
            total_messages=total_messages,
        )
        await self.season_repository.add_message(
            message.guild.id,
            message.author.id,
            SeasonService.current_season_key(),
        )
        await self.xp_service.award_message_xp_if_eligible(
            guild_id=message.guild.id,
            user_id=message.author.id,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(XpTrackingEvents(bot))
