from __future__ import annotations

import discord
from discord.ext import commands

from bot.utils.messages import error_embed, success_embed


class CommandChannelCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.hybrid_command(
        name="commandchannel",
        description="Define ou remove o canal onde usuarios comuns podem usar comandos.",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    async def command_channel(
        self,
        ctx: commands.Context,
        channel: discord.TextChannel | None = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        await self.bot.ensure_guild_settings(ctx.guild.id)
        settings = await self.bot.guild_settings_repository.update_command_channel(
            ctx.guild.id,
            channel.id if channel is not None else None,
        )

        if settings.command_channel_id is None:
            await ctx.reply(
                embed=success_embed("Restricao de canal para comandos removida neste servidor.")
            )
            return

        await ctx.reply(
            embed=success_embed(
                f"Usuarios comuns agora devem usar comandos em {channel.mention}."
            )
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CommandChannelCommands(bot))
