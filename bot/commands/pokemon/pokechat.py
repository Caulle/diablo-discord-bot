from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import discord
from discord.ext import commands

from bot.models.pokemon_capture import PokemonCapture
from bot.repositories.economy_repository import EconomyRepository
from bot.repositories.pokemon_repository import PokemonRepository
from bot.repositories.profile_repository import ProfileRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.pokemon.pokedex_service import PokedexService
from bot.services.pokemon.pokemon_economy_service import PokemonEconomyError, PokemonEconomyService
from bot.services.pokemon.spawn_service import PokemonSpawnService
from bot.services.pokemon.trade_service import InvalidTradeOfferError, PokemonTradeService
from bot.services.profile.profile_service import ProfileService
from bot.utils.messages import error_embed, success_embed
from bot.utils.pokemon_icon_emojis import pokemon_sprite_url, resolve_pokemon_icon_emoji


class PokemonCollectionView(discord.ui.View):
    PAGE_SIZE = 20

    def __init__(
        self,
        *,
        guild: discord.Guild,
        requester_id: int,
        target_member: discord.Member,
        captures: list[PokemonCapture],
        profile_service: ProfileService,
        page: int = 0,
    ) -> None:
        super().__init__(timeout=180)
        self.guild = guild
        self.requester_id = requester_id
        self.target_member = target_member
        self.captures = captures
        self.profile_service = profile_service
        self.total_pages = max(1, (len(captures) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page = min(max(0, page), self.total_pages - 1)

        if self.total_pages > 1:
            self.add_item(PokemonCollectionPageButton(delta=-1, disabled=self.page == 0))
            self.add_item(
                PokemonCollectionPageButton(
                    delta=1,
                    disabled=self.page >= self.total_pages - 1,
                )
            )

        self.add_item(PokemonCollectionHighlightButton(disabled=requester_id != target_member.id))

    async def build_embed(self) -> discord.Embed:
        start = self.page * self.PAGE_SIZE
        page_captures = self.captures[start : start + self.PAGE_SIZE]
        lines = []
        for capture in page_captures:
            icon = await resolve_pokemon_icon_emoji(
                guild=self.guild,
                pokemon_id=capture.pokemon_id,
                is_shiny=capture.is_shiny,
            )
            lines.append(self._format_capture_line(capture, icon=icon))

        embed = discord.Embed(
            title=f"Colecao de {self.target_member.display_name}",
            description="\n".join(lines),
            color=discord.Color.green(),
        )
        embed.set_footer(
            text=(
                f"Pagina {self.page + 1}/{self.total_pages} | "
                f"{len(self.captures)} Pokemon(s) capturados"
            )
        )
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.requester_id:
            return True

        await interaction.response.send_message(
            embed=error_embed("Apenas quem abriu esta listagem pode usar esses botoes."),
            ephemeral=True,
        )
        return False

    @staticmethod
    def _format_capture_line(capture: PokemonCapture, *, icon: str | None) -> str:
        rarity = PokedexService.format_rarity_label(capture.rarity)
        shiny_label = " [SHINY]" if capture.is_shiny else ""
        icon_text = icon or f"[miniatura]({pokemon_sprite_url(pokemon_id=capture.pokemon_id, is_shiny=capture.is_shiny)})"
        return (
            f"`{capture.id}` - {icon_text} "
            f"**{capture.pokemon_name}{shiny_label}** - {rarity}"
        )


class PokemonCollectionPageButton(discord.ui.Button["PokemonCollectionView"]):
    def __init__(self, *, delta: int, disabled: bool) -> None:
        self.delta = delta
        super().__init__(
            label="Anterior" if delta < 0 else "Proxima",
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui trocar a pagina agora."),
                ephemeral=True,
            )
            return

        await interaction.response.defer()
        next_view = PokemonCollectionView(
            guild=view.guild,
            requester_id=view.requester_id,
            target_member=view.target_member,
            captures=view.captures,
            profile_service=view.profile_service,
            page=view.page + self.delta,
        )
        embed = await next_view.build_embed()
        await interaction.edit_original_response(
            embed=embed,
            attachments=[],
            view=next_view,
        )


class PokemonCollectionHighlightButton(discord.ui.Button["PokemonCollectionView"]):
    def __init__(self, *, disabled: bool) -> None:
        super().__init__(
            label="Destacar no perfil",
            style=discord.ButtonStyle.success,
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None or interaction.guild is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui abrir o seletor de destaque agora."),
                ephemeral=True,
            )
            return

        profile = await view.profile_service.get_or_create_profile(interaction.guild.id, view.target_member.id)
        select_view = PokemonHighlightSelectView(
            owner_id=view.target_member.id,
            guild_id=interaction.guild.id,
            captures=view.captures,
            current_capture_id=profile.featured_pokemon_capture_id,
            profile_service=view.profile_service,
        )
        await interaction.response.send_message(
            select_view.message_content,
            view=select_view,
            ephemeral=True,
        )


class PokemonHighlightSelect(discord.ui.Select["PokemonHighlightSelectView"]):
    def __init__(
        self,
        captures: list[PokemonCapture],
        current_capture_id: int | None,
        *,
        page: int,
        total_pages: int,
    ) -> None:
        options = [
            discord.SelectOption(
                label="Nenhum destaque",
                value="none",
                description="Remove o Pokemon destacado do perfil.",
                default=current_capture_id is None,
            )
        ]
        for capture in captures:
            options.append(
                discord.SelectOption(
                    label=capture.pokemon_name[:100],
                    value=str(capture.id),
                    description=f"ID {capture.id}",
                    default=current_capture_id == capture.id,
                )
            )

        super().__init__(
            placeholder=f"Escolha o destaque (pagina {page + 1}/{total_pages})",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None or interaction.guild is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui atualizar o destaque agora."),
                ephemeral=True,
            )
            return

        selected_value = self.values[0]
        selected_capture_id = None if selected_value == "none" else int(selected_value)
        if selected_capture_id is not None and not any(
            capture.id == selected_capture_id for capture in view.captures
        ):
            await interaction.response.send_message(
                embed=error_embed("Nao encontrei esse Pokemon na sua colecao."),
                ephemeral=True,
            )
            return

        await view.profile_service.update_featured_pokemon(
            interaction.guild.id,
            view.owner_id,
            selected_capture_id,
        )
        await interaction.response.send_message(
            "Pokemon destacado atualizado com sucesso.",
            ephemeral=True,
        )


class PokemonHighlightPageButton(discord.ui.Button["PokemonHighlightSelectView"]):
    def __init__(self, *, delta: int, disabled: bool) -> None:
        self.delta = delta
        super().__init__(
            label="Pagina anterior" if delta < 0 else "Proxima pagina",
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui trocar a pagina agora."),
                ephemeral=True,
            )
            return

        next_view = PokemonHighlightSelectView(
            owner_id=view.owner_id,
            guild_id=view.guild_id,
            captures=view.captures,
            current_capture_id=view.current_capture_id,
            profile_service=view.profile_service,
            page=view.page + self.delta,
        )
        await interaction.response.edit_message(content=next_view.message_content, view=next_view)


class PokemonHighlightSelectView(discord.ui.View):
    PAGE_SIZE = 24

    def __init__(
        self,
        *,
        owner_id: int,
        guild_id: int,
        captures: list[PokemonCapture],
        current_capture_id: int | None,
        profile_service: ProfileService,
        page: int = 0,
    ) -> None:
        super().__init__(timeout=180)
        self.owner_id = owner_id
        self.guild_id = guild_id
        self.captures = captures
        self.current_capture_id = current_capture_id
        self.profile_service = profile_service
        self.total_pages = max(1, (len(captures) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page = min(max(0, page), self.total_pages - 1)
        start = self.page * self.PAGE_SIZE
        page_captures = captures[start : start + self.PAGE_SIZE]

        self.add_item(
            PokemonHighlightSelect(
                page_captures,
                current_capture_id,
                page=self.page,
                total_pages=self.total_pages,
            )
        )
        if self.total_pages > 1:
            self.add_item(PokemonHighlightPageButton(delta=-1, disabled=self.page == 0))
            self.add_item(
                PokemonHighlightPageButton(
                    delta=1,
                    disabled=self.page >= self.total_pages - 1,
                )
            )

    @property
    def message_content(self) -> str:
        return (
            "Escolha qual Pokemon voce quer destacar no perfil "
            f"(pagina {self.page + 1}/{self.total_pages}):"
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True

        await interaction.response.send_message(
            embed=error_embed("Voce so pode alterar o destaque do seu proprio perfil."),
            ephemeral=True,
        )
        return False


class PokemonBatchSellView(discord.ui.View):
    PAGE_SIZE = 25
    _UNSET = object()

    def __init__(
        self,
        *,
        guild_id: int,
        requester_id: int,
        captures: list[PokemonCapture],
        pokemon_economy_service: PokemonEconomyService,
        page: int = 0,
        selected_capture_ids: set[int] | None = None,
        pending_page_selected_ids: set[int] | None = None,
    ) -> None:
        super().__init__(timeout=180)
        self.guild_id = guild_id
        self.requester_id = requester_id
        self.captures = captures
        self.pokemon_economy_service = pokemon_economy_service
        self.selected_capture_ids = selected_capture_ids or set()
        self.pending_page_selected_ids = pending_page_selected_ids
        self.total_pages = max(1, (len(captures) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page = min(max(0, page), self.total_pages - 1)

        start = self.page * self.PAGE_SIZE
        page_captures = captures[start : start + self.PAGE_SIZE]
        self.add_item(
            PokemonBatchSellSelect(
                page_captures,
                selected_capture_ids=self._display_selected_ids(),
                page=self.page,
                total_pages=self.total_pages,
            )
        )

        if self.total_pages > 1:
            has_pending = self.has_pending_page_selection
            self.add_item(PokemonBatchSellPageButton(delta=-1, disabled=self.page == 0 or has_pending))
            self.add_item(
                PokemonBatchSellPageButton(
                    delta=1,
                    disabled=self.page >= self.total_pages - 1 or has_pending,
                )
            )

        self.add_item(
            PokemonBatchSellActionButton(
                has_pending_page_selection=self.has_pending_page_selection,
                disabled=not self.has_pending_page_selection and not self.selected_capture_ids,
            )
        )

    async def build_embed(self) -> discord.Embed:
        start = self.page * self.PAGE_SIZE
        page_captures = self.captures[start : start + self.PAGE_SIZE]
        display_selected_ids = self._display_selected_ids()
        lines = []
        for capture in page_captures:
            selected = "[x]" if capture.id in display_selected_ids else "[ ]"
            rarity = PokedexService.format_rarity_label(capture.rarity)
            value = PokemonEconomyService.sell_value_for_rarity(capture.rarity, is_shiny=capture.is_shiny)
            shiny_label = " Shiny" if capture.is_shiny else ""
            lines.append(
                f"{selected} `{capture.id}` - **{capture.pokemon_name}{shiny_label}** "
                f"({rarity}) - `{PokemonEconomyService.format_pokedollars(value)}`"
            )

        selected_captures = self._selected_captures()
        selected_value = self._selected_value()
        embed = discord.Embed(
            title="Venda em lote de Pokemon",
            description="\n".join(lines),
            color=discord.Color.gold(),
        )
        embed.add_field(
            name="Selecionados",
            value=(
                f"`{len(selected_captures)}` Pokemon(s)\n"
                f"Total: `{PokemonEconomyService.format_pokedollars(selected_value)}`"
            ),
            inline=False,
        )
        if self.has_pending_page_selection:
            pending_count = len(self.pending_page_selected_ids or set())
            embed.add_field(
                name="Selecao pendente nesta pagina",
                value=(
                    f"`{pending_count}` Pokemon(s) marcados nesta pagina.\n"
                    "Clique em `Confirmar selecao` para salvar esta pagina antes de trocar."
                ),
                inline=False,
            )
        embed.set_footer(
            text=(
                f"Pagina {self.page + 1}/{self.total_pages} | "
                "Confirme a selecao de cada pagina antes de avancar."
            )
        )
        return embed

    def copy_with(
        self,
        *,
        page: int | None = None,
        selected_capture_ids: set[int] | None = None,
        pending_page_selected_ids: set[int] | None | object = _UNSET,
    ) -> "PokemonBatchSellView":
        return PokemonBatchSellView(
            guild_id=self.guild_id,
            requester_id=self.requester_id,
            captures=self.captures,
            pokemon_economy_service=self.pokemon_economy_service,
            page=self.page if page is None else page,
            selected_capture_ids=set(self.selected_capture_ids if selected_capture_ids is None else selected_capture_ids),
            pending_page_selected_ids=(
                self.pending_page_selected_ids
                if pending_page_selected_ids is self._UNSET
                else pending_page_selected_ids
            ),
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.requester_id:
            return True

        await interaction.response.send_message(
            embed=error_embed("Apenas quem abriu esta venda pode usar esses controles."),
            ephemeral=True,
        )
        return False

    def _selected_captures(self) -> list[PokemonCapture]:
        selected_ids = self.selected_capture_ids
        return [capture for capture in self.captures if capture.id in selected_ids]

    def _selected_value(self) -> int:
        return sum(
            PokemonEconomyService.sell_value_for_rarity(capture.rarity, is_shiny=capture.is_shiny)
            for capture in self._selected_captures()
        )

    @property
    def has_pending_page_selection(self) -> bool:
        return self.pending_page_selected_ids is not None

    def _page_capture_ids(self) -> set[int]:
        start = self.page * self.PAGE_SIZE
        page_captures = self.captures[start : start + self.PAGE_SIZE]
        return {capture.id for capture in page_captures}

    def _display_selected_ids(self) -> set[int]:
        if self.pending_page_selected_ids is None:
            return set(self.selected_capture_ids)

        page_capture_ids = self._page_capture_ids()
        selected_ids = {
            capture_id
            for capture_id in self.selected_capture_ids
            if capture_id not in page_capture_ids
        }
        selected_ids.update(self.pending_page_selected_ids)
        return selected_ids

    def _commit_pending_page_selection(self) -> set[int]:
        if self.pending_page_selected_ids is None:
            return set(self.selected_capture_ids)

        page_capture_ids = self._page_capture_ids()
        selected_ids = {
            capture_id
            for capture_id in self.selected_capture_ids
            if capture_id not in page_capture_ids
        }
        selected_ids.update(self.pending_page_selected_ids)
        return selected_ids


class PokemonBatchSellSelect(discord.ui.Select["PokemonBatchSellView"]):
    def __init__(
        self,
        captures: list[PokemonCapture],
        *,
        selected_capture_ids: set[int],
        page: int,
        total_pages: int,
    ) -> None:
        options = [
            discord.SelectOption(
                label=f"ID {capture.id} - {capture.pokemon_name}"[:100],
                value=str(capture.id),
                description=(
                    f"{PokedexService.format_rarity_label(capture.rarity)} | "
                    f"{PokemonEconomyService.format_pokedollars(
                        PokemonEconomyService.sell_value_for_rarity(capture.rarity, is_shiny=capture.is_shiny)
                    )}"
                )[:100],
                default=capture.id in selected_capture_ids,
            )
            for capture in captures
        ]

        super().__init__(
            placeholder=f"Selecione os Pokemon para vender (pagina {page + 1}/{total_pages})",
            min_values=0,
            max_values=max(1, len(options)),
            options=options,
            row=0,
        )
        self.page_capture_ids = {capture.id for capture in captures}

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui atualizar a selecao agora."),
                ephemeral=True,
            )
            return

        selected_ids = {int(value) for value in self.values}
        next_view = view.copy_with(pending_page_selected_ids=selected_ids)
        await interaction.response.edit_message(embed=await next_view.build_embed(), view=next_view)


class PokemonBatchSellPageButton(discord.ui.Button["PokemonBatchSellView"]):
    def __init__(self, *, delta: int, disabled: bool) -> None:
        self.delta = delta
        super().__init__(
            label="Anterior" if delta < 0 else "Proxima",
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui trocar a pagina agora."),
                ephemeral=True,
            )
            return

        next_view = view.copy_with(page=view.page + self.delta)
        await interaction.response.edit_message(embed=await next_view.build_embed(), view=next_view)


class PokemonBatchSellActionButton(discord.ui.Button["PokemonBatchSellView"]):
    def __init__(self, *, has_pending_page_selection: bool, disabled: bool) -> None:
        super().__init__(
            label="Confirmar selecao" if has_pending_page_selection else "Vender selecionados",
            style=discord.ButtonStyle.success if has_pending_page_selection else discord.ButtonStyle.danger,
            disabled=disabled,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui concluir a venda agora."),
                ephemeral=True,
            )
            return

        if view.has_pending_page_selection:
            next_view = view.copy_with(
                selected_capture_ids=view._commit_pending_page_selection(),
                pending_page_selected_ids=None,
            )
            await interaction.response.edit_message(embed=await next_view.build_embed(), view=next_view)
            return

        if not view.selected_capture_ids:
            await interaction.response.send_message(
                embed=error_embed("Selecione pelo menos um Pokemon para vender."),
                ephemeral=True,
            )
            return

        await interaction.response.defer()
        try:
            result = await view.pokemon_economy_service.sell_captures(
                guild_id=view.guild_id,
                user_id=view.requester_id,
                capture_ids=list(view.selected_capture_ids),
            )
        except PokemonEconomyError as exc:
            await interaction.edit_original_response(embed=error_embed(str(exc)), view=None)
            return

        sold_preview = ", ".join(
            f"{capture.pokemon_name} (ID {capture.id})"
            for capture in result.captures[:10]
        )
        if len(result.captures) > 10:
            sold_preview += f" e mais {len(result.captures) - 10}"

        await interaction.edit_original_response(
            embed=success_embed(
                f"Voce vendeu `{len(result.captures)}` Pokemon(s) por "
                f"`{PokemonEconomyService.format_pokedollars(result.amount)}`.\n"
                f"Saldo atual: `{PokemonEconomyService.format_pokedollars(result.balance_after)}`.\n"
                f"Vendidos: {sold_preview}."
            ),
            view=None,
        )


class PokemonSettingsCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.repository = PokemonRepository(bot.database)
        self.profile_service = ProfileService(ProfileRepository(bot.database))
        self.trade_service = PokemonTradeService(self.repository)
        self.pokedex_service = PokedexService()
        self.pokemon_economy_service = PokemonEconomyService(
            repository=self.repository,
            pokedex_service=self.pokedex_service,
            economy_service=EconomyService(EconomyRepository(bot.database)),
        )

    def cog_unload(self) -> None:
        self.bot.loop.create_task(self.pokedex_service.close())

    @commands.hybrid_command(name="pokechat", description="Define o canal onde os Pokemons vao aparecer.")
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    async def pokechat(
        self,
        ctx: commands.Context,
        channel: discord.TextChannel | None = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        target_channel = channel or ctx.channel
        if not isinstance(target_channel, discord.TextChannel):
            await ctx.reply(embed=error_embed("O pokechat precisa ser um canal de texto."))
            return

        await self.repository.set_spawn_channel(ctx.guild.id, target_channel.id)
        await ctx.reply(
            embed=success_embed(
                f"O canal de spawn de Pokemon deste servidor agora e {target_channel.mention}."
            )
        )

        spawn_service = getattr(self.bot, "pokemon_spawn_service", None)
        if spawn_service is not None:
            await spawn_service.maybe_spawn_for_guild(ctx.guild.id)

    @commands.hybrid_command(name="pokestatus", description="Mostra o estado atual do sistema de spawn de Pokemon.")
    @commands.guild_only()
    async def pokestatus(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        settings = await self.repository.get_guild_settings(ctx.guild.id)
        if settings is None or settings.spawn_channel_id is None:
            await ctx.reply(embed=error_embed("Nenhum pokechat foi configurado neste servidor ainda."))
            return

        active_spawn = await self.repository.get_active_spawn(ctx.guild.id)
        chance = PokemonSpawnService.calculate_spawn_chance(
            settings.missed_spawn_cycles,
            base_chance=settings.base_spawn_chance,
            increment=settings.spawn_chance_increment,
        )
        channel = ctx.guild.get_channel(settings.spawn_channel_id)
        next_auto_spawn_seconds = max(
            0,
            settings.min_seconds_between_spawns - self._seconds_since(settings.last_spawned_at),
        )

        embed = discord.Embed(title="Status do spawn de Pokemon", color=discord.Color.blurple())
        embed.add_field(
            name="Pokechat",
            value=channel.mention if isinstance(channel, discord.TextChannel) else f"`{settings.spawn_channel_id}`",
            inline=False,
        )
        embed.add_field(name="Chance atual", value=f"`{chance}%`", inline=True)
        embed.add_field(name="Ciclos sem spawn", value=f"`{settings.missed_spawn_cycles}`", inline=True)
        embed.add_field(name="Cooldown minimo", value=f"`{next_auto_spawn_seconds}s`", inline=True)
        embed.add_field(name="Intervalo de verificacao", value=f"`{settings.check_interval_seconds}s`", inline=True)
        embed.add_field(name="Janela de captura", value=f"`{settings.capture_window_seconds}s`", inline=True)

        if active_spawn is not None:
            remaining_seconds = max(0, active_spawn.expires_at - int(datetime.now(tz=UTC).timestamp()))
            embed.add_field(
                name="Spawn ativo",
                value=f"**{active_spawn.pokemon_name}** por mais `{remaining_seconds}s`",
                inline=False,
            )
        else:
            embed.add_field(name="Spawn ativo", value="Nenhum Pokemon ativo no momento.", inline=False)

        if settings.last_spawned_at is not None:
            embed.set_footer(text=f"Ultimo spawn em {settings.last_spawned_at}")

        await ctx.reply(embed=embed)

    @commands.hybrid_command(name="pokespawn", description="Forca um spawn de Pokemon no pokechat configurado.")
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    async def pokespawn(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        settings = await self.repository.get_guild_settings(ctx.guild.id)
        if settings is None or settings.spawn_channel_id is None:
            await ctx.reply(embed=error_embed("Defina primeiro o pokechat deste servidor."))
            return

        channel = ctx.guild.get_channel(settings.spawn_channel_id)
        if not isinstance(channel, discord.TextChannel):
            await ctx.reply(embed=error_embed("O canal configurado para spawn nao e um canal de texto valido."))
            return

        spawn_service = getattr(self.bot, "pokemon_spawn_service", None)
        if spawn_service is None:
            await ctx.reply(embed=error_embed("O servico de spawn de Pokemon nao esta disponivel no momento."))
            return

        active_spawn = await self.repository.get_active_spawn(ctx.guild.id)
        if active_spawn is not None:
            await ctx.reply(embed=error_embed("Ja existe um Pokemon ativo aguardando captura neste servidor."))
            return

        await spawn_service.spawn_in_channel(guild=ctx.guild, channel=channel)
        await ctx.reply(embed=success_embed(f"Spawn forcado em {channel.mention} com sucesso."))

    @commands.hybrid_command(name="pokemons", description="Lista os Pokemons capturados por um usuario.")
    @commands.guild_only()
    async def pokemons(
        self,
        ctx: commands.Context,
        member: discord.Member | None = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        target_member = member or ctx.author
        if not isinstance(target_member, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o usuario solicitado."))
            return

        captures = await self.repository.list_user_captures(ctx.guild.id, target_member.id)
        if not captures:
            await ctx.reply(embed=error_embed("Esse usuario ainda nao capturou nenhum Pokemon."))
            return

        view = PokemonCollectionView(
            guild=ctx.guild,
            requester_id=ctx.author.id,
            target_member=target_member,
            captures=captures,
            profile_service=self.profile_service,
        )
        await ctx.reply(embed=await view.build_embed(), view=view)

    @commands.hybrid_command(
        name="pokecarteira",
        aliases=["pokedust"],
        description="Mostra seu saldo de Pokecoin e dust especifico.",
    )
    @commands.guild_only()
    async def pokecarteira(self, ctx: commands.Context) -> None:
        account = await self.repository.ensure_pokedollar_account(ctx.author.id)
        species_dust = await self.repository.list_species_dust(ctx.author.id, limit=15)
        embed = discord.Embed(
            title="Carteira Pokemon",
            description=(
                "Pokecoin e global e pode ser usado na Pokeloja.\n"
                "Dust especifico de uma especie pode transformar Pokemon em shiny ou ser vendido por Pokecoins.\n"
                "Conversao: 2 Pokecoins = 1 moeda normal."
            ),
            color=discord.Color.teal(),
        )
        embed.add_field(
            name="Pokecoin",
            value=PokemonEconomyService.format_pokedollars(account.balance),
            inline=False,
        )
        if species_dust:
            embed.add_field(
                name="Dust especifico",
                value="\n".join(
                    f"**{dust.pokemon_name}**: `{dust.amount}`"
                    for dust in species_dust
                ),
                inline=False,
            )
        else:
            embed.add_field(name="Dust especifico", value="Nenhum dust especifico ainda.", inline=False)
        embed.set_footer(text="Use o ID da captura exibido em d_pokemons para vender, desfazer ou tornar shiny.")
        await ctx.reply(embed=embed)

    @commands.hybrid_command(
        name="pokevender",
        aliases=["pokesell"],
        description="Vende uma ou mais capturas por Pokecoin.",
    )
    @commands.guild_only()
    async def pokevender(self, ctx: commands.Context, captura_id: int | None = None) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if captura_id is None:
            captures = await self.repository.list_user_captures(ctx.guild.id, ctx.author.id)
            if not captures:
                await ctx.reply(embed=error_embed("Voce ainda nao capturou nenhum Pokemon para vender."))
                return

            view = PokemonBatchSellView(
                guild_id=ctx.guild.id,
                requester_id=ctx.author.id,
                captures=captures,
                pokemon_economy_service=self.pokemon_economy_service,
            )
            await ctx.reply(embed=await view.build_embed(), view=view)
            return

        try:
            result = await self.pokemon_economy_service.sell_capture(
                guild_id=ctx.guild.id,
                user_id=ctx.author.id,
                capture_id=captura_id,
            )
        except PokemonEconomyError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        await ctx.reply(
            embed=success_embed(
                f"Voce vendeu **{self._format_capture_name(result.capture)}** por "
                f"`{PokemonEconomyService.format_pokedollars(result.amount)}`.\n"
                f"Saldo atual: `{PokemonEconomyService.format_pokedollars(result.balance_after)}`."
            )
        )

    @commands.hybrid_command(
        name="pokedustvender",
        aliases=["selldust", "pokedustsell"],
        description="Vende dust especifico de uma especie por Pokecoins.",
    )
    @commands.guild_only()
    async def pokedustvender(
        self,
        ctx: commands.Context,
        pokemon: str,
        quantidade: int | None = None,
    ) -> None:
        try:
            result = await self.pokemon_economy_service.sell_species_dust(
                user_id=ctx.author.id,
                pokemon=pokemon,
                amount=quantidade,
            )
        except PokemonEconomyError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        await ctx.reply(
            embed=success_embed(
                f"Voce vendeu `{result.amount}` dust de **{result.pokemon_name}** por "
                f"`{PokemonEconomyService.format_pokedollars(result.total)}`.\n"
                f"Valor unitario: `{PokemonEconomyService.format_pokedollars(result.unit_value)}`.\n"
                f"Dust restante: `{result.species_dust_after}`.\n"
                f"Saldo atual: `{PokemonEconomyService.format_pokedollars(result.balance_after)}`."
            )
        )

    @commands.hybrid_command(
        name="pokeconverter",
        aliases=["pokecoinconverter"],
        description="Converte Pokecoins globais em moedas normais deste servidor.",
    )
    @commands.guild_only()
    async def pokeconverter(self, ctx: commands.Context, quantidade_pokecoins: int | None = None) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if quantidade_pokecoins is None:
            account = await self.repository.ensure_pokedollar_account(ctx.author.id)
            quantidade_pokecoins = account.balance

        try:
            result = await self.pokemon_economy_service.convert_pokecoins_to_coins(
                guild_id=ctx.guild.id,
                user_id=ctx.author.id,
                pokecoin_amount=quantidade_pokecoins,
            )
        except PokemonEconomyError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        await ctx.reply(
            embed=success_embed(
                f"Voce converteu `{PokemonEconomyService.format_pokedollars(result.pokecoin_amount)}` "
                f"em `{result.coin_amount}` moeda(s) normais.\n"
                f"Pokecoins restantes: `{PokemonEconomyService.format_pokedollars(result.pokecoin_balance_after)}`.\n"
                f"Saldo normal atual neste servidor: `{result.coin_balance_after}` moeda(s)."
            )
        )

    @commands.hybrid_command(
        name="pokedesfazer",
        aliases=["pokedismantle"],
        description="Desfaz uma captura para ganhar dust especifico daquele Pokemon.",
    )
    @commands.guild_only()
    async def pokedesfazer(self, ctx: commands.Context, captura_id: int) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            result = await self.pokemon_economy_service.dismantle_capture(
                guild_id=ctx.guild.id,
                user_id=ctx.author.id,
                capture_id=captura_id,
            )
        except PokemonEconomyError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        await ctx.reply(
            embed=success_embed(
                f"Voce desfez **{self._format_capture_name(result.capture)}** e recebeu "
                f"`{result.amount}` dust de **{result.capture.pokemon_name}**.\n"
                f"Dust especifico atual: `{result.species_dust_after}`."
            )
        )

    @commands.hybrid_command(
        name="shinytransform",
        aliases=["pokeshiny"],
        description="Usa dust especifico para transformar uma captura em shiny.",
    )
    @commands.guild_only()
    async def shinytransform(self, ctx: commands.Context, captura_id: int) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            result = await self.pokemon_economy_service.make_shiny(
                guild_id=ctx.guild.id,
                user_id=ctx.author.id,
                capture_id=captura_id,
            )
        except (PokemonEconomyError, ValueError) as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        embed = success_embed(
            f"**{result.capture.pokemon_name}** agora e shiny!\n"
            f"Custo: `{result.cost}` dust especifico.\n"
            f"Dust restante: `{result.species_dust_after}`."
        )
        embed.set_image(url=self.pokedex_service.shiny_image_url_for_id(result.capture.pokemon_id))
        await ctx.reply(embed=embed)

    @commands.hybrid_command(name="poketrade", description="Oferece uma troca de Pokemon para outro usuario.")
    @commands.guild_only()
    async def poketrade(
        self,
        ctx: commands.Context,
        target: discord.Member,
        seu_pokemon_id: int,
        pokemon_desejado_id: int,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o autor da troca."))
            return

        try:
            _, offered_capture, desired_capture = await self.trade_service.create_trade_offer(
                guild_id=ctx.guild.id,
                requester_id=ctx.author.id,
                target_id=target.id,
                requester_capture_id=seu_pokemon_id,
                target_capture_id=pokemon_desejado_id,
            )
        except InvalidTradeOfferError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        embed = discord.Embed(
            title="Oferta de troca de Pokemon",
            description=(
                f"{ctx.author.mention} quer trocar **{offered_capture.pokemon_name}** "
                f"por **{desired_capture.pokemon_name}** de {target.mention}.\n"
                f"{target.mention}, reaja com ✅ em ate 3 minutos para aceitar."
            ),
            color=discord.Color.orange(),
        )
        trade_message = await ctx.reply(embed=embed)
        await trade_message.add_reaction("✅")

        asyncio.create_task(
            self.trade_service.expire_offer_later(ctx.guild.id, ctx.author.id, target.id)
        )

        try:
            await self.bot.wait_for(
                "reaction_add",
                timeout=self.trade_service.TRADE_TIMEOUT_SECONDS,
                check=lambda reaction, user: (
                    reaction.message.id == trade_message.id
                    and str(reaction.emoji) == "✅"
                    and user.id == target.id
                    and not user.bot
                ),
            )
        except asyncio.TimeoutError:
            self.trade_service.cancel_offer(ctx.guild.id, ctx.author.id, target.id)
            await trade_message.edit(
                embed=discord.Embed(
                    title="Troca expirada",
                    description="Ninguem aceitou a troca dentro do tempo limite.",
                    color=discord.Color.red(),
                )
            )
            return

        try:
            requester_capture, target_capture = await self.trade_service.accept_trade_offer(
                guild_id=ctx.guild.id,
                requester_id=ctx.author.id,
                target_id=target.id,
            )
        except InvalidTradeOfferError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        success_embed_obj = discord.Embed(
            title="Troca concluida",
            description=(
                f"{ctx.author.mention} recebeu **{target_capture.pokemon_name}** "
                f"e {target.mention} recebeu **{requester_capture.pokemon_name}**."
            ),
            color=discord.Color.green(),
        )
        await trade_message.edit(embed=success_embed_obj)

    @staticmethod
    def _seconds_since(timestamp: int | None) -> int:
        if timestamp is None:
            return 10_000_000
        return max(0, int(datetime.now(tz=UTC).timestamp()) - timestamp)

    @staticmethod
    def _format_capture_name(capture: PokemonCapture) -> str:
        prefix = "Shiny " if capture.is_shiny else ""
        rarity = PokedexService.format_rarity_label(capture.rarity)
        return f"{prefix}{capture.pokemon_name} (ID {capture.id}, {rarity})"


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PokemonSettingsCommands(bot))
