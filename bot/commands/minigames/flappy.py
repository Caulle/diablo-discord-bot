from __future__ import annotations

from urllib.parse import quote

import discord
from discord.ext import commands

from bot.utils.game_tokens import create_game_token
from bot.utils.messages import error_embed


class FlappyCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.hybrid_command(name="flappy", description="Abre o Flappy Demon no navegador.")
    @commands.guild_only()
    async def flappy(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        token = create_game_token(
            secret=self.bot.settings.discord_token,
            guild_id=ctx.guild.id,
            user_id=ctx.author.id,
            ttl_seconds=24 * 60 * 60,
        )
        game_url = f"{self.bot.settings.dashboard_public_url}/games/flappy?token={quote(token)}"

        embed = discord.Embed(
            title="Flappy Demon",
            description=(
                "Agora ele abre como uma tela jogavel no navegador.\n"
                "Clique no botao, pule os obstaculos e resgate `1 moeda` por obstaculo ultrapassado."
            ),
            color=discord.Color.red(),
            url=game_url,
        )
        embed.add_field(name="Controle", value="Espaco, clique ou toque na tela para pular.", inline=False)
        embed.add_field(name="Cooldown", value="Sem cooldown.", inline=True)
        embed.add_field(name="Recompensa", value="1 moeda por obstaculo.", inline=True)
        embed.set_footer(text="Link valido por 24 horas e resgatavel uma unica vez.")

        view = discord.ui.View(timeout=300)
        view.add_item(discord.ui.Button(label="Abrir Flappy Demon", style=discord.ButtonStyle.link, url=game_url))

        await ctx.reply(content=f"Jogue aqui: {game_url}", embed=embed, view=view)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(FlappyCommands(bot))
