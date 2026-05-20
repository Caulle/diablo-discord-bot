from __future__ import annotations

import logging

import discord
from discord.ext import commands

from bot.services.admin.clear_service import (
    ClearService,
    InvalidClearAmountError,
    InvalidClearChannelError,
    MissingClearPermissionsError,
)
from bot.utils.messages import error_embed, success_embed


class ClearCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self.clear_service = ClearService()

    @commands.hybrid_command(name="clear", description="Apaga mensagens recentes do chat atual.")
    @commands.guild_only()
    async def clear(
        self,
        ctx: commands.Context,
        target: discord.Member | None = None,
        amount: int | None = None,
    ) -> None:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if not isinstance(ctx.channel, discord.abc.GuildChannel):
            await ctx.reply(embed=error_embed("Nao consegui identificar o canal deste comando."))
            return

        if ctx.interaction is not None and not ctx.interaction.response.is_done():
            await ctx.defer(ephemeral=True)

        exclude_message_id = None if ctx.interaction is not None else ctx.message.id
        can_clear_others = (
            ctx.author.guild_permissions.administrator
            or ctx.author.guild_permissions.manage_messages
        )
        if amount is None:
            if target is None:
                await self._send_error(ctx, f"Uso correto: `{ctx.clean_prefix}clear [@usuario] <quantidade>`")
                return
            await self._send_error(
                ctx,
                (
                    "Faltou informar a quantidade de mensagens."
                    f"\nUso correto: `{ctx.clean_prefix}clear [@usuario] <quantidade>`"
                ),
            )
            return

        if target is not None and not can_clear_others:
            await self._send_error(
                ctx,
                "Voce precisa da permissao `Gerenciar mensagens` para limpar mensagens de outro usuario.",
            )
            return

        own_only = not can_clear_others

        try:
            deleted_count = await self.clear_service.clear_messages(
                guild=ctx.guild,
                actor=ctx.author,
                channel=ctx.channel,
                amount=amount,
                exclude_message_id=exclude_message_id,
                own_only=own_only,
                target_user_id=target.id if target is not None else None,
            )
        except (InvalidClearAmountError, InvalidClearChannelError, MissingClearPermissionsError) as exc:
            await self._send_error(ctx, str(exc))
            return
        except discord.Forbidden:
            self.logger.exception("Discord denied the clear operation")
            await self._send_error(ctx, "Nao consegui apagar as mensagens. Verifique as permissoes do bot.")
            return
        except discord.HTTPException:
            self.logger.exception("Discord HTTP exception while clearing messages")
            await self._send_error(
                ctx,
                "O Discord retornou um erro ao apagar mensagens. Mensagens muito antigas podem nao ser apagadas em lote.",
            )
            return

        if ctx.interaction is None:
            await self._delete_command_message(ctx)

        if target is not None:
            message = f"Limpei {deleted_count} mensagem(ns) de {target.mention} neste chat."
        elif own_only:
            message = f"Limpei {deleted_count} mensagem(ns) suas neste chat."
        else:
            message = f"Limpei {deleted_count} mensagem(ns) neste chat."
        if deleted_count < amount:
            message += f" Solicitadas: {amount}."
        await self._send_success(ctx, message)

    async def _delete_command_message(self, ctx: commands.Context) -> None:
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            self.logger.debug("Failed to delete clear command message", exc_info=True)

    async def _send_error(self, ctx: commands.Context, message: str) -> None:
        if ctx.interaction is not None:
            await ctx.interaction.followup.send(embed=error_embed(message), ephemeral=True)
            return
        await ctx.reply(embed=error_embed(message))

    async def _send_success(self, ctx: commands.Context, message: str) -> None:
        if ctx.interaction is not None:
            await ctx.interaction.followup.send(embed=success_embed(message), ephemeral=True)
            return

        confirmation = await ctx.channel.send(embed=success_embed(message))
        try:
            await confirmation.delete(delay=6)
        except discord.HTTPException:
            self.logger.debug("Failed to delete clear confirmation message", exc_info=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ClearCommands(bot))
