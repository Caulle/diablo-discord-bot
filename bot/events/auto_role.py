from __future__ import annotations

import logging

import discord
from discord.ext import commands


class AutoRoleEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self.bot.intents.members:
            self.logger.warning(
                "Auto-role is loaded, but members intent is disabled. "
                "New member joins will not be received."
            )
            return

        configured_guilds = 0
        for guild in self.bot.guilds:
            settings = await self.bot.guild_settings_repository.get_guild_settings(guild.id)
            if settings is not None and settings.auto_role_id is not None:
                configured_guilds += 1
                self.logger.info(
                    "Auto-role configured in guild %s with role %s",
                    guild.id,
                    settings.auto_role_id,
                )

        self.logger.info("Auto-role ready. Configured guild(s): %s", configured_guilds)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        self.logger.info(
            "Auto-role received member join | guild=%s member=%s",
            member.guild.id,
            member.id,
        )
        settings = await self.bot.guild_settings_repository.get_guild_settings(member.guild.id)
        if settings is None or settings.auto_role_id is None:
            self.logger.info("No auto-role configured for guild %s", member.guild.id)
            return

        role = member.guild.get_role(settings.auto_role_id)
        if role is None:
            self.logger.warning(
                "Configured auto-role %s not found in guild %s",
                settings.auto_role_id,
                member.guild.id,
            )
            return

        bot_member = member.guild.me
        if bot_member is None:
            return

        if not bot_member.guild_permissions.manage_roles:
            self.logger.warning("Missing Manage Roles permission for auto-role in guild %s", member.guild.id)
            return

        if role >= bot_member.top_role:
            self.logger.warning(
                "Cannot assign auto-role %s in guild %s because role hierarchy is too high",
                role.id,
                member.guild.id,
            )
            return

        try:
            await member.add_roles(role, reason="Cargo automatico para novo membro")
            self.logger.info(
                "Assigned auto-role %s to member %s in guild %s",
                role.id,
                member.id,
                member.guild.id,
            )
        except discord.Forbidden:
            self.logger.warning("Forbidden while assigning auto-role %s in guild %s", role.id, member.guild.id)
        except discord.HTTPException:
            self.logger.exception("Failed to assign auto-role %s in guild %s", role.id, member.guild.id)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AutoRoleEvents(bot))
