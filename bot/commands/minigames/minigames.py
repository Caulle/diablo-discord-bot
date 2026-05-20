from __future__ import annotations

import discord
from discord.ext import commands

from bot.utils.messages import error_embed


class MinigameCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.hybrid_command(name="minigames", description="Mostra os mini-games disponiveis no bot.")
    @commands.guild_only()
    async def minigames(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        embed = discord.Embed(
            title="Mini-games",
            description=(
                "Mini-games serao atividades executadas por comando e poderao recompensar "
                "os usuarios com moedas da economia."
            ),
            color=discord.Color.green(),
        )
        embed.add_field(
            name="Pescaria",
            value="`d_pescar` - joga a pescaria e mostra status, peixes disponiveis e loja de pesca.",
            inline=False,
        )
        embed.add_field(
            name="Corrida de cavalos",
            value=(
                "`d_corrida <cavalo> <quantia>` - aposta em um dos 6 cavalos.\n"
                "Cavalos: `azul`, `verde`, `amarelo`, `vermelho`, `branco`, `preto`."
            ),
            inline=False,
        )
        embed.add_field(
            name="Betdemoniaca",
            value=(
                "`d_betdemoniaca <valor>` - abre uma aposta esportiva ficticia com 3 palpites.\n"
                "Se acertar, libera a Roleta Abencoada. Se errar, libera a Roleta Demoniaca."
            ),
            inline=False,
        )
        embed.add_field(
            name="Flappy Demon",
            value=(
                "`d_flappy` - abre uma tela jogavel no navegador inspirada em Flappy Bird.\n"
                "Sem cooldown. Cada obstaculo ultrapassado rende `1 moeda`."
            ),
            inline=False,
        )
        await ctx.reply(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MinigameCommands(bot))
