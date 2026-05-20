from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands

from bot.models.pokemon_battle import PokemonBattleAction, PokemonBattleSession
from bot.repositories.pokemon_battle_repository import PokemonBattleRepository
from bot.repositories.pokemon_repository import PokemonRepository
from bot.services.pokemon.battle_data_service import PokemonBattleDataService
from bot.services.pokemon.battle_service import PokemonBattleService
from bot.services.pokemon.battle_session_service import (
    PokemonBattleError,
    PokemonBattleSessionService,
)
from bot.utils.messages import error_embed, success_embed


class PokemonBattleCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self.pending_challenge_users: set[tuple[int, int]] = set()
        self.battle_data_service = PokemonBattleDataService()
        self.session_service = PokemonBattleSessionService(
            repository=PokemonRepository(bot.database),
            battle_repository=PokemonBattleRepository(bot.database),
            data_service=self.battle_data_service,
            battle_service=PokemonBattleService(),
        )

    @commands.hybrid_command(
        name="batalha",
        aliases=["pokebattle"],
        description="Cria uma batalha Pokemon privada contra outro usuario.",
    )
    @commands.guild_only()
    async def battle(
        self,
        ctx: commands.Context,
        opponent: discord.Member,
        modo: int = 1,
    ) -> None:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        challenger_key = (ctx.guild.id, ctx.author.id)
        opponent_key = (ctx.guild.id, opponent.id)
        if challenger_key in self.pending_challenge_users or opponent_key in self.pending_challenge_users:
            await ctx.reply(embed=error_embed("Um dos jogadores ja possui um desafio de batalha pendente."))
            return

        try:
            await self.session_service.validate_challenge_request(
                guild=ctx.guild,
                challenger=ctx.author,
                opponent=opponent,
                field_size=modo,
            )
        except PokemonBattleError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        self.pending_challenge_users.add(challenger_key)
        self.pending_challenge_users.add(opponent_key)
        view = PokemonBattleChallengeView(
            controller=self,
            guild=ctx.guild,
            source_channel=ctx.channel,
            challenger=ctx.author,
            opponent=opponent,
            field_size=modo,
        )
        message = await ctx.reply(
            content=opponent.mention,
            embed=self._build_challenge_embed(ctx.author, opponent, modo),
            view=view,
        )
        view.message = message

    async def accept_challenge(
        self,
        interaction: discord.Interaction,
        *,
        guild: discord.Guild,
        source_channel: discord.abc.GuildChannel,
        challenger: discord.Member,
        opponent: discord.Member,
        field_size: int,
    ) -> None:
        await interaction.response.defer(thinking=True)
        self._release_pending_challenge(guild.id, challenger.id, opponent.id)

        try:
            session, channel = await self.session_service.create_session(
                guild=guild,
                source_channel=source_channel,
                challenger=challenger,
                opponent=opponent,
                field_size=field_size,
            )
        except PokemonBattleError as exc:
            await interaction.followup.send(embed=error_embed(str(exc)))
            return
        except Exception:
            self.logger.exception("Failed to create Pokemon battle in guild %s", guild.id)
            await interaction.followup.send(embed=error_embed("Nao consegui criar a batalha agora. Verifique logs/permissoes."))
            return

        if isinstance(interaction.message, discord.Message):
            session.result_channel_id = interaction.message.channel.id
            session.result_message_id = interaction.message.id
        if isinstance(interaction.message, discord.Message):
            await interaction.message.edit(
                embed=success_embed(
                    f"Desafio aceito. Arena privada criada em {channel.mention} para "
                    f"{challenger.mention} vs {opponent.mention}."
                ),
                view=None,
            )
        await interaction.followup.send(embed=success_embed(f"Arena privada criada em {channel.mention}."))
        await channel.send(
            content=f"{challenger.mention} {opponent.mention}",
            embed=self._build_team_setup_embed(session),
            view=PokemonBattleTeamSetupView(controller=self, session_id=session.id),
        )

    async def decline_challenge(
        self,
        interaction: discord.Interaction,
        *,
        guild_id: int,
        challenger_id: int,
        opponent_id: int,
    ) -> None:
        self._release_pending_challenge(guild_id, challenger_id, opponent_id)
        await interaction.response.edit_message(
            embed=error_embed("Desafio de batalha recusado."),
            view=None,
        )

    def _release_pending_challenge(self, guild_id: int, challenger_id: int, opponent_id: int) -> None:
        self.pending_challenge_users.discard((guild_id, challenger_id))
        self.pending_challenge_users.discard((guild_id, opponent_id))

    async def open_team_selector(
        self,
        interaction: discord.Interaction,
        session: PokemonBattleSession,
        *,
        page: int = 0,
    ) -> None:
        if session.is_started:
            await self._respond_ephemeral(interaction, "A batalha ja comecou.")
            return

        try:
            captures = await self.session_service.list_user_captures_for_session(session, interaction.user.id)
        except PokemonBattleError as exc:
            await self._respond_ephemeral(interaction, str(exc))
            return

        min_team_size = self.session_service.min_team_size(session.state.field_size)
        if len(captures) < min_team_size:
            await self._respond_ephemeral(
                interaction,
                f"Voce precisa ter pelo menos {min_team_size} Pokemon(s) capturado(s).",
            )
            return

        view = PokemonBattleTeamSelectView(
            controller=self,
            session_id=session.id,
            captures=captures,
            field_size=session.state.field_size,
            page=page,
        )
        team_size_label = self.session_service.team_size_label(session.state.field_size)
        message = (
            f"Escolha seu time privado. Selecione {team_size_label} Pokemon(s).\n"
            f"Os primeiros {session.state.field_size} selecionados entram em campo; o restante fica no banco."
        )
        if interaction.response.is_done():
            await interaction.followup.send(message, view=view, ephemeral=True)
        else:
            await interaction.response.send_message(message, view=view, ephemeral=True)

    async def submit_team_selection(
        self,
        interaction: discord.Interaction,
        session_id: str,
        capture_ids: list[int],
    ) -> None:
        session = self.session_service.get_session(session_id)
        if session is None:
            await self._finish_ephemeral_interaction(interaction, "Essa batalha nao esta mais ativa.")
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            started = await self.session_service.submit_team_selection(
                session,
                user_id=interaction.user.id,
                capture_ids=capture_ids,
            )
        except PokemonBattleError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
            return
        except Exception:
            self.logger.exception("Failed to submit Pokemon battle team for session %s", session.id)
            await interaction.followup.send("Nao consegui montar esse time agora.", ephemeral=True)
            return

        await interaction.followup.send("Time confirmado em segredo.", ephemeral=True)
        channel = self.bot.get_channel(session.channel_id)
        if not isinstance(channel, discord.TextChannel):
            return

        if not started:
            await channel.send(
                embed=discord.Embed(
                    description=f"**{interaction.user.display_name}** confirmou o time. Aguardando o outro jogador.",
                    color=discord.Color.dark_teal(),
                )
            )
            return

        await channel.send(
            embed=discord.Embed(
                title="Times confirmados",
                description="Os dois jogadores escolheram seus times. A batalha comecou.",
                color=discord.Color.gold(),
            )
        )
        await channel.send(
            embed=self._build_round_embed(session),
            view=PokemonBattleRoundView(controller=self, session_id=session.id, turn_number=session.state.turn_number),
        )

    async def open_attack_selector(
        self,
        interaction: discord.Interaction,
        session: PokemonBattleSession,
    ) -> None:
        side_index = session.side_index_for_user(interaction.user.id)
        if side_index is None:
            await self._respond_ephemeral(interaction, "Voce nao esta nesta batalha.")
            return
        if self.session_service.forced_switch_keys(session) and not self.session_service.forced_switch_keys(session, side_index):
            await self._respond_ephemeral(interaction, "Aguardando o adversario trocar Pokemon desmaiado.")
            return
        if self.session_service.forced_switch_keys(session, side_index):
            await self._respond_ephemeral(
                interaction,
                "Voce precisa trocar o Pokemon desmaiado antes de atacar.",
            )
            return

        pending_options = self._pending_active_options(session, side_index)
        if not pending_options:
            await self._respond_ephemeral(interaction, "Voce ja escolheu todas as acoes deste turno.")
            return
        if len(pending_options) == 1:
            pokemon_index = int(pending_options[0].value)
            await interaction.response.send_message(
                "Escolha o ataque:",
                view=PokemonBattleMoveSelectView(
                    controller=self,
                    session_id=session.id,
                    side_index=side_index,
                    pokemon_index=pokemon_index,
                ),
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            "Escolha qual Pokemon vai atacar:",
            view=PokemonBattleActiveSelectView(
                controller=self,
                session_id=session.id,
                side_index=side_index,
                action_kind="attack",
                options=pending_options,
            ),
            ephemeral=True,
        )

    async def open_item_selector(
        self,
        interaction: discord.Interaction,
        session: PokemonBattleSession,
    ) -> None:
        side_index = session.side_index_for_user(interaction.user.id)
        if side_index is None:
            await self._respond_ephemeral(interaction, "Voce nao esta nesta batalha.")
            return
        if self.session_service.forced_switch_keys(session) and not self.session_service.forced_switch_keys(session, side_index):
            await self._respond_ephemeral(interaction, "Aguardando o adversario trocar Pokemon desmaiado.")
            return
        if self.session_service.forced_switch_keys(session, side_index):
            await self._respond_ephemeral(
                interaction,
                "Voce precisa trocar o Pokemon desmaiado antes de usar item.",
            )
            return

        pending_options = self._pending_active_options(session, side_index)
        if not pending_options:
            await self._respond_ephemeral(interaction, "Voce ja escolheu todas as acoes deste turno.")
            return

        item_options = [
            discord.SelectOption(
                label=item_key.replace("-", " ").title(),
                value=item_key,
                description=f"Quantidade: {quantity}",
            )
            for item_key, quantity in sorted(session.items_remaining[side_index].items())
            if quantity > 0
        ]
        if not item_options:
            await self._respond_ephemeral(interaction, "Voce nao tem itens de batalha. Use `d_pokeloja` para comprar.")
            return

        source_pokemon_index = int(pending_options[0].value)
        await interaction.response.send_message(
            "Escolha o item que deseja usar:",
            view=PokemonBattleItemSelectView(
                controller=self,
                session_id=session.id,
                side_index=side_index,
                source_pokemon_index=source_pokemon_index,
                options=item_options,
            ),
            ephemeral=True,
        )

    async def open_switch_selector(
        self,
        interaction: discord.Interaction,
        session: PokemonBattleSession,
    ) -> None:
        side_index = session.side_index_for_user(interaction.user.id)
        if side_index is None:
            await self._respond_ephemeral(interaction, "Voce nao esta nesta batalha.")
            return
        if self.session_service.forced_switch_keys(session) and not self.session_service.forced_switch_keys(session, side_index):
            await self._respond_ephemeral(interaction, "Aguardando o adversario trocar Pokemon desmaiado.")
            return

        side = session.state.sides[side_index]
        if not any(not pokemon.is_fainted for pokemon in side.bench_pokemon):
            await self._respond_ephemeral(interaction, "Voce nao tem Pokemon no banco para trocar.")
            return

        pending_options = self._pending_active_options(session, side_index, allow_fainted=True)
        if not pending_options:
            await self._respond_ephemeral(interaction, "Voce ja escolheu todas as acoes deste turno.")
            return
        if len(pending_options) == 1:
            pokemon_index = int(pending_options[0].value)
            await self._send_bench_select(interaction, session, side_index, pokemon_index)
            return

        await interaction.response.send_message(
            "Escolha qual Pokemon ativo vai sair:",
            view=PokemonBattleActiveSelectView(
                controller=self,
                session_id=session.id,
                side_index=side_index,
                action_kind="switch",
                options=pending_options,
            ),
            ephemeral=True,
        )

    async def open_target_selector(
        self,
        interaction: discord.Interaction,
        session_id: str,
        side_index: int,
        pokemon_index: int,
        move_index: int,
    ) -> None:
        session = self.session_service.get_session(session_id)
        if session is None:
            await interaction.response.edit_message(content="Essa batalha nao esta mais ativa.", view=None)
            return

        target_side_index = 1 if side_index == 0 else 0
        options = self._active_options(session, target_side_index, only_alive=True)
        if not options:
            await interaction.response.edit_message(content="Nao ha alvos disponiveis.", view=None)
            return

        await interaction.response.edit_message(
            content="Escolha o alvo:",
            view=PokemonBattleTargetSelectView(
                controller=self,
                session_id=session_id,
                side_index=side_index,
                pokemon_index=pokemon_index,
                move_index=move_index,
                target_side_index=target_side_index,
                options=options,
            ),
        )

    async def submit_action(
        self,
        interaction: discord.Interaction,
        session_id: str,
        action: PokemonBattleAction,
        *,
        response_message: str = "Acao registrada. Aguardando o outro jogador.",
    ) -> None:
        session = self.session_service.get_session(session_id)
        if session is None:
            await self._finish_ephemeral_interaction(interaction, "Essa batalha nao esta mais ativa.")
            return

        try:
            result = await self.session_service.submit_action(session, action)
        except PokemonBattleError as exc:
            await self._finish_ephemeral_interaction(interaction, str(exc))
            return

        await self._finish_ephemeral_interaction(interaction, response_message)
        if result is None:
            await self._refresh_round_status(session)
            return

        channel = self.bot.get_channel(session.channel_id)
        if not isinstance(channel, discord.TextChannel):
            return

        await channel.send(embed=self._build_result_embed(session, result))
        if result.winner_side_index is not None:
            winner = session.state.sides[result.winner_side_index]
            final_embed = self._build_final_result_embed(
                session=session,
                winner_name=winner.display_name,
                result_lines=[*result.events, *(hit.message for hit in result.hits)],
            )
            await channel.send(embed=final_embed)
            await self._update_result_message(session, final_embed)
            asyncio.create_task(self.session_service.finish_and_schedule_cleanup(session, channel, delay_seconds=8))
            return

        await channel.send(
            embed=self._build_round_embed(session),
            view=PokemonBattleRoundView(controller=self, session_id=session.id, turn_number=session.state.turn_number),
        )

    async def forfeit(
        self,
        interaction: discord.Interaction,
        session: PokemonBattleSession,
    ) -> None:
        side_index = session.side_index_for_user(interaction.user.id)
        if side_index is None:
            await self._respond_ephemeral(interaction, "Voce nao esta nesta batalha.")
            return

        action = PokemonBattleAction(
            side_index=side_index,
            pokemon_index=0,
            action_type="forfeit",
        )
        await self.submit_action(
            interaction,
            session.id,
            action,
            response_message="Voce fugiu da batalha.",
        )

    async def _send_bench_select(
        self,
        interaction: discord.Interaction,
        session: PokemonBattleSession,
        side_index: int,
        pokemon_index: int,
    ) -> None:
        options = self._bench_options(session, side_index)
        if not options:
            await self._respond_or_edit_ephemeral(interaction, "Voce nao tem Pokemon disponivel no banco.")
            return

        view = PokemonBattleBenchSelectView(
            controller=self,
            session_id=session.id,
            side_index=side_index,
            pokemon_index=pokemon_index,
            options=options,
        )
        if interaction.response.is_done():
            await interaction.followup.send("Escolha quem vai entrar:", view=view, ephemeral=True)
        else:
            await interaction.response.send_message("Escolha quem vai entrar:", view=view, ephemeral=True)

    async def _refresh_round_status(self, session: PokemonBattleSession) -> None:
        channel = self.bot.get_channel(session.channel_id)
        if not isinstance(channel, discord.TextChannel):
            return
        selected_a, total_a = self.session_service.pending_count_for_side(session, 0)
        selected_b, total_b = self.session_service.pending_count_for_side(session, 1)
        await channel.send(
            embed=discord.Embed(
                description=(
                    f"Acoes registradas: "
                    f"**{session.state.sides[0].display_name}** {selected_a}/{total_a} | "
                    f"**{session.state.sides[1].display_name}** {selected_b}/{total_b}"
                ),
                color=discord.Color.dark_teal(),
            )
        )

    def _build_round_embed(self, session: PokemonBattleSession) -> discord.Embed:
        forced_switches = self.session_service.forced_switch_keys(session)
        extra_description = ""
        if forced_switches:
            extra_description = "\nHa Pokemon desmaiado em campo. Use **Trocar** antes das proximas acoes."
        embed = discord.Embed(
            title=f"Pokemon Battle - Turno {session.state.turn_number}",
            description=(
                f"Modo: **{session.state.field_size}v{session.state.field_size}**\n"
                "Cada Pokemon ativo precisa escolher uma acao por turno: atacar, usar item, trocar ou fugir."
                f"{extra_description}"
            ),
            color=discord.Color.blurple(),
        )
        for index, side in enumerate(session.state.sides):
            selected, total = self.session_service.pending_count_for_side(session, index)
            embed.add_field(
                name=f"{side.display_name} - acoes {selected}/{total}",
                value="\n".join(self._pokemon_status_line(pokemon) for pokemon in side.active_pokemon) or "Sem Pokemon ativo.",
                inline=False,
            )
            if side.bench_pokemon:
                bench = ", ".join(pokemon.name for pokemon in side.bench_pokemon if not pokemon.is_fainted)
                embed.add_field(name=f"Banco de {side.display_name}", value=bench or "Nenhum disponivel.", inline=False)
        embed.set_footer(text="O canal e privado para os dois jogadores. Batalhas ativas ficam em memoria.")
        return embed

    @staticmethod
    def _build_challenge_embed(
        challenger: discord.Member,
        opponent: discord.Member,
        field_size: int,
    ) -> discord.Embed:
        embed = discord.Embed(
            title="Desafio de batalha Pokemon",
            description=(
                f"{challenger.mention} desafiou {opponent.mention} para uma batalha "
                f"**{field_size}v{field_size}**.\n"
                "A arena privada so sera criada se o desafio for aceito."
            ),
            color=discord.Color.orange(),
        )
        embed.set_footer(text="O desafio expira em 2 minutos.")
        return embed

    def _build_team_setup_embed(self, session: PokemonBattleSession) -> discord.Embed:
        embed = discord.Embed(
            title="Preparacao da batalha Pokemon",
            description=(
                f"Modo: **{session.state.field_size}v{session.state.field_size}**\n"
                "Cada jogador deve clicar em **Escolher time**. A escolha e privada.\n"
                "A batalha so comeca quando os dois times forem confirmados."
            ),
            color=discord.Color.blurple(),
        )
        for side in session.state.sides:
            status = "Confirmado" if side.active_pokemon else "Aguardando escolha"
            embed.add_field(name=side.display_name, value=status, inline=True)
        return embed

    def _build_result_embed(self, session: PokemonBattleSession, result) -> discord.Embed:
        lines = [*result.events, *(hit.message for hit in result.hits)]
        embed = discord.Embed(
            title=f"Resultado do turno {result.turn_number}",
            description="\n".join(lines) if lines else "Nenhuma acao teve efeito.",
            color=discord.Color.orange(),
        )
        for side in session.state.sides:
            embed.add_field(
                name=side.display_name,
                value="\n".join(self._pokemon_status_line(pokemon) for pokemon in side.active_pokemon) or "Sem Pokemon ativo.",
                inline=False,
            )
        return embed

    def _build_final_result_embed(
        self,
        *,
        session: PokemonBattleSession,
        winner_name: str,
        result_lines: list[str],
    ) -> discord.Embed:
        embed = discord.Embed(
            title="Resultado da batalha Pokemon",
            description=(
                f"**{winner_name}** venceu a batalha.\n\n"
                + ("\n".join(result_lines[-6:]) if result_lines else "Batalha finalizada.")
            ),
            color=discord.Color.gold(),
        )
        for side in session.state.sides:
            active_names = [pokemon.name for pokemon in side.active_pokemon if not pokemon.is_fainted]
            bench_names = [pokemon.name for pokemon in side.bench_pokemon if not pokemon.is_fainted]
            remaining = active_names + bench_names
            embed.add_field(
                name=side.display_name,
                value=", ".join(remaining) if remaining else "Sem Pokemon restantes.",
                inline=False,
            )
        embed.set_footer(text="A arena privada foi encerrada.")
        return embed

    async def _update_result_message(self, session: PokemonBattleSession, embed: discord.Embed) -> None:
        if session.result_channel_id is None or session.result_message_id is None:
            return

        channel = self.bot.get_channel(session.result_channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return

        try:
            message = await channel.fetch_message(session.result_message_id)
            await message.edit(embed=embed, view=None)
        except discord.HTTPException:
            self.logger.warning(
                "Failed to update Pokemon battle result message %s in channel %s",
                session.result_message_id,
                session.result_channel_id,
                exc_info=True,
            )

    def _pending_active_options(
        self,
        session: PokemonBattleSession,
        side_index: int,
        *,
        allow_fainted: bool = False,
    ) -> list[discord.SelectOption]:
        required = self.session_service.required_action_keys(session, side_index)
        options: list[discord.SelectOption] = []
        for pokemon_index, pokemon in enumerate(session.state.sides[side_index].active_pokemon):
            if (side_index, pokemon_index) not in required:
                continue
            if (side_index, pokemon_index) in session.pending_actions:
                continue
            if pokemon.is_fainted and not allow_fainted:
                continue
            options.append(
                discord.SelectOption(
                    label=f"{pokemon_index + 1}. {pokemon.name}"[:100],
                    value=str(pokemon_index),
                    description=f"HP {pokemon.current_hp}/{pokemon.max_hp}",
                )
            )
        return options

    @staticmethod
    def _active_options(
        session: PokemonBattleSession,
        side_index: int,
        *,
        only_alive: bool,
    ) -> list[discord.SelectOption]:
        options: list[discord.SelectOption] = []
        for pokemon_index, pokemon in enumerate(session.state.sides[side_index].active_pokemon):
            if only_alive and pokemon.is_fainted:
                continue
            options.append(
                discord.SelectOption(
                    label=f"{pokemon_index + 1}. {pokemon.name}"[:100],
                    value=str(pokemon_index),
                    description=f"HP {pokemon.current_hp}/{pokemon.max_hp}",
                )
            )
        return options

    @staticmethod
    def _bench_options(session: PokemonBattleSession, side_index: int) -> list[discord.SelectOption]:
        options: list[discord.SelectOption] = []
        for bench_index, pokemon in enumerate(session.state.sides[side_index].bench_pokemon):
            if pokemon.is_fainted:
                continue
            options.append(
                discord.SelectOption(
                    label=pokemon.name[:100],
                    value=str(bench_index),
                    description=f"HP {pokemon.current_hp}/{pokemon.max_hp}",
                )
            )
        return options

    @staticmethod
    def _pokemon_status_line(pokemon) -> str:
        ratio = pokemon.current_hp / pokemon.max_hp if pokemon.max_hp else 0
        filled = max(0, min(10, round(ratio * 10)))
        bar = "█" * filled + "░" * (10 - filled)
        return f"**{pokemon.name}** `{bar}` {pokemon.current_hp}/{pokemon.max_hp} HP"

    async def _respond_ephemeral(self, interaction: discord.Interaction, message: str) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    async def _respond_or_edit_ephemeral(self, interaction: discord.Interaction, message: str) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    async def _finish_ephemeral_interaction(self, interaction: discord.Interaction, message: str) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
            return
        try:
            await interaction.response.edit_message(content=message, view=None)
        except discord.InteractionResponded:
            await interaction.followup.send(message, ephemeral=True)
        except discord.HTTPException:
            await interaction.response.send_message(message, ephemeral=True)


class PokemonBattleChallengeView(discord.ui.View):
    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        guild: discord.Guild,
        source_channel: discord.abc.GuildChannel,
        challenger: discord.Member,
        opponent: discord.Member,
        field_size: int,
    ) -> None:
        super().__init__(timeout=120)
        self.controller = controller
        self.guild = guild
        self.source_channel = source_channel
        self.challenger = challenger
        self.opponent = opponent
        self.field_size = field_size
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.opponent.id:
            return True
        await interaction.response.send_message(
            "Apenas o usuario desafiado pode aceitar ou recusar essa batalha.",
            ephemeral=True,
        )
        return False

    async def on_timeout(self) -> None:
        self.controller._release_pending_challenge(
            self.guild.id,
            self.challenger.id,
            self.opponent.id,
        )
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(
                    embed=error_embed("Desafio de batalha expirado."),
                    view=self,
                )
            except discord.HTTPException:
                self.controller.logger.warning("Failed to expire Pokemon battle challenge message", exc_info=True)

    @discord.ui.button(label="Aceitar", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        for child in self.children:
            child.disabled = True
        await self.controller.accept_challenge(
            interaction,
            guild=self.guild,
            source_channel=self.source_channel,
            challenger=self.challenger,
            opponent=self.opponent,
            field_size=self.field_size,
        )

    @discord.ui.button(label="Recusar", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        for child in self.children:
            child.disabled = True
        await self.controller.decline_challenge(
            interaction,
            guild_id=self.guild.id,
            challenger_id=self.challenger.id,
            opponent_id=self.opponent.id,
        )


class PokemonBattleTeamSetupView(discord.ui.View):
    def __init__(self, *, controller: PokemonBattleCommands, session_id: str) -> None:
        super().__init__(timeout=900)
        self.controller = controller
        self.session_id = session_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        session = self.controller.session_service.get_session(self.session_id)
        if session is None or session.is_finished:
            await interaction.response.send_message("Essa batalha nao esta mais ativa.", ephemeral=True)
            return False
        if session.is_started:
            await interaction.response.send_message("A batalha ja comecou.", ephemeral=True)
            return False
        if session.side_index_for_user(interaction.user.id) is None:
            await interaction.response.send_message("Apenas os jogadores desta batalha podem escolher time.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Escolher time", style=discord.ButtonStyle.primary)
    async def choose_team(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = self.controller.session_service.get_session(self.session_id)
        if session is not None:
            await self.controller.open_team_selector(interaction, session)


class PokemonBattleTeamSelectView(discord.ui.View):
    PAGE_SIZE = 25
    _UNSET = object()

    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        session_id: str,
        captures,
        field_size: int,
        selected_capture_ids: list[int] | None = None,
        pending_page_selected_ids: list[int] | None = None,
        page: int = 0,
    ) -> None:
        super().__init__(timeout=180)
        self.controller = controller
        self.session_id = session_id
        self.captures = captures
        self.field_size = field_size
        self.selected_capture_ids = list(selected_capture_ids or [])
        self.pending_page_selected_ids = list(pending_page_selected_ids) if pending_page_selected_ids is not None else None
        self.min_team_size = PokemonBattleSessionService.min_team_size(field_size)
        self.max_team_size = PokemonBattleSessionService.max_team_size(field_size)
        self.total_pages = max(1, (len(captures) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page = min(max(0, page), self.total_pages - 1)
        start = self.page * self.PAGE_SIZE
        page_captures = captures[start : start + self.PAGE_SIZE]
        max_values = min(self.max_team_size, len(page_captures))
        display_selected_ids = set(self._display_selected_ids())
        self.add_item(
            PokemonBattleTeamSelect(
                controller=controller,
                session_id=session_id,
                field_size=field_size,
                options=[
                    discord.SelectOption(
                        label=capture.pokemon_name[:100],
                        value=str(capture.id),
                        description=f"ID {capture.id}",
                        default=capture.id in display_selected_ids,
                    )
                    for capture in page_captures
                ],
                max_values=max_values,
            )
        )
        self.add_item(
            PokemonBattleTeamConfirmButton(
                has_pending_page_selection=self.has_pending_page_selection,
                disabled=not self.has_pending_page_selection and not self.can_confirm,
                row=1,
            )
        )
        if self.total_pages > 1:
            has_pending = self.has_pending_page_selection
            self.add_item(
                PokemonBattleTeamPageButton(
                    controller,
                    session_id,
                    captures,
                    field_size,
                    selected_capture_ids=self.selected_capture_ids,
                    page=self.page - 1,
                    disabled=self.page == 0 or has_pending,
                )
            )
            self.add_item(
                PokemonBattleTeamPageButton(
                    controller,
                    session_id,
                    captures,
                    field_size,
                    selected_capture_ids=self.selected_capture_ids,
                    page=self.page + 1,
                    disabled=self.page >= self.total_pages - 1 or has_pending,
                    next_page=True,
                )
            )

    @property
    def can_confirm(self) -> bool:
        return self.min_team_size <= len(self.selected_capture_ids) <= self.max_team_size

    @property
    def message_content(self) -> str:
        selected_names = [
            capture.pokemon_name
            for capture in self.captures
            if capture.id in self.selected_capture_ids
        ]
        selected_summary = ", ".join(selected_names) if selected_names else "nenhum"
        pending_text = ""
        if self.has_pending_page_selection:
            pending_text = (
                f"\nPendente nesta pagina: {len(self.pending_page_selected_ids or [])} Pokemon(s). "
                "Confirme esta pagina antes de avancar."
            )
        team_size_label = PokemonBattleSessionService.team_size_label(self.field_size)
        return (
            f"Escolha seu time privado. Selecione {team_size_label} Pokemon(s).\n"
            f"Selecionados ({len(self.selected_capture_ids)}/{self.max_team_size}): {selected_summary}\n"
            f"Pagina {self.page + 1}/{self.total_pages}."
            f"{pending_text}"
        )

    def rebuild(
        self,
        *,
        selected_capture_ids: list[int] | None = None,
        pending_page_selected_ids: list[int] | None | object = _UNSET,
        page: int | None = None,
    ) -> "PokemonBattleTeamSelectView":
        return PokemonBattleTeamSelectView(
            controller=self.controller,
            session_id=self.session_id,
            captures=self.captures,
            field_size=self.field_size,
            selected_capture_ids=self.selected_capture_ids if selected_capture_ids is None else selected_capture_ids,
            pending_page_selected_ids=(
                self.pending_page_selected_ids
                if pending_page_selected_ids is self._UNSET
                else pending_page_selected_ids
            ),
            page=self.page if page is None else page,
        )

    @property
    def has_pending_page_selection(self) -> bool:
        return self.pending_page_selected_ids is not None

    def _page_capture_ids(self) -> set[int]:
        start = self.page * self.PAGE_SIZE
        page_captures = self.captures[start : start + self.PAGE_SIZE]
        return {capture.id for capture in page_captures}

    def _display_selected_ids(self) -> list[int]:
        if self.pending_page_selected_ids is None:
            return list(self.selected_capture_ids)
        page_capture_ids = self._page_capture_ids()
        selected_ids = [
            capture_id
            for capture_id in self.selected_capture_ids
            if capture_id not in page_capture_ids
        ]
        selected_ids.extend(self.pending_page_selected_ids)
        return selected_ids

    def _commit_pending_page_selection(self) -> list[int]:
        if self.pending_page_selected_ids is None:
            return list(self.selected_capture_ids)
        page_capture_ids = self._page_capture_ids()
        selected_ids = [
            capture_id
            for capture_id in self.selected_capture_ids
            if capture_id not in page_capture_ids
        ]
        selected_ids.extend(self.pending_page_selected_ids)
        return selected_ids


class PokemonBattleTeamSelect(discord.ui.Select):
    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        session_id: str,
        field_size: int,
        options: list[discord.SelectOption],
        max_values: int,
    ) -> None:
        self.controller = controller
        self.session_id = session_id
        super().__init__(
            placeholder="Escolha seu time",
            min_values=0,
            max_values=max_values,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, PokemonBattleTeamSelectView):
            await interaction.response.send_message("Nao consegui atualizar essa selecao agora.", ephemeral=True)
            return

        current_page_ids = {int(option.value) for option in self.options}
        preserved_ids = [
            capture_id
            for capture_id in view.selected_capture_ids
            if capture_id not in current_page_ids
        ]
        selected_ids = [int(value) for value in self.values]
        next_selection = preserved_ids + selected_ids
        max_team_size = PokemonBattleSessionService.max_team_size(view.field_size)
        if len(next_selection) > max_team_size:
            await interaction.response.send_message(
                f"O time pode ter no maximo {max_team_size} Pokemons. Desmarque algum antes de adicionar outro.",
                ephemeral=True,
            )
            return

        next_view = view.rebuild(pending_page_selected_ids=selected_ids)
        await interaction.response.edit_message(
            content=next_view.message_content,
            view=next_view,
        )


class PokemonBattleTeamConfirmButton(discord.ui.Button):
    def __init__(self, *, has_pending_page_selection: bool, disabled: bool, row: int) -> None:
        super().__init__(
            label="Confirmar selecao" if has_pending_page_selection else "Confirmar time",
            style=discord.ButtonStyle.success,
            disabled=disabled,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, PokemonBattleTeamSelectView):
            await interaction.response.send_message("Nao consegui confirmar esse time agora.", ephemeral=True)
            return

        if view.has_pending_page_selection:
            next_view = view.rebuild(
                selected_capture_ids=view._commit_pending_page_selection(),
                pending_page_selected_ids=None,
            )
            await interaction.response.edit_message(content=next_view.message_content, view=next_view)
            return

        await view.controller.submit_team_selection(
            interaction,
            view.session_id,
            view.selected_capture_ids,
        )


class PokemonBattleTeamPageButton(discord.ui.Button):
    def __init__(
        self,
        controller: PokemonBattleCommands,
        session_id: str,
        captures,
        field_size: int,
        *,
        selected_capture_ids: list[int],
        page: int,
        disabled: bool,
        next_page: bool = False,
    ) -> None:
        self.controller = controller
        self.session_id = session_id
        self.captures = captures
        self.field_size = field_size
        self.selected_capture_ids = selected_capture_ids
        self.page = page
        super().__init__(
            label="Proxima" if next_page else "Anterior",
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = PokemonBattleTeamSelectView(
            controller=self.controller,
            session_id=self.session_id,
            captures=self.captures,
            field_size=self.field_size,
            selected_capture_ids=self.selected_capture_ids,
            page=self.page,
        )
        await interaction.response.edit_message(content=view.message_content, view=view)


class PokemonBattleRoundView(discord.ui.View):
    def __init__(self, *, controller: PokemonBattleCommands, session_id: str, turn_number: int) -> None:
        super().__init__(timeout=900)
        self.controller = controller
        self.session_id = session_id
        self.turn_number = turn_number

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        session = self.controller.session_service.get_session(self.session_id)
        if session is None or session.is_finished:
            await interaction.response.send_message("Essa batalha nao esta mais ativa.", ephemeral=True)
            return False
        if not session.is_started:
            await interaction.response.send_message("A batalha ainda nao comecou.", ephemeral=True)
            return False
        if session.state.turn_number != self.turn_number:
            await interaction.response.send_message("Esse turno ja passou. Use a mensagem mais recente.", ephemeral=True)
            return False
        if session.side_index_for_user(interaction.user.id) is None:
            await interaction.response.send_message("Apenas os jogadores desta batalha podem usar estes botoes.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Atacar", style=discord.ButtonStyle.primary)
    async def attack(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = self.controller.session_service.get_session(self.session_id)
        if session is not None:
            await self.controller.open_attack_selector(interaction, session)

    @discord.ui.button(label="Item", style=discord.ButtonStyle.secondary)
    async def item(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = self.controller.session_service.get_session(self.session_id)
        if session is not None:
            await self.controller.open_item_selector(interaction, session)

    @discord.ui.button(label="Trocar", style=discord.ButtonStyle.secondary)
    async def switch(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = self.controller.session_service.get_session(self.session_id)
        if session is not None:
            await self.controller.open_switch_selector(interaction, session)

    @discord.ui.button(label="Fugir", style=discord.ButtonStyle.danger)
    async def forfeit(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = self.controller.session_service.get_session(self.session_id)
        if session is not None:
            await self.controller.forfeit(interaction, session)


class PokemonBattleActiveSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        action_kind: str,
        options: list[discord.SelectOption],
    ) -> None:
        super().__init__(timeout=180)
        self.add_item(PokemonBattleActiveSelect(controller, session_id, side_index, action_kind, options))


class PokemonBattleActiveSelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        action_kind: str,
        options: list[discord.SelectOption],
    ) -> None:
        self.controller = controller
        self.session_id = session_id
        self.side_index = side_index
        self.action_kind = action_kind
        super().__init__(placeholder="Escolha o Pokemon ativo", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        session = self.controller.session_service.get_session(self.session_id)
        if session is None:
            await interaction.response.edit_message(content="Essa batalha nao esta mais ativa.", view=None)
            return
        pokemon_index = int(self.values[0])
        if self.action_kind == "attack":
            await interaction.response.edit_message(
                content="Escolha o ataque:",
                view=PokemonBattleMoveSelectView(
                    controller=self.controller,
                    session_id=self.session_id,
                    side_index=self.side_index,
                    pokemon_index=pokemon_index,
                ),
            )
            return
        await self.controller._send_bench_select(interaction, session, self.side_index, pokemon_index)


class PokemonBattleMoveSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        pokemon_index: int,
    ) -> None:
        super().__init__(timeout=180)
        session = controller.session_service.get_session(session_id)
        options: list[discord.SelectOption] = []
        if session is not None:
            pokemon = session.state.sides[side_index].active_pokemon[pokemon_index]
            for index, move in enumerate(pokemon.moves):
                options.append(
                    discord.SelectOption(
                        label=move.name[:100],
                        value=str(index),
                        description=f"{move.type_name} | {move.damage_class} | poder {move.power or 0}",
                    )
                )
        self.add_item(PokemonBattleMoveSelect(controller, session_id, side_index, pokemon_index, options))


class PokemonBattleMoveSelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        pokemon_index: int,
        options: list[discord.SelectOption],
    ) -> None:
        self.controller = controller
        self.session_id = session_id
        self.side_index = side_index
        self.pokemon_index = pokemon_index
        super().__init__(placeholder="Escolha o ataque", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.controller.open_target_selector(
            interaction,
            self.session_id,
            self.side_index,
            self.pokemon_index,
            int(self.values[0]),
        )


class PokemonBattleTargetSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        pokemon_index: int,
        move_index: int,
        target_side_index: int,
        options: list[discord.SelectOption],
    ) -> None:
        super().__init__(timeout=180)
        self.add_item(
            PokemonBattleTargetSelect(
                controller,
                session_id,
                side_index,
                pokemon_index,
                move_index,
                target_side_index,
                options,
            )
        )


class PokemonBattleTargetSelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        pokemon_index: int,
        move_index: int,
        target_side_index: int,
        options: list[discord.SelectOption],
    ) -> None:
        self.controller = controller
        self.session_id = session_id
        self.side_index = side_index
        self.pokemon_index = pokemon_index
        self.move_index = move_index
        self.target_side_index = target_side_index
        super().__init__(placeholder="Escolha o alvo", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        action = PokemonBattleAction(
            side_index=self.side_index,
            pokemon_index=self.pokemon_index,
            action_type="move",
            move_index=self.move_index,
            target_side_index=self.target_side_index,
            target_pokemon_index=int(self.values[0]),
        )
        await self.controller.submit_action(interaction, self.session_id, action)


class PokemonBattleItemSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        source_pokemon_index: int,
        options: list[discord.SelectOption],
    ) -> None:
        super().__init__(timeout=180)
        self.add_item(
            PokemonBattleItemSelect(
                controller,
                session_id,
                side_index,
                source_pokemon_index,
                options,
            )
        )


class PokemonBattleItemSelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        source_pokemon_index: int,
        options: list[discord.SelectOption],
    ) -> None:
        self.controller = controller
        self.session_id = session_id
        self.side_index = side_index
        self.source_pokemon_index = source_pokemon_index
        super().__init__(placeholder="Escolha o item", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        session = self.controller.session_service.get_session(self.session_id)
        if session is None:
            await interaction.response.edit_message(content="Essa batalha nao esta mais ativa.", view=None)
            return

        target_options = self.controller._active_options(session, self.side_index, only_alive=True)
        await interaction.response.edit_message(
            content="Escolha quem vai receber o item:",
            view=PokemonBattleItemTargetSelectView(
                controller=self.controller,
                session_id=self.session_id,
                side_index=self.side_index,
                source_pokemon_index=self.source_pokemon_index,
                item_key=self.values[0],
                options=target_options,
            ),
        )


class PokemonBattleItemTargetSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        source_pokemon_index: int,
        item_key: str,
        options: list[discord.SelectOption],
    ) -> None:
        super().__init__(timeout=180)
        self.add_item(
            PokemonBattleItemTargetSelect(
                controller,
                session_id,
                side_index,
                source_pokemon_index,
                item_key,
                options,
            )
        )


class PokemonBattleItemTargetSelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        source_pokemon_index: int,
        item_key: str,
        options: list[discord.SelectOption],
    ) -> None:
        self.controller = controller
        self.session_id = session_id
        self.side_index = side_index
        self.source_pokemon_index = source_pokemon_index
        self.item_key = item_key
        super().__init__(placeholder="Escolha o alvo do item", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        action = PokemonBattleAction(
            side_index=self.side_index,
            pokemon_index=self.source_pokemon_index,
            action_type="item",
            item_name=self.item_key,
            target_side_index=self.side_index,
            target_pokemon_index=int(self.values[0]),
        )
        await self.controller.submit_action(interaction, self.session_id, action)


class PokemonBattleBenchSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        pokemon_index: int,
        options: list[discord.SelectOption],
    ) -> None:
        super().__init__(timeout=180)
        self.add_item(PokemonBattleBenchSelect(controller, session_id, side_index, pokemon_index, options))


class PokemonBattleBenchSelect(discord.ui.Select):
    def __init__(
        self,
        controller: PokemonBattleCommands,
        session_id: str,
        side_index: int,
        pokemon_index: int,
        options: list[discord.SelectOption],
    ) -> None:
        self.controller = controller
        self.session_id = session_id
        self.side_index = side_index
        self.pokemon_index = pokemon_index
        super().__init__(placeholder="Escolha quem entra", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        action = PokemonBattleAction(
            side_index=self.side_index,
            pokemon_index=self.pokemon_index,
            action_type="switch",
            switch_bench_index=int(self.values[0]),
        )
        await self.controller.submit_action(
            interaction,
            self.session_id,
            action,
            response_message="Troca registrada. Aguardando as outras acoes.",
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PokemonBattleCommands(bot))
