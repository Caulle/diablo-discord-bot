from __future__ import annotations

import discord
from discord.ext import commands

from bot.utils.messages import error_embed, success_embed


class PrefixCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.hybrid_command(name="prefix", description="Altera o prefixo do bot apenas neste servidor.")
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    async def prefix(
        self,
        ctx: commands.Context,
        new_prefix: str,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        sanitized_prefix = new_prefix.strip()
        if not sanitized_prefix:
            await ctx.reply(embed=error_embed("Informe um prefixo valido."))
            return

        if len(sanitized_prefix) > 5:
            await ctx.reply(embed=error_embed("O prefixo pode ter no maximo 5 caracteres."))
            return

        await self.bot.ensure_guild_settings(ctx.guild.id)
        settings = await self.bot.guild_settings_repository.update_prefix(
            ctx.guild.id,
            sanitized_prefix,
        )

        await ctx.reply(
            embed=success_embed(
                f"Prefixo deste servidor alterado para `{settings.prefix}`."
            )
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PrefixCommands(bot))
