from __future__ import annotations

import logging

import discord
from discord.ext import commands

from bot.utils.command_channels import CommandChannelRestricted, get_command_channel_id, is_administrator
from bot.utils.messages import error_embed


class CoreEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        self.logger.info(
            "Logged in as %s (%s)",
            self.bot.user,
            self.bot.user.id if self.bot.user else "unknown",
        )
        self.logger.info("Connected to %s guild(s)", len(self.bot.guilds))

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self.bot.ensure_guild_settings(guild.id)
        self.logger.info("Initialized persistence for guild %s (%s)", guild.name, guild.id)

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if hasattr(ctx.command, "on_error"):
            return

        original_error = getattr(error, "original", error)

        if isinstance(original_error, commands.MissingPermissions):
            await ctx.reply(
                embed=error_embed("Voce precisa ser administrador do servidor para usar este comando.")
            )
            return

        if isinstance(original_error, commands.NoPrivateMessage):
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if isinstance(original_error, CommandChannelRestricted):
            await ctx.reply(
                embed=error_embed(
                    f"Use comandos em <#{original_error.channel_id}>. "
                    "Administradores podem usar comandos em qualquer canal."
                )
            )
            return

        if isinstance(original_error, commands.MissingRequiredArgument):
            usage = self._format_command_usage(ctx)
            missing_name = getattr(original_error.param, "name", "argumento")
            await ctx.reply(
                embed=error_embed(
                    f"Faltou informar `{missing_name}`."
                    + (f"\nUso correto: `{usage}`" if usage else "")
                )
            )
            return

        if isinstance(original_error, commands.TooManyArguments):
            usage = self._format_command_usage(ctx)
            await ctx.reply(
                embed=error_embed(
                    "Voce informou argumentos demais."
                    + (f"\nUso correto: `{usage}`" if usage else "")
                )
            )
            return

        if isinstance(original_error, commands.CommandOnCooldown):
            retry_after = max(1, int(original_error.retry_after))
            await ctx.reply(embed=error_embed(f"Aguarde {retry_after}s para usar este comando novamente."))
            return

        if isinstance(original_error, commands.BadArgument):
            usage = self._format_command_usage(ctx)
            await ctx.reply(
                embed=error_embed(
                    "Argumentos invalidos. Verifique os valores informados e tente novamente."
                    + (f"\nUso correto: `{usage}`" if usage else "")
                )
            )
            return

        if isinstance(original_error, commands.CommandNotFound):
            if await self._looks_like_prefixed_command(ctx):
                restricted_channel_id = await self._get_restricted_channel_for_message(ctx)
                if restricted_channel_id is not None:
                    await ctx.reply(
                        embed=error_embed(
                            f"Use comandos em <#{restricted_channel_id}>. "
                            "Administradores podem usar comandos em qualquer canal."
                        )
                    )
                    return
                await ctx.reply(
                    embed=error_embed("Comando inexistente. Verifique a sintaxe e tente novamente.")
                )
            return

        self.logger.exception("Unhandled command error", exc_info=original_error)
        await ctx.reply(
            embed=error_embed("Ocorreu um erro inesperado ao executar este comando.")
        )

    async def _looks_like_prefixed_command(self, ctx: commands.Context) -> bool:
        content = (ctx.message.content or "").strip()
        if not content:
            return False

        prefixes = await self.bot.get_prefix(ctx.message)
        if isinstance(prefixes, str):
            prefixes = [prefixes]

        return any(content.startswith(prefix) for prefix in prefixes if prefix)

    async def _get_restricted_channel_for_message(self, ctx: commands.Context) -> int | None:
        if ctx.guild is None or ctx.channel is None:
            return None

        if is_administrator(ctx.author):
            return None

        configured_channel_id = await get_command_channel_id(self.bot, ctx.guild.id)
        if configured_channel_id is None or ctx.channel.id == configured_channel_id:
            return None
        return configured_channel_id

    @staticmethod
    def _format_command_usage(ctx: commands.Context) -> str | None:
        if ctx.command is None:
            return None

        signature = ctx.command.signature.strip()
        base = f"{ctx.clean_prefix}{ctx.command.qualified_name}"
        return f"{base} {signature}".strip()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CoreEvents(bot))
