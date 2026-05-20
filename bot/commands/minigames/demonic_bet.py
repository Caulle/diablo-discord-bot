from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands

from bot.repositories.demonic_bet_repository import DemonicBetRepository
from bot.repositories.economy_repository import EconomyRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.minigames.demonic_bet_service import (
    DemonicBetCooldownError,
    DemonicBetResult,
    DemonicBetService,
    DemonicBetSlip,
    InvalidDemonicBetError,
    RouletteOutcome,
)
from bot.utils.messages import error_embed


class DemonicBetOptionButton(discord.ui.Button["DemonicBetPickView"]):
    def __init__(self, option_key: str, label: str) -> None:
        self.option_key = option_key
        super().__init__(label=label[:80], style=discord.ButtonStyle.primary)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui processar essa aposta agora."),
                ephemeral=True,
            )
            return

        await view.pick_option(interaction, self.option_key)


class DemonicRouletteButton(discord.ui.Button["DemonicRouletteView"]):
    def __init__(self) -> None:
        super().__init__(label="Girar roleta", style=discord.ButtonStyle.danger)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui girar a roleta agora."),
                ephemeral=True,
            )
            return

        await view.spin(interaction)


class DemonicBetPickView(discord.ui.View):
    def __init__(
        self,
        *,
        owner_id: int,
        guild_id: int,
        amount: int,
        slip: DemonicBetSlip,
        service: DemonicBetService,
        economy_service: EconomyService,
    ) -> None:
        super().__init__(timeout=180)
        self.owner_id = owner_id
        self.guild_id = guild_id
        self.amount = amount
        self.slip = slip
        self.service = service
        self.economy_service = economy_service
        self.message: discord.Message | None = None
        self._resolved = False
        self._lock = asyncio.Lock()

        for option in slip.options:
            self.add_item(DemonicBetOptionButton(option.key, option.label))

    async def pick_option(self, interaction: discord.Interaction, option_key: str) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Apenas quem abriu esta aposta pode escolher o palpite."),
                ephemeral=True,
            )
            return

        async with self._lock:
            if self._resolved:
                await interaction.response.send_message(
                    embed=error_embed("Essa aposta ja foi resolvida."),
                    ephemeral=True,
                )
                return

            try:
                selected_option = self.service.get_option(self.slip, option_key)
                await self.service.place_stake(
                    guild_id=self.guild_id,
                    user_id=self.owner_id,
                    amount=self.amount,
                    description=f"Entrada na Betdemoniaca: {self.slip.event} - {selected_option.label}.",
                )
            except InvalidDemonicBetError as exc:
                await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
                return
            except ValueError:
                await interaction.response.send_message(
                    embed=error_embed("Saldo insuficiente para manter essa aposta."),
                    ephemeral=True,
                )
                return

            self._resolved = True
            won_prediction = selected_option.key == self.slip.correct_option_key
            roulette_view = DemonicRouletteView(
                owner_id=self.owner_id,
                guild_id=self.guild_id,
                amount=self.amount,
                slip=self.slip,
                selected_option_key=option_key,
                won_prediction=won_prediction,
                service=self.service,
                economy_service=self.economy_service,
            )
            for item in self.children:
                item.disabled = True

            embed = build_roulette_ready_embed(
                slip=self.slip,
                selected_option_key=option_key,
                amount=self.amount,
                won_prediction=won_prediction,
                economy_service=self.economy_service,
            )
            await interaction.response.edit_message(embed=embed, view=roulette_view)
            roulette_view.message = interaction.message

    async def on_timeout(self) -> None:
        if self._resolved or self.message is None:
            return

        for item in self.children:
            item.disabled = True

        embed = build_expired_embed(
            title="Betdemoniaca expirada",
            description="Voce nao escolheu nenhum palpite a tempo. Nenhuma moeda foi movimentada.",
        )
        try:
            await self.message.edit(embed=embed, view=self)
        except discord.HTTPException:
            return


class DemonicRouletteView(discord.ui.View):
    def __init__(
        self,
        *,
        owner_id: int,
        guild_id: int,
        amount: int,
        slip: DemonicBetSlip,
        selected_option_key: str,
        won_prediction: bool,
        service: DemonicBetService,
        economy_service: EconomyService,
    ) -> None:
        super().__init__(timeout=60)
        self.owner_id = owner_id
        self.guild_id = guild_id
        self.amount = amount
        self.slip = slip
        self.selected_option_key = selected_option_key
        self.won_prediction = won_prediction
        self.service = service
        self.economy_service = economy_service
        self.message: discord.Message | None = None
        self._resolved = False
        self._lock = asyncio.Lock()
        self.add_item(DemonicRouletteButton())

    async def spin(self, interaction: discord.Interaction | None = None) -> None:
        if interaction is not None and interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Apenas quem abriu esta aposta pode girar a roleta."),
                ephemeral=True,
            )
            return

        async with self._lock:
            if self._resolved:
                if interaction is not None:
                    await interaction.response.send_message(
                        embed=error_embed("Essa roleta ja foi girada."),
                        ephemeral=True,
                    )
                return

            self._resolved = True
            for item in self.children:
                item.disabled = True

            result = await self.service.settle_staked_bet(
                guild_id=self.guild_id,
                user_id=self.owner_id,
                slip=self.slip,
                selected_option_key=self.selected_option_key,
                amount=self.amount,
            )
            embed = build_result_embed(result, self.economy_service)

            if interaction is not None:
                await interaction.response.edit_message(embed=embed, view=self)
                return

            if self.message is not None:
                try:
                    await self.message.edit(embed=embed, view=self)
                except discord.HTTPException:
                    logging.getLogger(self.__class__.__name__).warning(
                        "Failed to auto-spin demonic roulette message",
                        exc_info=True,
                    )

    async def on_timeout(self) -> None:
        await self.spin(None)


class DemonicBetCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        economy_service = EconomyService(EconomyRepository(bot.database))
        self.economy_service = economy_service
        self.bet_service = DemonicBetService(
            repository=DemonicBetRepository(bot.database),
            economy_service=economy_service,
        )

    @commands.hybrid_command(
        name="betdemoniaca",
        description="Abre uma aposta ficticia com roleta abencoada ou demoniaca.",
    )
    @commands.guild_only()
    async def demonic_bet(self, ctx: commands.Context, valor: int) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            slip = await self.bet_service.create_slip(ctx.guild.id, ctx.author.id, valor)
        except InvalidDemonicBetError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return
        except DemonicBetCooldownError as exc:
            await ctx.reply(
                embed=error_embed(
                    f"Voce ja usou a Betdemoniaca. Tente novamente <t:{exc.retry_at}:R>."
                )
            )
            return
        except ValueError:
            await ctx.reply(embed=error_embed("Saldo insuficiente para essa aposta."))
            return

        view = DemonicBetPickView(
            owner_id=ctx.author.id,
            guild_id=ctx.guild.id,
            amount=valor,
            slip=slip,
            service=self.bet_service,
            economy_service=self.economy_service,
        )
        sent_message = await ctx.reply(
            embed=build_bet_embed(
                slip=slip,
                amount=valor,
                economy_service=self.economy_service,
            ),
            view=view,
        )
        view.message = sent_message


def build_bet_embed(
    *,
    slip: DemonicBetSlip,
    amount: int,
    economy_service: EconomyService,
) -> discord.Embed:
    embed = discord.Embed(
        title="Betdemoniaca",
        description=(
            "Uma aposta esportiva ficticia apareceu. Escolha um palpite para abrir sua roleta.\n"
            f"Valor em risco: `{economy_service.format_money(amount)}`"
        ),
        color=discord.Color.dark_red(),
    )
    embed.add_field(name="Esporte", value=slip.sport, inline=True)
    embed.add_field(name="Evento", value=slip.event, inline=False)
    embed.add_field(name="Mercado", value=slip.market, inline=False)
    embed.add_field(
        name="Opcoes",
        value="\n".join(f"`{option.key}` - {option.label}" for option in slip.options),
        inline=False,
    )
    embed.set_footer(text="Aposte com os botoes. Se acertar: Roleta Abencoada. Se errar: Roleta Demoniaca.")
    return embed


def build_roulette_ready_embed(
    *,
    slip: DemonicBetSlip,
    selected_option_key: str,
    amount: int,
    won_prediction: bool,
    economy_service: EconomyService,
) -> discord.Embed:
    selected_option = DemonicBetService.get_option(slip, selected_option_key)
    roulette_name = "Roleta Abencoada" if won_prediction else "Roleta Demoniaca"
    roulette_options = (
        DemonicBetService.BLESSED_ROULETTE
        if won_prediction
        else DemonicBetService.DEMONIC_ROULETTE
    )
    embed = discord.Embed(
        title=f"{roulette_name} liberada",
        description=(
            f"Seu palpite: **{selected_option.label}**\n"
            f"Resultado correto: **{slip.correct_option.label}**\n"
            f"Valor base: `{economy_service.format_money(amount)}`\n\n"
            "Clique em **Girar roleta**. Se ninguem apertar em 1 minuto, eu giro automaticamente."
        ),
        color=discord.Color.gold() if won_prediction else discord.Color.dark_red(),
    )
    embed.add_field(
        name="Possibilidades",
        value=format_roulette_options(roulette_options),
        inline=False,
    )
    return embed


def build_result_embed(result: DemonicBetResult, economy_service: EconomyService) -> discord.Embed:
    embed = discord.Embed(
        title="Roleta Abencoada" if result.won_prediction else "Roleta Demoniaca",
        color=discord.Color.green() if result.won_prediction else discord.Color.red(),
    )
    if result.won_prediction:
        embed.description = (
            f"Voce acertou o palpite em **{result.slip.event}**.\n"
            f"A roleta caiu em **{result.roulette_outcome.label}**.\n"
            f"Premio recebido: `{economy_service.format_money(result.payout)}`."
        )
    else:
        extra = ""
        if result.additional_loss > 0:
            extra = f"\nPerda adicional aplicada: `{economy_service.format_money(result.additional_loss)}`."
        embed.description = (
            f"Voce errou o palpite em **{result.slip.event}**.\n"
            f"O correto era **{result.slip.correct_option.label}**.\n"
            f"A roleta caiu em **{result.roulette_outcome.label}**.\n"
            f"Perda total: `{economy_service.format_money(result.total_loss)}`.{extra}"
        )
    embed.add_field(
        name="Roleta",
        value=format_roulette_options(
            DemonicBetService.BLESSED_ROULETTE
            if result.won_prediction
            else DemonicBetService.DEMONIC_ROULETTE,
            selected=result.roulette_outcome,
        ),
        inline=False,
    )
    embed.add_field(
        name="Saldo atual",
        value=economy_service.format_money(result.balance_after),
        inline=False,
    )
    return embed


def build_expired_embed(*, title: str, description: str) -> discord.Embed:
    return discord.Embed(
        title=title,
        description=description,
        color=discord.Color.dark_grey(),
    )


def format_roulette_options(
    outcomes: tuple[RouletteOutcome, ...],
    selected: RouletteOutcome | None = None,
) -> str:
    lines = []
    for outcome in outcomes:
        prefix = ">" if selected is not None and outcome == selected else "-"
        lines.append(f"{prefix} `{outcome.label}`")
    return "\n".join(lines)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(DemonicBetCommands(bot))
