from __future__ import annotations

import discord
from discord.ext import commands

from bot.models.pokemon_capture import PokemonCapture
from bot.repositories.economy_repository import EconomyRepository
from bot.repositories.pokemon_battle_repository import PokemonBattleRepository
from bot.repositories.pokemon_repository import PokemonRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.pokemon.battle_data_service import PokemonBattleDataService
from bot.services.pokemon.battle_shop_service import PokemonShopError, PokemonShopService
from bot.services.pokemon.pokemon_economy_service import PokemonEconomyService
from bot.utils.messages import error_embed, success_embed


class PokemonShopCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.repository = PokemonRepository(bot.database)
        self.data_service = PokemonBattleDataService()
        self.shop_service = PokemonShopService(
            repository=PokemonBattleRepository(bot.database),
            pokemon_repository=self.repository,
            economy_service=EconomyService(EconomyRepository(bot.database)),
            data_service=self.data_service,
        )

    @commands.hybrid_command(name="pokeloja", aliases=["pokeshop"], description="Abre a loja de itens e ataques Pokemon.")
    @commands.guild_only()
    async def pokemon_shop(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        embed = discord.Embed(
            title="Loja Pokemon",
            description=(
                "Compre itens de batalha ou TMs usando moedas ou Pokecoin.\n"
                "Em Pokecoin, todos os precos custam o dobro do valor em moedas. "
                f"O simbolo usado sera {PokemonEconomyService.POKEDOLLAR_SYMBOL}.\n"
                "\n"
                "Para ataques, primeiro escolha um Pokemon: a loja mostra apenas golpes que ele pode aprender nos jogos."
            ),
            color=discord.Color.green(),
        )
        embed.add_field(name="Itens", value="Pocoes consumiveis para usar durante batalhas.", inline=False)
        embed.add_field(name="Ataques", value="TMs desbloqueadas por Pokemon capturado.", inline=False)
        await ctx.reply(embed=embed, view=PokemonShopHomeView(self, ctx.author.id))

    async def open_items(self, interaction: discord.Interaction, *, currency: str = "coins") -> None:
        embed = discord.Embed(
            title="Itens de batalha",
            description=(
                "Escolha um item para comprar. Cada compra adiciona 1 unidade ao seu inventario.\n"
                f"Moeda selecionada: **{self._currency_label(currency)}**."
            ),
            color=discord.Color.gold(),
        )
        for item in self.shop_service.list_items():
            price = self._format_shop_price(item.price, currency)
            embed.add_field(
                name=f"{item.name} - {price}",
                value=item.description,
                inline=False,
            )
        await interaction.response.send_message(
            embed=embed,
            view=PokemonShopItemBuyView(self, currency=currency),
            ephemeral=True,
        )

    async def open_pokemon_selector(
        self,
        interaction: discord.Interaction,
        *,
        page: int = 0,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Este recurso so funciona em servidor.", ephemeral=True)
            return

        captures = await self.repository.list_user_captures(interaction.guild.id, interaction.user.id)
        if not captures:
            await interaction.response.send_message(
                embed=error_embed("Voce ainda nao tem Pokemon capturados para comprar ataques."),
                ephemeral=True,
            )
            return

        view = PokemonShopPokemonSelectView(self, captures, page=page)
        await interaction.response.send_message(
            "Escolha o Pokemon que vai aprender uma TM:",
            view=view,
            ephemeral=True,
        )

    async def open_inventory(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Este recurso so funciona em servidor.", ephemeral=True)
            return

        items, moves = await self.shop_service.list_inventory(interaction.guild.id, interaction.user.id)
        dollar_account = await self.repository.ensure_pokedollar_account(interaction.user.id)
        species_dust = await self.repository.list_species_dust(interaction.user.id, limit=10)
        captures = await self.repository.list_user_captures(interaction.guild.id, interaction.user.id)
        capture_names = {capture.id: capture.pokemon_name for capture in captures}
        embed = discord.Embed(title="Inventario Pokemon", color=discord.Color.blurple())
        embed.add_field(
            name="Pokecoin",
            value=PokemonEconomyService.format_pokedollars(dollar_account.balance),
            inline=False,
        )
        if species_dust:
            embed.add_field(
                name="Dust especifico",
                value="\n".join(
                    f"**{dust.pokemon_name}**: {dust.amount} dust"
                    for dust in species_dust
                ),
                inline=False,
            )
        else:
            embed.add_field(name="Dust especifico", value="Nenhum dust especifico ainda.", inline=False)
        if items:
            embed.add_field(
                name="Itens",
                value="\n".join(
                    f"**{item.item_key.replace('-', ' ').title()}** x{item.quantity}"
                    for item in items
                ),
                inline=False,
            )
        else:
            embed.add_field(name="Itens", value="Nenhum item comprado ainda.", inline=False)

        if moves:
            embed.add_field(
                name="TMs aprendidas",
                value="\n".join(
                    f"**{capture_names.get(move.capture_id, f'ID {move.capture_id}')}**: "
                    f"{move.move_name.replace('-', ' ').title()}"
                    for move in moves[:20]
                ),
                inline=False,
            )
        else:
            embed.add_field(name="TMs aprendidas", value="Nenhum ataque comprado ainda.", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def buy_item(self, interaction: discord.Interaction, item_key: str, *, currency: str) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Este recurso so funciona em servidor.", ephemeral=True)
            return
        try:
            item = await self.shop_service.buy_item(
                interaction.guild.id,
                interaction.user.id,
                item_key,
                currency=currency,
            )
        except PokemonShopError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return

        await interaction.response.send_message(
            embed=success_embed(
                f"Voce comprou **{item.name}** por `{self._format_shop_price(item.price, currency)}`."
            ),
            ephemeral=True,
        )

    async def open_move_shop(
        self,
        interaction: discord.Interaction,
        capture_id: int,
        *,
        page: int = 0,
        currency: str = "coins",
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Este recurso so funciona em servidor.", ephemeral=True)
            return

        captures = await self.repository.list_user_captures(interaction.guild.id, interaction.user.id)
        capture = next((candidate for candidate in captures if candidate.id == capture_id), None)
        if capture is None:
            await interaction.response.send_message(
                embed=error_embed("Nao encontrei esse Pokemon na sua colecao."),
                ephemeral=True,
            )
            return

        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True, thinking=True)

        moves = await self.shop_service.list_learnable_moves_for_capture(capture)
        owned_moves = await self.shop_service.repository.get_unlocked_move_names_for_capture(
            interaction.guild.id,
            interaction.user.id,
            capture.id,
        )
        view = PokemonShopMoveBuyView(self, capture, moves, owned_moves, page=page, currency=currency)
        embed = self._build_move_shop_embed(capture, moves, owned_moves, view.page, view.total_pages, currency)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    async def buy_move(
        self,
        interaction: discord.Interaction,
        capture_id: int,
        move_key: str,
        currency: str,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Este recurso so funciona em servidor.", ephemeral=True)
            return

        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True, thinking=True)

        captures = await self.repository.list_user_captures(interaction.guild.id, interaction.user.id)
        capture = next((candidate for candidate in captures if candidate.id == capture_id), None)
        if capture is None:
            await interaction.followup.send(embed=error_embed("Nao encontrei esse Pokemon na sua colecao."), ephemeral=True)
            return

        try:
            move = await self.shop_service.buy_move(
                guild_id=interaction.guild.id,
                user_id=interaction.user.id,
                capture=capture,
                move_key=move_key,
                currency=currency,
            )
        except PokemonShopError as exc:
            await interaction.followup.send(embed=error_embed(str(exc)), ephemeral=True)
            return

        await interaction.followup.send(
            embed=success_embed(
                f"**{capture.pokemon_name}** aprendeu **{move.name}** por "
                f"`{self._format_shop_price(move.price, currency)}`."
            ),
            ephemeral=True,
        )

    def _build_move_shop_embed(
        self,
        capture: PokemonCapture,
        moves,
        owned_moves: set[str],
        page: int,
        total_pages: int,
        currency: str,
    ) -> discord.Embed:
        embed = discord.Embed(
            title=f"TMs para {capture.pokemon_name}",
            description=(
                "A lista abaixo vem dos ataques que esse Pokemon pode aprender nos jogos.\n"
                f"Moeda selecionada: **{self._currency_label(currency)}**.\n"
                f"Pagina {page + 1}/{total_pages}."
            ),
            color=discord.Color.green(),
        )
        if not moves:
            embed.description = "Nao encontrei ataques compraveis para esse Pokemon agora."
            return embed

        start = page * PokemonShopMoveBuyView.PAGE_SIZE
        page_moves = moves[start : start + PokemonShopMoveBuyView.PAGE_SIZE]
        for move in page_moves:
            move_key = self.shop_service.normalize_key(move.name)
            owned_label = " | Comprado" if move_key in owned_moves else ""
            embed.add_field(
                name=f"{move.name}{owned_label}",
                value=(
                    f"{move.type_name} | {move.damage_class} | poder {move.power or 0}\n"
                    f"Preco: `{self._format_shop_price(self.shop_service.price_for_move(move.power or 0), currency)}`"
                ),
                inline=False,
            )
        return embed

    @staticmethod
    def _currency_label(currency: str) -> str:
        if currency == "pokedollar":
            return f"Pokecoin ({PokemonEconomyService.POKEDOLLAR_SYMBOL})"
        return "Moedas"

    @staticmethod
    def _format_shop_price(coin_price: int, currency: str) -> str:
        if currency == "pokedollar":
            return PokemonEconomyService.format_pokedollars(
                PokemonEconomyService.pokedollar_shop_price(coin_price)
            )
        return EconomyService.format_money(coin_price)


class PokemonShopHomeView(discord.ui.View):
    def __init__(self, controller: PokemonShopCommands, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Apenas quem abriu a loja pode usar esses botoes.", ephemeral=True)
        return False

    @discord.ui.button(label="Itens", style=discord.ButtonStyle.primary)
    async def items(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.controller.open_items(interaction)

    @discord.ui.button(label="Ataques", style=discord.ButtonStyle.success)
    async def moves(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.controller.open_pokemon_selector(interaction)

    @discord.ui.button(label="Inventario", style=discord.ButtonStyle.secondary)
    async def inventory(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.controller.open_inventory(interaction)


class PokemonShopItemBuyView(discord.ui.View):
    def __init__(self, controller: PokemonShopCommands, *, currency: str) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.currency = currency
        options = [
            discord.SelectOption(
                label=item.name,
                value=item.key,
                description=f"{controller._format_shop_price(item.price, currency)} | {item.description}"[:100],
            )
            for item in controller.shop_service.list_items()
        ]
        self.add_item(PokemonShopItemBuySelect(controller, options, currency=currency))
        self.add_item(PokemonShopCurrencyToggleButton(controller, currency=currency, target="items", row=1))


class PokemonShopItemBuySelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonShopCommands,
        options: list[discord.SelectOption],
        *,
        currency: str,
    ) -> None:
        self.controller = controller
        self.currency = currency
        super().__init__(placeholder="Escolha um item para comprar", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.buy_item(interaction, self.values[0], currency=self.currency)


class PokemonShopCurrencyToggleButton(discord.ui.Button):
    def __init__(
        self,
        controller: PokemonShopCommands,
        *,
        currency: str,
        target: str,
        row: int,
    ) -> None:
        self.controller = controller
        self.currency = currency
        self.target = target
        next_currency = "pokedollar" if currency == "coins" else "coins"
        label = "Usar Pokecoin" if next_currency == "pokedollar" else "Usar moedas"
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=row)

    async def callback(self, interaction: discord.Interaction) -> None:
        next_currency = "pokedollar" if self.currency == "coins" else "coins"
        if self.target == "items":
            embed = discord.Embed(
                title="Itens de batalha",
                description=(
                    "Escolha um item para comprar. Cada compra adiciona 1 unidade ao seu inventario.\n"
                    f"Moeda selecionada: **{self.controller._currency_label(next_currency)}**."
                ),
                color=discord.Color.gold(),
            )
            for item in self.controller.shop_service.list_items():
                embed.add_field(
                    name=f"{item.name} - {self.controller._format_shop_price(item.price, next_currency)}",
                    value=item.description,
                    inline=False,
                )
            await interaction.response.edit_message(
                embed=embed,
                view=PokemonShopItemBuyView(self.controller, currency=next_currency),
            )


class PokemonShopPokemonSelectView(discord.ui.View):
    PAGE_SIZE = 24

    def __init__(
        self,
        controller: PokemonShopCommands,
        captures: list[PokemonCapture],
        *,
        page: int = 0,
        currency: str = "coins",
    ) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.captures = captures
        self.currency = currency
        self.total_pages = max(1, (len(captures) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page = min(max(0, page), self.total_pages - 1)
        start = self.page * self.PAGE_SIZE
        page_captures = captures[start : start + self.PAGE_SIZE]
        options = [
            discord.SelectOption(
                label=capture.pokemon_name[:100],
                value=str(capture.id),
                description=f"ID {capture.id}",
            )
            for capture in page_captures
        ]
        self.add_item(PokemonShopPokemonSelect(controller, options, currency=currency))
        if self.total_pages > 1:
            self.add_item(
                PokemonShopPokemonPageButton(
                    controller,
                    captures,
                    page=self.page - 1,
                    disabled=self.page == 0,
                    currency=currency,
                )
            )
            self.add_item(
                PokemonShopPokemonPageButton(
                    controller,
                    captures,
                    page=self.page + 1,
                    disabled=self.page >= self.total_pages - 1,
                    next_page=True,
                    currency=currency,
                )
            )
        self.add_item(PokemonShopPokemonCurrencyToggleButton(controller, captures, currency=currency, row=2))


class PokemonShopPokemonSelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonShopCommands,
        options: list[discord.SelectOption],
        *,
        currency: str,
    ) -> None:
        self.controller = controller
        self.currency = currency
        super().__init__(placeholder="Escolha o Pokemon", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.open_move_shop(interaction, int(self.values[0]), currency=self.currency)


class PokemonShopPokemonPageButton(discord.ui.Button):
    def __init__(
        self,
        controller: PokemonShopCommands,
        captures: list[PokemonCapture],
        *,
        page: int,
        disabled: bool,
        currency: str,
        next_page: bool = False,
    ) -> None:
        self.controller = controller
        self.captures = captures
        self.page = page
        self.currency = currency
        super().__init__(
            label="Proxima" if next_page else "Anterior",
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            view=PokemonShopPokemonSelectView(
                self.controller,
                self.captures,
                page=self.page,
                currency=self.currency,
            )
        )


class PokemonShopPokemonCurrencyToggleButton(discord.ui.Button):
    def __init__(
        self,
        controller: PokemonShopCommands,
        captures: list[PokemonCapture],
        *,
        currency: str,
        row: int,
    ) -> None:
        self.controller = controller
        self.captures = captures
        self.currency = currency
        next_currency = "pokedollar" if currency == "coins" else "coins"
        label = "Comprar TMs com Pokecoin" if next_currency == "pokedollar" else "Comprar TMs com moedas"
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=row)

    async def callback(self, interaction: discord.Interaction) -> None:
        next_currency = "pokedollar" if self.currency == "coins" else "coins"
        await interaction.response.edit_message(
            content=f"Escolha o Pokemon que vai aprender uma TM usando {self.controller._currency_label(next_currency)}:",
            view=PokemonShopPokemonSelectView(
                self.controller,
                self.captures,
                currency=next_currency,
            ),
        )


class PokemonShopMoveBuyView(discord.ui.View):
    PAGE_SIZE = 24

    def __init__(
        self,
        controller: PokemonShopCommands,
        capture: PokemonCapture,
        moves,
        owned_moves: set[str],
        *,
        page: int = 0,
        currency: str = "coins",
    ) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.capture = capture
        self.moves = moves
        self.owned_moves = owned_moves
        self.currency = currency
        self.total_pages = max(1, (len(moves) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page = min(max(0, page), self.total_pages - 1)
        start = self.page * self.PAGE_SIZE
        page_moves = moves[start : start + self.PAGE_SIZE]
        options = [
            discord.SelectOption(
                label=move.name[:100],
                value=controller.shop_service.normalize_key(move.name),
                description=(
                    f"{move.type_name} | poder {move.power or 0} | "
                    f"{controller._format_shop_price(controller.shop_service.price_for_move(move.power or 0), currency)}"
                )[:100],
                default=controller.shop_service.normalize_key(move.name) in owned_moves,
            )
            for move in page_moves
            if controller.shop_service.normalize_key(move.name) not in owned_moves
        ]
        if options:
            self.add_item(PokemonShopMoveBuySelect(controller, capture.id, options, currency=currency))
        if self.total_pages > 1:
            self.add_item(
                PokemonShopMovePageButton(
                    controller,
                    capture,
                    moves,
                    owned_moves,
                    page=self.page - 1,
                    disabled=self.page == 0,
                    currency=currency,
                )
            )
            self.add_item(
                PokemonShopMovePageButton(
                    controller,
                    capture,
                    moves,
                    owned_moves,
                    page=self.page + 1,
                    disabled=self.page >= self.total_pages - 1,
                    next_page=True,
                    currency=currency,
                )
            )
        self.add_item(PokemonShopMoveCurrencyToggleButton(controller, capture, moves, owned_moves, currency=currency, row=2))


class PokemonShopMoveBuySelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonShopCommands,
        capture_id: int,
        options: list[discord.SelectOption],
        *,
        currency: str,
    ) -> None:
        self.controller = controller
        self.capture_id = capture_id
        self.currency = currency
        super().__init__(placeholder="Escolha uma TM para comprar", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.buy_move(interaction, self.capture_id, self.values[0], self.currency)


class PokemonShopMovePageButton(discord.ui.Button):
    def __init__(
        self,
        controller: PokemonShopCommands,
        capture: PokemonCapture,
        moves,
        owned_moves: set[str],
        *,
        page: int,
        disabled: bool,
        currency: str,
        next_page: bool = False,
    ) -> None:
        self.controller = controller
        self.capture = capture
        self.moves = moves
        self.owned_moves = owned_moves
        self.page = page
        self.currency = currency
        super().__init__(
            label="Proxima" if next_page else "Anterior",
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = PokemonShopMoveBuyView(
            self.controller,
            self.capture,
            self.moves,
            self.owned_moves,
            page=self.page,
            currency=self.currency,
        )
        embed = self.controller._build_move_shop_embed(
            self.capture,
            self.moves,
            self.owned_moves,
            view.page,
            view.total_pages,
            self.currency,
        )
        await interaction.response.edit_message(embed=embed, view=view)


class PokemonShopMoveCurrencyToggleButton(discord.ui.Button):
    def __init__(
        self,
        controller: PokemonShopCommands,
        capture: PokemonCapture,
        moves,
        owned_moves: set[str],
        *,
        currency: str,
        row: int,
    ) -> None:
        self.controller = controller
        self.capture = capture
        self.moves = moves
        self.owned_moves = owned_moves
        self.currency = currency
        next_currency = "pokedollar" if currency == "coins" else "coins"
        label = "Usar Pokecoin" if next_currency == "pokedollar" else "Usar moedas"
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=row)

    async def callback(self, interaction: discord.Interaction) -> None:
        next_currency = "pokedollar" if self.currency == "coins" else "coins"
        view = PokemonShopMoveBuyView(
            self.controller,
            self.capture,
            self.moves,
            self.owned_moves,
            currency=next_currency,
        )
        embed = self.controller._build_move_shop_embed(
            self.capture,
            self.moves,
            self.owned_moves,
            view.page,
            view.total_pages,
            next_currency,
        )
        await interaction.response.edit_message(embed=embed, view=view)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PokemonShopCommands(bot))
