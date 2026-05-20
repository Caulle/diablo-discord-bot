from __future__ import annotations

import discord
from discord.ext import commands

from bot.repositories.season_repository import SeasonRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.profile.profile_service import ProfileService
from bot.services.seasons.season_service import SeasonService
from bot.utils.messages import error_embed


class SeasonRankingCommands(commands.Cog):
    CATEGORY_ALIASES = {
        "nivel": "level",
        "level": "level",
        "call": "voice",
        "voz": "voice",
        "mensagens": "messages",
        "messages": "messages",
        "economia": "economy",
        "money": "economy",
    }
    CATEGORY_LABELS = {
        "level": "Nivel",
        "voice": "Tempo em call",
        "messages": "Mensagens",
        "economy": "Economia",
    }

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.repository = SeasonRepository(bot.database)

    @commands.hybrid_command(name="rank", description="Mostra ranking da temporada atual.")
    @commands.guild_only()
    async def rank(self, ctx: commands.Context, categoria: str = "nivel") -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        category = self.CATEGORY_ALIASES.get(categoria.lower())
        if category is None:
            await ctx.reply(
                embed=error_embed("Categoria invalida. Use: nivel, call, mensagens ou economia.")
            )
            return

        season_key = SeasonService.current_season_key()
        rows = await self.repository.list_top_users(ctx.guild.id, season_key, category)
        embed = discord.Embed(
            title=f"Ranking da temporada - {self.CATEGORY_LABELS[category]}",
            description=f"Temporada atual: `{season_key}`",
            color=discord.Color.gold(),
        )

        if not rows:
            embed.add_field(name="Ranking", value="Ainda nao ha dados para esta categoria.", inline=False)
            await ctx.reply(embed=embed)
            return

        lines = []
        for position, (user_id, value) in enumerate(rows, start=1):
            member = ctx.guild.get_member(user_id)
            name = member.display_name if member is not None else f"Usuario {user_id}"
            lines.append(f"`{position}.` {name} - {self._format_value(category, value)}")

        embed.add_field(name="Top jogadores", value="\n".join(lines), inline=False)
        await ctx.reply(embed=embed)

    @staticmethod
    def _format_value(category: str, value: int) -> str:
        if category == "voice":
            return ProfileService.format_duration(value)
        if category == "economy":
            return EconomyService.format_money(value)
        if category == "messages":
            return f"{value} mensagens"
        return f"{value} XP"


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SeasonRankingCommands(bot))
