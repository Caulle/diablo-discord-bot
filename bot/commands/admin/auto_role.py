from __future__ import annotations

import discord
from discord.ext import commands

from bot.utils.messages import error_embed, success_embed


class AutoRoleCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.hybrid_command(name="autorole", description="Define ou remove o cargo automatico para novos membros.")
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    async def auto_role(
        self,
        ctx: commands.Context,
        role: discord.Role | None = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        await self.bot.ensure_guild_settings(ctx.guild.id)
        if role is None:
            await self.bot.guild_settings_repository.update_auto_role(ctx.guild.id, None)
            await ctx.reply(embed=success_embed("Cargo automatico para novos membros removido."))
            return

        if role.is_default():
            await ctx.reply(embed=error_embed("Nao e possivel configurar o cargo @everyone como cargo automatico."))
            return

        bot_member = ctx.guild.me
        if bot_member is None:
            await ctx.reply(embed=error_embed("Nao consegui validar meu cargo no servidor."))
            return

        if role >= bot_member.top_role:
            await ctx.reply(
                embed=error_embed(
                    "Nao consigo atribuir esse cargo porque ele esta acima ou no mesmo nivel do meu cargo."
                )
            )
            return

        if not bot_member.guild_permissions.manage_roles:
            await ctx.reply(embed=error_embed("Eu preciso da permissao Gerenciar Cargos para aplicar cargo automatico."))
            return

        settings = await self.bot.guild_settings_repository.update_auto_role(ctx.guild.id, role.id)
        await ctx.reply(
            embed=success_embed(
                f"Novos membros receberao automaticamente o cargo <@&{settings.auto_role_id}>."
            )
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AutoRoleCommands(bot))
