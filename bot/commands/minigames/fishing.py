from __future__ import annotations

from datetime import UTC, datetime

import discord
from discord.ext import commands

from bot.models.fishing_profile import FishingProfile
from bot.repositories.economy_repository import EconomyRepository
from bot.repositories.fishing_repository import FishingRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.minigames.fishing_service import (
    FishingCooldownError,
    FishingService,
    FishingUpgradeAlreadyOwnedError,
    FishingUpgradeRequirementError,
)
from bot.utils.messages import error_embed, success_embed


class FishingUpgradeButton(discord.ui.Button["FishingShopView"]):
    def __init__(self, *, upgrade_type: str, label: str, cost: int, disabled: bool) -> None:
        self.upgrade_type = upgrade_type
        super().__init__(
            label=f"{label} - {EconomyService.format_money(cost)}",
            style=discord.ButtonStyle.primary,
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui processar essa compra agora."),
                ephemeral=True,
            )
            return

        if interaction.guild is None:
            await interaction.response.send_message(
                embed=error_embed("Essa compra so funciona dentro de um servidor."),
                ephemeral=True,
            )
            return

        if interaction.user.id != view.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Apenas o dono desta tela de pescaria pode comprar melhorias nela."),
                ephemeral=True,
            )
            return

        try:
            if self.upgrade_type == "rod":
                await view.fishing_service.buy_rod_upgrade(interaction.guild.id, view.owner_id)
                message = "Vara de pesca melhorada comprada com sucesso."
            else:
                await view.fishing_service.buy_harpoon(interaction.guild.id, view.owner_id)
                message = "Arpao comprado com sucesso."
        except FishingUpgradeAlreadyOwnedError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        except FishingUpgradeRequirementError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        except ValueError:
            cost = (
                view.fishing_service.ROD_UPGRADE_COST
                if self.upgrade_type == "rod"
                else view.fishing_service.HARPOON_COST
            )
            await interaction.response.send_message(
                embed=error_embed(f"Saldo insuficiente. Esta melhoria custa {view.economy_service.format_money(cost)}."),
                ephemeral=True,
            )
            return

        await view.refresh(interaction)
        await interaction.response.send_message(embed=success_embed(message), ephemeral=True)


class FishingShopView(discord.ui.View):
    def __init__(
        self,
        *,
        owner_id: int,
        fishing_service: FishingService,
        economy_service: EconomyService,
        profile: FishingProfile,
    ) -> None:
        super().__init__(timeout=180)
        self.owner_id = owner_id
        self.fishing_service = fishing_service
        self.economy_service = economy_service
        self.profile = profile
        self.message: discord.Message | None = None
        self._rebuild_buttons()

    def _rebuild_buttons(self) -> None:
        self.clear_items()
        if not self.profile.has_upgraded_rod:
            self.add_item(
                FishingUpgradeButton(
                    upgrade_type="rod",
                    label="Comprar vara melhorada",
                    cost=self.fishing_service.ROD_UPGRADE_COST,
                    disabled=False,
                )
            )
        if self.profile.has_upgraded_rod:
            self.add_item(
                FishingUpgradeButton(
                    upgrade_type="harpoon",
                    label="Comprar arpao",
                    cost=self.fishing_service.HARPOON_COST,
                    disabled=self.profile.has_harpoon,
                )
            )

    async def refresh(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return

        self.profile = await self.fishing_service.get_or_create_profile(interaction.guild.id, self.owner_id)
        account = await self.economy_service.get_or_create_account(interaction.guild.id, self.owner_id)
        self._rebuild_buttons()
        embed = build_fishing_status_embed(
            fishing_service=self.fishing_service,
            economy_service=self.economy_service,
            profile=self.profile,
            balance=account.balance,
        )

        target_message = self.message or interaction.message
        if target_message is not None:
            self.message = target_message
            await target_message.edit(embed=embed, view=self)


class FishingCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        economy_service = EconomyService(EconomyRepository(bot.database))
        self.economy_service = economy_service
        self.fishing_service = FishingService(
            fishing_repository=FishingRepository(bot.database),
            economy_service=economy_service,
        )

    @commands.hybrid_command(name="pescar", description="Joga o mini-game de pescaria.")
    @commands.guild_only()
    async def fish(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            result = await self.fishing_service.fish(ctx.guild.id, ctx.author.id)
        except FishingCooldownError as exc:
            profile = await self.fishing_service.get_or_create_profile(ctx.guild.id, ctx.author.id)
            account = await self.economy_service.get_or_create_account(ctx.guild.id, ctx.author.id)
            embed = build_fishing_status_embed(
                fishing_service=self.fishing_service,
                economy_service=self.economy_service,
                profile=profile,
                balance=account.balance,
            )
            embed.color = discord.Color.orange()
            embed.add_field(
                name="Aviso",
                value=f"Voce ja pescou recentemente. Tente novamente <t:{exc.retry_at}:R>.",
                inline=False,
            )
            view = FishingShopView(
                owner_id=ctx.author.id,
                fishing_service=self.fishing_service,
                economy_service=self.economy_service,
                profile=profile,
            )
            sent_message = await ctx.reply(embed=embed, view=view)
            view.message = sent_message
            return

        profile = await self.fishing_service.get_or_create_profile(ctx.guild.id, ctx.author.id)
        account = await self.economy_service.get_or_create_account(ctx.guild.id, ctx.author.id)
        row_count, column_count = self.fishing_service.get_grid_size(profile)
        embed = discord.Embed(
            title="Pescaria",
            description=f"```text\n{self.fishing_service.format_grid(result.grid)}\n```",
            color=discord.Color.blue(),
        )
        if result.catches:
            embed.add_field(
                name="Capturas",
                value=self.fishing_service.format_catches(result.catches),
                inline=False,
            )
            embed.add_field(
                name="Recompensa",
                value=self.economy_service.format_money(result.total_reward),
                inline=False,
            )
        else:
            embed.add_field(
                name="Resultado",
                value="Nenhuma linha fechou com todos os peixes iguais. Nada foi pescado desta vez.",
                inline=False,
            )
        embed.add_field(name="Proxima pescaria", value=f"<t:{result.next_available_at}:R>", inline=True)
        embed.add_field(name="Saldo", value=self.economy_service.format_money(account.balance), inline=True)
        embed.add_field(name="Grade atual", value=f"{row_count} linhas x {column_count} colunas", inline=True)
        embed.set_footer(text="Cada linha completa com emojis iguais rende o valor daquele peixe.")
        view = FishingShopView(
            owner_id=ctx.author.id,
            fishing_service=self.fishing_service,
            economy_service=self.economy_service,
            profile=profile,
        )
        sent_message = await ctx.reply(embed=embed, view=view)
        view.message = sent_message

    @commands.hybrid_command(name="comprarvara", description="Compra a vara de pesca melhorada.")
    @commands.guild_only()
    async def buy_rod(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            await self.fishing_service.buy_rod_upgrade(ctx.guild.id, ctx.author.id)
        except FishingUpgradeAlreadyOwnedError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return
        except ValueError:
            await ctx.reply(
                embed=error_embed(
                    f"Saldo insuficiente. A vara melhorada custa "
                    f"{self.economy_service.format_money(self.fishing_service.ROD_UPGRADE_COST)}."
                )
            )
            return

        await ctx.reply(embed=success_embed("Vara de pesca melhorada comprada com sucesso."))

    @commands.hybrid_command(name="comprararpao", description="Compra o arpao da pescaria.")
    @commands.guild_only()
    async def buy_harpoon(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            await self.fishing_service.buy_harpoon(ctx.guild.id, ctx.author.id)
        except (FishingUpgradeAlreadyOwnedError, FishingUpgradeRequirementError) as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return
        except ValueError:
            await ctx.reply(
                embed=error_embed(
                    f"Saldo insuficiente. O arpao custa "
                    f"{self.economy_service.format_money(self.fishing_service.HARPOON_COST)}."
                )
            )
            return

        await ctx.reply(embed=success_embed("Arpao comprado com sucesso."))


def build_fishing_status_embed(
    *,
    fishing_service: FishingService,
    economy_service: EconomyService,
    profile: FishingProfile,
    balance: int,
) -> discord.Embed:
    now = int(datetime.now(tz=UTC).timestamp())
    next_available_at = fishing_service.get_next_available_at(profile)
    cooldown_text = "Disponivel agora" if now >= next_available_at else f"Disponivel <t:{next_available_at}:R>"
    row_count, column_count = fishing_service.get_grid_size(profile)
    cooldown_minutes = fishing_service.get_cooldown_seconds(profile) // 60

    embed = discord.Embed(
        title="Pescaria",
        description="Pesque fechando uma linha inteira com o mesmo emoji.",
        color=discord.Color.blue(),
    )
    embed.add_field(name="Cooldown", value=cooldown_text, inline=True)
    embed.add_field(name="Saldo", value=economy_service.format_money(balance), inline=True)
    embed.add_field(name="Grade atual", value=f"{row_count} linhas x {column_count} colunas", inline=True)
    embed.add_field(name="Espera atual", value=f"{cooldown_minutes} minutos", inline=True)
    embed.add_field(
        name="Equipamentos",
        value=(
            f"Vara melhorada: {'sim' if profile.has_upgraded_rod else 'nao'}\n"
            f"Arpao: {'sim' if profile.has_harpoon else 'nao'}"
        ),
        inline=False,
    )
    embed.add_field(
        name="Peixes disponiveis",
        value=format_fish_list(fishing_service.get_available_fish(profile)),
        inline=False,
    )
    embed.add_field(
        name="Loja",
        value=(
            f"Use os botoes abaixo para comprar melhorias.\n"
            f"Vara melhorada: `{economy_service.format_money(fishing_service.ROD_UPGRADE_COST)}` "
            f"- grade 5x3 e espera de 20min\n"
            f"Arpao: `{economy_service.format_money(fishing_service.HARPOON_COST)}` "
            f"- grade 5x4 e espera de 10min"
        ),
        inline=False,
    )
    embed.set_footer(text="Base: grade 3x3 e espera de 15min. O arpao fica disponivel apos comprar a vara melhorada.")
    return embed


def format_fish_list(fish_list) -> str:
    return "\n".join(
        f"{fish.emoji} {fish.name} - `{fish.value} moedas`"
        for fish in fish_list
    )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(FishingCommands(bot))
