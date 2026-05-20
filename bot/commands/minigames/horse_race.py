from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands

from bot.repositories.economy_repository import EconomyRepository
from bot.repositories.horse_race_repository import HorseRaceRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.minigames.horse_race_service import (
    HorseRaceCooldownError,
    HorseRaceService,
    InvalidBetError,
    InvalidHorseError,
)
from bot.utils.messages import error_embed


class HorseRaceCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        economy_service = EconomyService(EconomyRepository(bot.database))
        self.economy_service = economy_service
        self.race_service = HorseRaceService(
            repository=HorseRaceRepository(bot.database),
            economy_service=economy_service,
        )

    @commands.hybrid_command(name="corrida", description="Aposte em uma corrida de cavalos.")
    @commands.guild_only()
    async def race(
        self,
        ctx: commands.Context,
        cavalo: str,
        quantia: int,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            state = await self.race_service.prepare_race(
                guild_id=ctx.guild.id,
                user_id=ctx.author.id,
                horse_key=cavalo,
                bet_amount=quantia,
            )
        except HorseRaceCooldownError as exc:
            await ctx.reply(embed=error_embed(f"Voce ja apostou em uma corrida. Tente novamente <t:{exc.retry_at}:R>."))
            return
        except InvalidHorseError as exc:
            await ctx.reply(
                embed=error_embed(f"{exc}\n\nCavalos disponiveis:\n{self.race_service.format_horses()}")
            )
            return
        except InvalidBetError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return
        except ValueError:
            await ctx.reply(embed=error_embed("Saldo insuficiente para essa aposta."))
            return

        embed = self._build_race_embed(
            state=state,
            title="Corrida de cavalos",
            description=(
                f"Aposta: `{self.economy_service.format_money(quantia)}`\n"
                "A corrida começou."
            ),
            color=discord.Color.orange(),
        )
        race_message = await ctx.reply(embed=embed)

        edit_failures = 0
        while not self.race_service.has_finished(state):
            await asyncio.sleep(0.9)
            state = self.race_service.advance(state)
            if edit_failures >= 2:
                continue

            try:
                await race_message.edit(
                    embed=self._build_race_embed(
                        state=state,
                        title="Corrida de cavalos",
                        description="Os cavalos estao avancando para a chegada.",
                        color=discord.Color.orange(),
                    )
                )
            except discord.HTTPException:
                edit_failures += 1
                self.logger.warning(
                    "Failed to update horse race animation message in guild %s",
                    ctx.guild.id,
                    exc_info=True,
                )

        result = await self.race_service.finish_race(
            guild_id=ctx.guild.id,
            user_id=ctx.author.id,
            state=state,
        )
        if result.won:
            description = (
                f"{result.winner.marker} **{result.winner.name}** venceu!\n"
                f"Voce ganhou `{self.economy_service.format_money(result.payout)}`."
            )
            color = discord.Color.green()
        else:
            description = (
                f"{result.winner.marker} **{result.winner.name}** venceu.\n"
                f"Sua aposta em **{result.chosen_horse.name}** perdeu `{self.economy_service.format_money(result.bet_amount)}`."
            )
            color = discord.Color.red()

        final_embed = self._build_race_embed(
            state=state,
            title="Corrida finalizada",
            description=description,
            color=color,
        )
        try:
            await race_message.edit(embed=final_embed)
        except discord.HTTPException:
            self.logger.warning(
                "Failed to edit final horse race message in guild %s; sending fallback response",
                ctx.guild.id,
                exc_info=True,
            )
            await ctx.reply(embed=final_embed)

    def _build_race_embed(
        self,
        *,
        state,
        title: str,
        description: str,
        color: discord.Color,
    ) -> discord.Embed:
        embed = discord.Embed(
            title=title,
            description=description,
            color=color,
        )
        embed.add_field(
            name="Pista",
            value=f"```text\n{self.race_service.render_track(state)}\n```",
            inline=False,
        )
        embed.set_footer(text="Cooldown: 30 minutos. Se vencer, recebe o dobro da aposta.")
        return embed


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(HorseRaceCommands(bot))
