from __future__ import annotations

import discord
from discord.ext import commands

from bot.utils.messages import error_embed, success_embed


class DjRoleCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.hybrid_command(
        name="setroledj",
        description="Define ou remove o cargo que pode gerenciar toda a fila de musica.",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    async def dj_role(
        self,
        ctx: commands.Context,
        role_id: str | None = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        await self.bot.ensure_guild_settings(ctx.guild.id)
        if role_id is None:
            await self.bot.guild_settings_repository.update_dj_role(ctx.guild.id, None)
            await ctx.reply(embed=success_embed("Cargo de DJ removido."))
            return

        if not role_id.isdigit():
            await ctx.reply(embed=error_embed("Informe um ID numerico de cargo valido."))
            return

        role = ctx.guild.get_role(int(role_id))
        if role is None:
            await ctx.reply(embed=error_embed("Nao encontrei um cargo com esse ID neste servidor."))
            return

        if role.is_default():
            await ctx.reply(embed=error_embed("Nao e possivel configurar o cargo @everyone como cargo de DJ."))
            return

        settings = await self.bot.guild_settings_repository.update_dj_role(ctx.guild.id, role.id)
        await ctx.reply(
            embed=success_embed(
                f"Usuarios com o cargo <@&{settings.dj_role_id}> poderao gerenciar toda a fila."
            )
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(DjRoleCommands(bot))
