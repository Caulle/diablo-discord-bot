from __future__ import annotations

import discord
import logging
from discord.ext import commands, tasks

from bot.models.treasure_hunt import TreasureItem
from bot.repositories.economy_repository import EconomyRepository
from bot.repositories.treasure_hunt_repository import TreasureHuntRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.treasure_hunt.game_api import GameResult, TreasureHuntError, TreasureHuntGameAPI
from bot.utils.messages import error_embed


class TreasureHuntCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self.game_api = TreasureHuntGameAPI(
            TreasureHuntRepository(bot.database),
            EconomyService(EconomyRepository(bot.database)),
        )
        self.expire_adventures_loop.start()

    def cog_unload(self) -> None:
        if self.expire_adventures_loop.is_running():
            self.expire_adventures_loop.cancel()

    @tasks.loop(minutes=1)
    async def expire_adventures_loop(self) -> None:
        try:
            expired_sessions = await self.game_api.expire_stale_adventures()
        except Exception:
            self.logger.exception("Failed to expire stale treasure adventure sessions")
            return
        if expired_sessions:
            self.logger.info(
                "Expired %s stale treasure adventure session(s): %s",
                len(expired_sessions),
                ", ".join(session.code for session in expired_sessions),
            )

    @expire_adventures_loop.before_loop
    async def before_expire_adventures_loop(self) -> None:
        await self.bot.wait_until_ready()

    @commands.hybrid_group(
        name="aventura",
        aliases=["tesouro"],
        description="Acessa a Cidade dos Aventureiros.",
        invoke_without_command=True,
    )
    @commands.guild_only()
    async def adventure_group(self, ctx: commands.Context) -> None:
        await self.city(ctx)

    @adventure_group.command(name="perfil", description="Mostra seu perfil persistente da Caca ao Tesouro.")
    @commands.guild_only()
    async def profile(self, ctx: commands.Context) -> None:
        player = await self.game_api.get_profile(ctx.author.id)
        await self._reply(ctx, embed=self._player_embed(ctx.author, player))

    @adventure_group.command(name="iniciar", description="Inicia uma aventura solo do proximo nivel.")
    @commands.guild_only()
    async def start_solo_adventure(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await self._reply(ctx, embed=error_embed("Este comando so funciona em servidor."))
            return

        try:
            adventures = await self.game_api.get_available_adventures(ctx.author.id)
        except TreasureHuntError as exc:
            await self._reply(ctx, embed=error_embed(str(exc)))
            return

        embed = discord.Embed(
            title="Caça ao Tesouro - Aventuras",
            description="Escolha uma aventura. Elas sempre miram o proximo nivel do seu personagem.",
            color=discord.Color.dark_gold(),
        )
        for adventure in adventures:
            embed.add_field(
                name=adventure["name"],
                value=(
                    f"Bioma: `{adventure['biome']}`\n"
                    f"Pistas necessarias: `{adventure['stages']}`\n"
                    f"Dificuldade: `{adventure['difficulty']}`"
                ),
                inline=False,
            )
        await self._reply(ctx, embed=embed, view=TreasureAdventureSelectView(self, ctx.author.id, adventures))

    @adventure_group.command(name="inventario", description="Mostra seu inventario da Caca ao Tesouro.")
    @commands.guild_only()
    async def inventory(self, ctx: commands.Context) -> None:
        inventory = await self.game_api.list_inventory(ctx.author.id)
        embed = discord.Embed(title="Inventario - Caça ao Tesouro", color=discord.Color.dark_teal())
        if not inventory:
            embed.description = "Seu inventario esta vazio."
        else:
            embed.description = "\n".join(self._item_line(item) for item in inventory[:25])
        await self._reply(ctx, embed=embed)

    @adventure_group.command(name="cidade", description="Abre a Cidade dos Aventureiros.")
    @commands.guild_only()
    async def city(self, ctx: commands.Context) -> None:
        player = await self.game_api.get_profile(ctx.author.id)
        embed = discord.Embed(
            title="Cidade dos Aventureiros",
            description=(
                "A cidade e o ponto seguro de preparacao antes das expedicoes.\n"
                "Use este hub para comprar equipamentos, restaurar sanidade, trocar classe/guilda "
                "quando liberado e escolher os itens que levara ao iniciar uma aventura.\n\n"
                "Ferreiro: compra equipamentos.\n"
                "Templo: restaura vida e sanidade usando dinheiro interno.\n"
                "Taverna: rumores e eventos especiais.\n"
                "Mercado: comercio entre jogadores usando a moeda principal do bot."
            ),
            color=discord.Color.blurple(),
        )
        embed.add_field(name="Seu estado", value=f"HP `{player.hp}/{player.max_hp}` | Sanidade `{player.sanity}%` | Moedas internas `{player.money}`")
        await self._reply(ctx, embed=embed, view=TreasureCityView(self, ctx.author.id))

    @adventure_group.command(name="classe", description="Escolhe ou troca classe quando liberado.")
    @commands.guild_only()
    async def choose_class(self, ctx: commands.Context) -> None:
        player = await self.game_api.get_profile(ctx.author.id)
        embed = discord.Embed(
            title="Classes",
            description=(
                "Ate o nivel 10 voce joga sem classe.\n"
                "No nivel 10 escolhe a primeira classe.\n"
                "A partir do nivel 30 pode trocar."
            ),
            color=discord.Color.purple(),
        )
        embed.add_field(name="Classe atual", value=player.class_key or "Sem classe", inline=False)
        await self._reply(ctx, embed=embed, view=TreasureClassSelectView(self, ctx.author.id))

    @adventure_group.command(name="guilda", description="Escolhe sua guilda do RPG a partir do nivel 20.")
    @commands.guild_only()
    async def choose_guild(self, ctx: commands.Context) -> None:
        player = await self.game_api.get_profile(ctx.author.id)
        embed = discord.Embed(
            title="Guildas dos Aventureiros",
            description=(
                "Guildas ficam disponiveis a partir do nivel 20 e influenciam "
                "os biomas e riscos das proximas aventuras."
            ),
            color=discord.Color.dark_purple(),
        )
        embed.add_field(name="Guilda atual", value=self._guild_name(player.guild_key), inline=False)
        for key, guild in self.game_api.GUILDS.items():
            embed.add_field(name=guild["name"], value=f"`{key}` - {guild['description']}", inline=False)
        await self._reply(ctx, embed=embed, view=TreasureGuildSelectView(self, ctx.author.id))

    @adventure_group.command(name="party", description="Abre uma party cooperativa com ate 4 aventureiros.")
    @commands.guild_only()
    async def party(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await self._reply(ctx, embed=error_embed("Este comando so funciona em servidor."))
            return
        try:
            result = await self.game_api.create_coop_lobby(guild_id=ctx.guild.id, user_id=ctx.author.id)
        except TreasureHuntError as exc:
            await self._reply(ctx, embed=error_embed(str(exc)))
            return
        await self._reply(ctx, embed=self._party_embed(result), view=TreasurePartyLobbyView(self, result), ephemeral=False)

    @adventure_group.command(name="entrar", description="Entra em uma party cooperativa pelo codigo.")
    @commands.guild_only()
    async def coop_join(self, ctx: commands.Context, codigo: str) -> None:
        try:
            result = await self.game_api.join_coop_lobby(user_id=ctx.author.id, code=codigo)
        except TreasureHuntError as exc:
            await self._reply(ctx, embed=error_embed(str(exc)))
            return
        await self._reply(ctx, embed=self._party_embed(result), view=TreasurePartyLobbyView(self, result), ephemeral=False)

    @adventure_group.command(name="comecar", description="Inicia uma party cooperativa criada por voce.")
    @commands.guild_only()
    async def coop_start(self, ctx: commands.Context, codigo: str) -> None:
        try:
            result = await self.game_api.start_coop_lobby(user_id=ctx.author.id, code=codigo)
        except TreasureHuntError as exc:
            await self._reply(ctx, embed=error_embed(str(exc)))
            return
        await self._reply(ctx, embed=self._result_embed(result), view=self._adventure_view_from_result(result), ephemeral=False)

    @adventure_group.command(name="mercado", description="Abre o mercado entre jogadores.")
    @commands.guild_only()
    async def market(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await self._reply(ctx, embed=error_embed("Este comando so funciona em servidor."))
            return
        listings = await self.game_api.list_market(ctx.guild.id)
        embed = self._market_embed(listings)
        await self._reply(ctx, embed=embed, view=TreasureMarketView(self, ctx.author.id))

    async def open_carry_item_picker(self, interaction: discord.Interaction, adventure_key: str) -> None:
        inventory = await self.game_api.list_inventory(interaction.user.id)
        if not inventory:
            await self.start_adventure_from_interaction(interaction, adventure_key, [])
            return
        embed = discord.Embed(
            title="Itens para levar",
            description="Escolha ate 3 itens. Se morrer, os itens levados serao perdidos.",
            color=discord.Color.orange(),
        )
        await interaction.response.edit_message(
            embed=embed,
            view=TreasureCarryItemsView(self, interaction.user.id, adventure_key, inventory[:25]),
        )

    async def start_adventure_from_interaction(
        self,
        interaction: discord.Interaction,
        adventure_key: str,
        carried_item_ids: list[int],
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(embed=error_embed("Este recurso so funciona em servidor."), ephemeral=True)
            return
        try:
            result = await self.game_api.start_solo_adventure(
                guild_id=interaction.guild.id,
                user_id=interaction.user.id,
                adventure_key=adventure_key,
                carried_item_ids=carried_item_ids,
            )
        except TreasureHuntError as exc:
            await self._interaction_send_or_edit(interaction, embed=error_embed(str(exc)), view=None)
            return
        await self._interaction_send_or_edit(interaction, embed=self._result_embed(result), view=self._adventure_view_from_result(result))

    async def perform_action_from_interaction(self, interaction: discord.Interaction, action: str) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(embed=error_embed("Este recurso so funciona em servidor."), ephemeral=True)
            return
        try:
            result = await self.game_api.perform_action(guild_id=interaction.guild.id, user_id=interaction.user.id, action=action)
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        if result.private_message:
            await interaction.user.send(result.private_message)
        await interaction.response.edit_message(embed=self._result_embed(result), view=self._adventure_view_from_result(result))

    async def open_adventure_inventory(self, interaction: discord.Interaction) -> None:
        inventory = await self.game_api.list_inventory(interaction.user.id)
        embed = self._inventory_embed(inventory)
        view = TreasureAdventureInventoryView(self, interaction.user.id, inventory) if inventory else None
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    async def toggle_adventure_item(self, interaction: discord.Interaction, item_id: int) -> None:
        try:
            result = await self.game_api.toggle_item_equipment(user_id=interaction.user.id, item_id=item_id)
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        inventory = await self.game_api.list_inventory(interaction.user.id)
        embed = self._inventory_embed(inventory)
        embed.description = f"{result.description}\n\n{embed.description or ''}".strip()
        await interaction.response.edit_message(
            embed=embed,
            view=TreasureAdventureInventoryView(self, interaction.user.id, inventory) if inventory else None,
        )

    async def city_action(self, interaction: discord.Interaction, action: str) -> None:
        try:
            if action == "temple":
                result = await self.game_api.rest_at_temple(interaction.user.id)
            elif action == "blacksmith":
                result = await self.game_api.buy_blacksmith_item(interaction.user.id)
            elif action == "tavern":
                player = await self.game_api.get_profile(interaction.user.id)
                result = GameResult("Taverna", "Rumor: no abismo, nem todo tesouro quer ser encontrado.", player)
            else:
                if interaction.guild is None:
                    raise TreasureHuntError("Mercado so funciona em servidor.")
                listings = await self.game_api.list_market(interaction.guild.id)
                await interaction.response.edit_message(embed=self._market_embed(listings), view=TreasureMarketView(self, interaction.user.id))
                return
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        await interaction.response.send_message(embed=self._result_embed(result), ephemeral=True)

    async def choose_class_from_interaction(self, interaction: discord.Interaction, class_key: str) -> None:
        try:
            result = await self.game_api.choose_class(user_id=interaction.user.id, class_key=class_key)
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        await interaction.response.edit_message(embed=self._result_embed(result), view=None)

    async def choose_guild_from_interaction(self, interaction: discord.Interaction, guild_key: str) -> None:
        try:
            result = await self.game_api.choose_guild(user_id=interaction.user.id, guild_key=guild_key)
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        await interaction.response.edit_message(embed=self._result_embed(result), view=None)

    async def list_market_item_from_modal(self, interaction: discord.Interaction, item_id: int, price: int) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(embed=error_embed("Este recurso so funciona em servidor."), ephemeral=True)
            return
        try:
            result = await self.game_api.list_item_on_market(
                guild_id=interaction.guild.id,
                seller_user_id=interaction.user.id,
                item_id=item_id,
                price=price,
            )
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        await interaction.response.send_message(embed=self._result_embed(result), ephemeral=True)

    async def buy_market_item_from_modal(self, interaction: discord.Interaction, listing_id: int) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(embed=error_embed("Este recurso so funciona em servidor."), ephemeral=True)
            return
        try:
            result = await self.game_api.buy_market_listing(
                guild_id=interaction.guild.id,
                buyer_user_id=interaction.user.id,
                listing_id=listing_id,
            )
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        await interaction.response.send_message(embed=self._result_embed(result), ephemeral=True)

    def _adventure_view_from_result(self, result: GameResult) -> discord.ui.View | None:
        if result.session is None or result.session.status != "active":
            return None
        return TreasureAdventureActionView(self, result.session.party_user_ids, result.session.current_event)

    @staticmethod
    def _result_embed(result: GameResult) -> discord.Embed:
        embed = discord.Embed(title=result.title, description=result.description, color=discord.Color.dark_gold())
        embed.add_field(name="HP", value=f"{result.player.hp}/{result.player.max_hp}", inline=True)
        embed.add_field(name="Sanidade", value=f"{result.player.sanity}%", inline=True)
        embed.add_field(name="Nivel/XP", value=f"{result.player.level} / {result.player.xp}", inline=True)
        if result.session is not None:
            embed.add_field(name="Investigacao", value=f"Pistas `{result.session.clues}/{result.session.total_stages}`", inline=True)
            embed.set_footer(text=f"Sessao {result.session.code} | Etapa {result.session.stage_index}/{result.session.total_stages}")
        return embed

    def _player_embed(self, member: discord.abc.User, player) -> discord.Embed:
        embed = discord.Embed(title=f"Caça ao Tesouro - {member.display_name}", color=discord.Color.dark_gold())
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="Nivel / XP", value=f"`{player.level}` / `{player.xp}`", inline=True)
        embed.add_field(name="Moeda interna", value=f"`{player.money}`", inline=True)
        embed.add_field(name="Sanidade", value=f"`{player.sanity}%`", inline=True)
        embed.add_field(name="HP", value=f"`{player.hp}/{player.max_hp}`", inline=True)
        embed.add_field(name="Classe", value=player.class_key or "Sem classe", inline=True)
        embed.add_field(name="Guilda", value=self._guild_name(player.guild_key), inline=True)
        embed.add_field(
            name="Atributos",
            value=(
                f"Escudo `{player.shield}` | Res. magica `{player.magic_resistance}`\n"
                f"Dano fisico `{player.physical_damage}` | Dano magico `{player.magic_damage}`\n"
                f"Velocidade `{player.attack_speed}` | Critico `{player.crit_chance}%`\n"
                f"Sorte `{player.luck}` | Destreza `{player.dexterity}`\n"
                f"Precisao `{player.precision}%` | Esquiva `{player.dodge}%`"
            ),
            inline=False,
        )
        embed.add_field(name="Historico", value=f"Concluidas `{player.adventures_completed}` | Mortes `{player.deaths}`", inline=False)
        return embed

    def _guild_name(self, guild_key: str | None) -> str:
        if guild_key in self.game_api.GUILDS:
            return self.game_api.GUILDS[guild_key]["name"]
        return "Sem guilda"

    @staticmethod
    def _item_line(item: TreasureItem) -> str:
        equipped = " | equipado" if item.status == "equipped" else ""
        cursed = " | amaldicoado" if item.is_cursed else ""
        return f"`{item.id}` - **{item.name}** ({item.rarity}{cursed}{equipped}) | lvl {item.min_level} | dur. {item.durability}/{item.max_durability}"

    def _inventory_embed(self, inventory: list[TreasureItem]) -> discord.Embed:
        embed = discord.Embed(title="Mochila da aventura", color=discord.Color.dark_teal())
        if not inventory:
            embed.description = "Seu inventario esta vazio."
            return embed
        equipped = [item for item in inventory if item.status == "equipped"]
        backpack = [item for item in inventory if item.status != "equipped"]
        lines: list[str] = []
        if equipped:
            lines.append("**Equipados**")
            lines.extend(self._item_line(item) for item in equipped[:10])
        if backpack:
            if lines:
                lines.append("")
            lines.append("**Inventario**")
            lines.extend(self._item_line(item) for item in backpack[:15])
        embed.description = "\n".join(lines)
        embed.set_footer(text="Use o seletor para equipar ou remover um item.")
        return embed

    @staticmethod
    def _market_embed(listings: list[dict]) -> discord.Embed:
        embed = discord.Embed(title="Mercado dos Jogadores", color=discord.Color.gold())
        if not listings:
            embed.description = "Nenhum item listado agora."
            return embed
        embed.description = "\n\n".join(
            f"`{listing['id']}` - **{listing['name']}** ({listing['rarity']})\n"
            f"Preco: `{listing['price']}` moedas principais | Vendedor: <@{listing['seller_user_id']}>"
            for listing in listings
        )
        return embed

    @staticmethod
    def _party_embed(result: GameResult) -> discord.Embed:
        embed = discord.Embed(title="Party de Aventura", color=discord.Color.dark_gold())
        if result.session is None:
            embed.description = result.description
            return embed

        session = result.session
        occupied_slots = [
            f"`{index + 1}.` <@{user_id}>"
            for index, user_id in enumerate(session.party_user_ids[:4])
        ]
        empty_slots = [f"`{index}.` Vazio" for index in range(len(occupied_slots) + 1, 5)]
        embed.description = (
            f"{result.description}\n\n"
            "**Espacos da party**\n"
            + "\n".join([*occupied_slots, *empty_slots])
        )
        embed.add_field(name="Codigo", value=f"`{session.code}`", inline=True)
        embed.add_field(name="Vagas", value=f"`{len(session.party_user_ids)}/4`", inline=True)
        embed.add_field(name="Nivel alvo", value=f"`{session.level}`", inline=True)
        embed.set_footer(text="Use Entrar na party ou compartilhe o codigo com aventura entrar <codigo>.")
        return embed

    async def _reply(
        self,
        ctx: commands.Context,
        *,
        embed: discord.Embed,
        view: discord.ui.View | None = None,
        ephemeral: bool = True,
    ) -> None:
        if ctx.interaction is not None:
            await ctx.reply(embed=embed, view=view, ephemeral=ephemeral)
            return
        await ctx.reply(embed=embed, view=view)

    @staticmethod
    async def _interaction_send_or_edit(interaction: discord.Interaction, *, embed: discord.Embed, view: discord.ui.View | None) -> None:
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=embed, view=view)
            return
        await interaction.response.edit_message(embed=embed, view=view)


class TreasureAdventureSelectView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, owner_id: int, adventures: list[dict]) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.owner_id = owner_id
        self.add_item(TreasureAdventureSelect(controller, adventures))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Essa tela pertence a outro aventureiro.", ephemeral=True)
        return False


class TreasureAdventureSelect(discord.ui.Select):
    def __init__(self, controller: TreasureHuntCommands, adventures: list[dict]) -> None:
        self.controller = controller
        options = [
            discord.SelectOption(
                label=adventure["name"][:100],
                value=adventure["key"],
                description=f"{adventure['stages']} eventos | dificuldade {adventure['difficulty']}",
            )
            for adventure in adventures
        ]
        super().__init__(placeholder="Escolha a aventura", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.open_carry_item_picker(interaction, self.values[0])


class TreasureCarryItemsView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, owner_id: int, adventure_key: str, inventory: list[TreasureItem]) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.owner_id = owner_id
        self.adventure_key = adventure_key
        self.selected_item_ids: list[int] = []
        self.add_item(TreasureCarryItemSelect(inventory))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Essa tela pertence a outro aventureiro.", ephemeral=True)
        return False

    @discord.ui.button(label="Iniciar com selecionados", style=discord.ButtonStyle.success)
    async def start(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.controller.start_adventure_from_interaction(interaction, self.adventure_key, self.selected_item_ids)


class TreasureCarryItemSelect(discord.ui.Select):
    def __init__(self, inventory: list[TreasureItem]) -> None:
        options = [
            discord.SelectOption(
                label=item.name[:100],
                value=str(item.id),
                description=f"{item.rarity} | nivel {item.min_level} | dur. {item.durability}",
            )
            for item in inventory[:25]
        ]
        super().__init__(placeholder="Escolha ate 3 itens para levar", options=options, min_values=0, max_values=min(3, len(options)))

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, TreasureCarryItemsView):
            await interaction.response.send_message("Nao consegui registrar a selecao.", ephemeral=True)
            return
        view.selected_item_ids = [int(value) for value in self.values]
        await interaction.response.send_message(f"{len(view.selected_item_ids)} item(ns) selecionado(s).", ephemeral=True)


class TreasureAdventureActionView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, party_user_ids: list[int], event: dict) -> None:
        super().__init__(timeout=600)
        self.controller = controller
        self.party_user_ids = party_user_ids
        if event.get("type") in {"combat", "mini_boss", "boss"}:
            self.add_item(TreasureCombatSkillSelect(controller))
        for action, label, style in self._button_specs(event):
            self.add_item(TreasureAdventureActionButton(controller, action, label, style))
        self.add_item(TreasureAdventureInventoryButton(controller))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id in self.party_user_ids:
            return True
        await interaction.response.send_message("Voce nao faz parte desta aventura.", ephemeral=True)
        return False

    @staticmethod
    def _button_specs(event: dict) -> list[tuple[str, str, discord.ButtonStyle]]:
        event_type = event.get("type")
        if event_type == "choice":
            choices = event.get("choices") or []
            return [
                (f"choose_path:{index}", choice["label"][:80], discord.ButtonStyle.primary)
                for index, choice in enumerate(choices[:3])
            ]
        if event_type in {"combat", "mini_boss", "boss"}:
            return [
                ("light_attack", "Ataque leve", discord.ButtonStyle.primary),
                ("heavy_attack", "Ataque pesado", discord.ButtonStyle.danger),
                ("flee", "Fugir", discord.ButtonStyle.secondary),
            ]
        if event_type == "trap":
            return [
                ("interact", "Examinar armadilha", discord.ButtonStyle.success),
                ("path", "Atravessar rapido", discord.ButtonStyle.secondary),
            ]
        if event_type == "loot":
            return [
                ("collect", "Coletar tesouro", discord.ButtonStyle.success),
                ("path", "Deixar para tras", discord.ButtonStyle.secondary),
            ]
        if event_type == "psychological":
            return [
                ("interact", "Encarar a visao", discord.ButtonStyle.primary),
                ("path", "Ignorar e avancar", discord.ButtonStyle.secondary),
            ]
        return [
            ("interact", "Investigar marcas", discord.ButtonStyle.primary),
            ("path", "Seguir adiante", discord.ButtonStyle.success),
        ]


class TreasureAdventureActionButton(discord.ui.Button):
    def __init__(
        self,
        controller: TreasureHuntCommands,
        action: str,
        label: str,
        style: discord.ButtonStyle,
    ) -> None:
        super().__init__(label=label, style=style)
        self.controller = controller
        self.action = action

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.perform_action_from_interaction(interaction, self.action)


class TreasureCombatSkillSelect(discord.ui.Select):
    def __init__(self, controller: TreasureHuntCommands) -> None:
        self.controller = controller
        options = [
            discord.SelectOption(
                label=skill["name"][:100],
                value=f"skill:{key}",
                description=skill["description"][:100],
            )
            for key, skill in controller.game_api.BASIC_SKILLS.items()
        ]
        super().__init__(
            placeholder="Escolha uma habilidade basica",
            options=options,
            min_values=1,
            max_values=1,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.perform_action_from_interaction(interaction, self.values[0])


class TreasureAdventureInventoryButton(discord.ui.Button):
    def __init__(self, controller: TreasureHuntCommands) -> None:
        super().__init__(label="Mochila", style=discord.ButtonStyle.secondary)
        self.controller = controller

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.open_adventure_inventory(interaction)


class TreasureAdventureInventoryView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, owner_id: int, inventory: list[TreasureItem]) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.owner_id = owner_id
        self.add_item(TreasureAdventureInventorySelect(controller, inventory))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Essa mochila pertence a outro aventureiro.", ephemeral=True)
        return False


class TreasureAdventureInventorySelect(discord.ui.Select):
    def __init__(self, controller: TreasureHuntCommands, inventory: list[TreasureItem]) -> None:
        self.controller = controller
        options = []
        for item in inventory[:25]:
            action = "remover" if item.status == "equipped" else "equipar"
            options.append(
                discord.SelectOption(
                    label=f"{action.title()}: {item.name}"[:100],
                    value=str(item.id),
                    description=f"{item.slot} | {item.rarity} | nivel {item.min_level}"[:100],
                )
            )
        super().__init__(placeholder="Equipar ou remover item", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.toggle_adventure_item(interaction, int(self.values[0]))


class TreasureCityView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Essa cidade esta aberta para outro aventureiro.", ephemeral=True)
        return False

    @discord.ui.button(label="Ferreiro", style=discord.ButtonStyle.secondary)
    async def blacksmith(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.controller.city_action(interaction, "blacksmith")

    @discord.ui.button(label="Templo", style=discord.ButtonStyle.success)
    async def temple(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.controller.city_action(interaction, "temple")

    @discord.ui.button(label="Taverna", style=discord.ButtonStyle.primary)
    async def tavern(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.controller.city_action(interaction, "tavern")

    @discord.ui.button(label="Mercado", style=discord.ButtonStyle.primary)
    async def market(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.controller.city_action(interaction, "market")


class TreasurePartyLobbyView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, result: GameResult) -> None:
        super().__init__(timeout=600)
        if result.session is None:
            raise ValueError("Party lobby view requires a treasure session.")
        self.controller = controller
        self.code = result.session.code
        self.owner_user_id = result.session.owner_user_id

    @discord.ui.button(label="Entrar na party", style=discord.ButtonStyle.success)
    async def join_party(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        try:
            result = await self.controller.game_api.join_coop_lobby(
                user_id=interaction.user.id,
                code=self.code,
            )
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        await interaction.response.edit_message(
            embed=self.controller._party_embed(result),
            view=TreasurePartyLobbyView(self.controller, result),
        )

    @discord.ui.button(label="Iniciar aventura", style=discord.ButtonStyle.primary)
    async def start_party(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(embed=error_embed("Este recurso so funciona em servidor."), ephemeral=True)
            return
        try:
            result = await self.controller.game_api.start_coop_lobby(
                user_id=interaction.user.id,
                code=self.code,
            )
        except TreasureHuntError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return
        await interaction.response.edit_message(
            embed=self.controller._result_embed(result),
            view=self.controller._adventure_view_from_result(result),
        )


class TreasureClassSelectView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.owner_id = owner_id
        options = [
            discord.SelectOption(label=key.title(), value=key, description=description[:100])
            for key, description in controller.game_api.CLASSES.items()
        ]
        self.add_item(TreasureClassSelect(controller, options))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Essa selecao pertence a outro aventureiro.", ephemeral=True)
        return False


class TreasureClassSelect(discord.ui.Select):
    def __init__(self, controller: TreasureHuntCommands, options: list[discord.SelectOption]) -> None:
        self.controller = controller
        super().__init__(placeholder="Escolha uma classe", options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.choose_class_from_interaction(interaction, self.values[0])


class TreasureGuildSelectView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.owner_id = owner_id
        options = [
            discord.SelectOption(label=guild["name"][:100], value=key, description=guild["description"][:100])
            for key, guild in controller.game_api.GUILDS.items()
        ]
        self.add_item(TreasureGuildSelect(controller, options))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Essa selecao pertence a outro aventureiro.", ephemeral=True)
        return False


class TreasureGuildSelect(discord.ui.Select):
    def __init__(self, controller: TreasureHuntCommands, options: list[discord.SelectOption]) -> None:
        self.controller = controller
        super().__init__(placeholder="Escolha uma guilda", options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.choose_guild_from_interaction(interaction, self.values[0])


class TreasureMarketView(discord.ui.View):
    def __init__(self, controller: TreasureHuntCommands, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Essa tela pertence a outro aventureiro.", ephemeral=True)
        return False

    @discord.ui.button(label="Vender item", style=discord.ButtonStyle.success)
    async def sell(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.send_modal(TreasureMarketSellModal(self.controller))

    @discord.ui.button(label="Comprar listagem", style=discord.ButtonStyle.primary)
    async def buy(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.send_modal(TreasureMarketBuyModal(self.controller))


class TreasureMarketSellModal(discord.ui.Modal, title="Vender item no mercado"):
    item_id = discord.ui.TextInput(label="ID do item", placeholder="Ex.: 12", max_length=12)
    price = discord.ui.TextInput(label="Preco em moedas principais", placeholder="Ex.: 500", max_length=12)

    def __init__(self, controller: TreasureHuntCommands) -> None:
        super().__init__()
        self.controller = controller

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            item_id = int(str(self.item_id.value).strip())
            price = int(str(self.price.value).strip())
        except ValueError:
            await interaction.response.send_message(embed=error_embed("Informe numeros validos."), ephemeral=True)
            return
        await self.controller.list_market_item_from_modal(interaction, item_id, price)


class TreasureMarketBuyModal(discord.ui.Modal, title="Comprar item do mercado"):
    listing_id = discord.ui.TextInput(label="ID da listagem", placeholder="Ex.: 3", max_length=12)

    def __init__(self, controller: TreasureHuntCommands) -> None:
        super().__init__()
        self.controller = controller

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            listing_id = int(str(self.listing_id.value).strip())
        except ValueError:
            await interaction.response.send_message(embed=error_embed("Informe um ID valido."), ephemeral=True)
            return
        await self.controller.buy_market_item_from_modal(interaction, listing_id)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(TreasureHuntCommands(bot))
