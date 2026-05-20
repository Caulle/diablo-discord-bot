from __future__ import annotations

import logging
from typing import Optional

import discord
from discord.ext import commands

from bot.services.admin.nuke_service import (
    InvalidChannelError,
    MissingBotPermissionsError,
    NukeService,
)
from bot.utils.messages import error_embed


class AdminCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self.nuke_service = NukeService()

    @commands.hybrid_command(name="nuke", description="Limpa completamente um canal de texto ou voz.")
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    async def nuke(
        self,
        ctx: commands.Context,
        channel: Optional[discord.abc.GuildChannel] = None,
    ) -> None:
        target_channel = channel or ctx.channel

        if not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if not isinstance(target_channel, (discord.TextChannel, discord.VoiceChannel)):
            await ctx.reply(embed=error_embed("O canal alvo precisa ser um canal de texto ou voz."))
            return

        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Nao foi possivel identificar o servidor deste comando."))
            return

        if ctx.interaction is not None and not ctx.interaction.response.is_done():
            await ctx.defer(ephemeral=True)

        try:
            cloned_channel = await self.nuke_service.reset_channel(
                guild=ctx.guild,
                actor=ctx.author,
                channel=target_channel,
            )
        except InvalidChannelError as exc:
            await self._send_error(ctx, str(exc))
            return
        except MissingBotPermissionsError as exc:
            await self._send_error(ctx, str(exc))
            return
        except discord.Forbidden:
            self.logger.exception("Discord denied the nuke operation")
            await self._send_error(
                ctx,
                "Nao consegui recriar o canal. Verifique se o bot possui permissoes suficientes.",
            )
            return
        except discord.HTTPException:
            self.logger.exception("Discord HTTP exception while nuking channel")
            await self._send_error(ctx, "O Discord retornou um erro ao tentar resetar o canal.")
            return

        success_message = f"✅ Canal limpo por {ctx.author.mention}"

        if isinstance(cloned_channel, discord.TextChannel):
            await cloned_channel.send(success_message)

        if ctx.interaction is not None:
            await ctx.interaction.followup.send(success_message, ephemeral=True)
        elif not isinstance(cloned_channel, discord.TextChannel):
            await ctx.reply(success_message)

    async def _send_error(self, ctx: commands.Context, message: str) -> None:
        if ctx.interaction is not None:
            await ctx.interaction.followup.send(embed=error_embed(message), ephemeral=True)
            return
        await ctx.reply(embed=error_embed(message))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AdminCommands(bot))
