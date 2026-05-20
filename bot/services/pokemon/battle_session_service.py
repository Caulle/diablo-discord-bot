from __future__ import annotations

import asyncio
import logging
import re
import uuid

import discord

from bot.models.pokemon_battle import (
    PokemonBattleAction,
    PokemonBattlePokemon,
    PokemonBattleSession,
    PokemonBattleSide,
    PokemonBattleState,
    PokemonBattleTurnResult,
)
from bot.models.pokemon_capture import PokemonCapture
from bot.repositories.pokemon_battle_repository import PokemonBattleRepository
from bot.repositories.pokemon_repository import PokemonRepository
from bot.services.pokemon.battle_data_service import PokemonBattleDataService
from bot.services.pokemon.battle_service import PokemonBattleService


class PokemonBattleError(Exception):
    pass


class PokemonBattleSessionService:
    DEFAULT_ITEMS: dict[str, int] = {}
    TEAM_SIZE_LIMITS_BY_FIELD_SIZE = {
        1: (6, 6),
        2: (2, 4),
    }

    def __init__(
        self,
        *,
        repository: PokemonRepository,
        battle_repository: PokemonBattleRepository,
        data_service: PokemonBattleDataService,
        battle_service: PokemonBattleService,
    ) -> None:
        self.repository = repository
        self.battle_repository = battle_repository
        self.data_service = data_service
        self.battle_service = battle_service
        self.logger = logging.getLogger(self.__class__.__name__)
        self.sessions_by_id: dict[str, PokemonBattleSession] = {}
        self.sessions_by_channel_id: dict[int, str] = {}
        self.sessions_by_user_id: dict[int, str] = {}
        self._lock = asyncio.Lock()

    async def create_session(
        self,
        *,
        guild: discord.Guild,
        source_channel: discord.abc.GuildChannel,
        challenger: discord.Member,
        opponent: discord.Member,
        field_size: int,
    ) -> tuple[PokemonBattleSession, discord.TextChannel]:
        if field_size not in {1, 2}:
            raise PokemonBattleError("O modo precisa ser `1` para 1v1 ou `2` para 2v2.")
        if opponent.bot:
            raise PokemonBattleError("Nao da para batalhar contra bots.")
        if challenger.id == opponent.id:
            raise PokemonBattleError("Voce nao pode batalhar contra voce mesmo.")

        async with self._lock:
            if challenger.id in self.sessions_by_user_id:
                raise PokemonBattleError("Voce ja esta em uma batalha ativa.")
            if opponent.id in self.sessions_by_user_id:
                raise PokemonBattleError("Esse usuario ja esta em uma batalha ativa.")

            challenger_captures = await self.repository.list_user_captures(guild.id, challenger.id)
            opponent_captures = await self.repository.list_user_captures(guild.id, opponent.id)
            min_team_size, _ = self.team_size_limits(field_size)
            if len(challenger_captures) < min_team_size:
                raise PokemonBattleError(f"Voce precisa ter pelo menos {min_team_size} Pokemon(s) capturado(s).")
            if len(opponent_captures) < min_team_size:
                raise PokemonBattleError(f"{opponent.mention} precisa ter pelo menos {min_team_size} Pokemon(s).")

            challenger_items = await self.battle_repository.get_item_quantities(guild.id, challenger.id)
            opponent_items = await self.battle_repository.get_item_quantities(guild.id, opponent.id)

            battle_channel = await self._create_battle_channel(
                guild=guild,
                source_channel=source_channel,
                challenger=challenger,
                opponent=opponent,
            )
            session = PokemonBattleSession(
                id=uuid.uuid4().hex,
                guild_id=guild.id,
                channel_id=battle_channel.id,
                result_channel_id=None,
                result_message_id=None,
                challenger_id=challenger.id,
                opponent_id=opponent.id,
                state=PokemonBattleState(
                    sides=[
                        PokemonBattleSide(
                            user_id=challenger.id,
                            display_name=challenger.display_name,
                            active_pokemon=[],
                            bench_pokemon=[],
                        ),
                        PokemonBattleSide(
                            user_id=opponent.id,
                            display_name=opponent.display_name,
                            active_pokemon=[],
                            bench_pokemon=[],
                        ),
                    ],
                    field_size=field_size,
                ),
                items_remaining={
                    0: self._with_default_items(challenger_items),
                    1: self._with_default_items(opponent_items),
                },
            )
            self.sessions_by_id[session.id] = session
            self.sessions_by_channel_id[battle_channel.id] = session.id
            self.sessions_by_user_id[challenger.id] = session.id
            self.sessions_by_user_id[opponent.id] = session.id
            self.logger.info(
                "Created Pokemon battle session %s in guild %s between %s and %s (%sv%s)",
                session.id,
                guild.id,
                challenger.id,
                opponent.id,
                field_size,
                field_size,
            )
            return session, battle_channel

    async def validate_challenge_request(
        self,
        *,
        guild: discord.Guild,
        challenger: discord.Member,
        opponent: discord.Member,
        field_size: int,
    ) -> None:
        if field_size not in {1, 2}:
            raise PokemonBattleError("O modo precisa ser `1` para 1v1 ou `2` para 2v2.")
        if opponent.bot:
            raise PokemonBattleError("Nao da para batalhar contra bots.")
        if challenger.id == opponent.id:
            raise PokemonBattleError("Voce nao pode batalhar contra voce mesmo.")
        if challenger.id in self.sessions_by_user_id:
            raise PokemonBattleError("Voce ja esta em uma batalha ativa.")
        if opponent.id in self.sessions_by_user_id:
            raise PokemonBattleError("Esse usuario ja esta em uma batalha ativa.")

        challenger_captures = await self.repository.list_user_captures(guild.id, challenger.id)
        opponent_captures = await self.repository.list_user_captures(guild.id, opponent.id)
        min_team_size, _ = self.team_size_limits(field_size)
        if len(challenger_captures) < min_team_size:
            raise PokemonBattleError(f"Voce precisa ter pelo menos {min_team_size} Pokemon(s) capturado(s).")
        if len(opponent_captures) < min_team_size:
            raise PokemonBattleError(f"{opponent.mention} precisa ter pelo menos {min_team_size} Pokemon(s).")

    async def list_user_captures_for_session(
        self,
        session: PokemonBattleSession,
        user_id: int,
    ) -> list[PokemonCapture]:
        if session.side_index_for_user(user_id) is None:
            raise PokemonBattleError("Voce nao esta nesta batalha.")
        return await self.repository.list_user_captures(session.guild_id, user_id)

    async def submit_team_selection(
        self,
        session: PokemonBattleSession,
        *,
        user_id: int,
        capture_ids: list[int],
    ) -> bool:
        if session.is_finished:
            raise PokemonBattleError("Essa batalha ja terminou.")
        if session.is_started:
            raise PokemonBattleError("A batalha ja comecou.")

        side_index = session.side_index_for_user(user_id)
        if side_index is None:
            raise PokemonBattleError("Voce nao esta nesta batalha.")

        if len(capture_ids) != len(set(capture_ids)):
            raise PokemonBattleError("Escolha Pokemons diferentes para o time.")
        min_team_size, max_team_size = self.team_size_limits(session.state.field_size)
        if len(capture_ids) < min_team_size:
            raise PokemonBattleError(f"Escolha pelo menos {min_team_size} Pokemon(s).")
        if len(capture_ids) > max_team_size:
            raise PokemonBattleError(f"O time pode ter no maximo {max_team_size} Pokemons.")

        captures = await self.repository.list_user_captures(session.guild_id, user_id)
        captures_by_id = {capture.id: capture for capture in captures}
        selected_captures = [captures_by_id.get(capture_id) for capture_id in capture_ids]
        if any(capture is None for capture in selected_captures):
            raise PokemonBattleError("Um dos Pokemons escolhidos nao pertence a voce.")

        unlocked_moves = await self.battle_repository.get_unlocked_moves_by_capture(session.guild_id, user_id)
        active_pokemon, bench_pokemon = await self.data_service.build_team(
            [capture for capture in selected_captures if capture is not None],
            field_size=session.state.field_size,
            unlocked_moves_by_capture=unlocked_moves,
            max_team_size=max_team_size,
        )

        async with self._lock:
            if session.is_started:
                raise PokemonBattleError("A batalha ja comecou.")
            side = session.state.sides[side_index]
            side.active_pokemon = active_pokemon
            side.bench_pokemon = bench_pokemon
            self.logger.info(
                "Pokemon battle team selected session=%s guild=%s side=%s user=%s active=%s bench=%s",
                session.id,
                session.guild_id,
                side_index,
                user_id,
                [pokemon.name for pokemon in side.active_pokemon],
                [pokemon.name for pokemon in side.bench_pokemon],
            )

            if all(len(side.active_pokemon) >= session.state.field_size for side in session.state.sides):
                session.is_started = True
                return True
            return False

    async def submit_action(
        self,
        session: PokemonBattleSession,
        action: PokemonBattleAction,
    ) -> PokemonBattleTurnResult | None:
        if session.is_finished:
            raise PokemonBattleError("Essa batalha ja terminou.")
        if not session.is_started:
            raise PokemonBattleError("A batalha ainda nao comecou. Aguarde os dois jogadores escolherem o time.")

        async with self._lock:
            if action.action_type == "forfeit":
                result = self.battle_service.run_turn(session.state, [action])
                session.is_finished = True
                self._release_session(session)
                return result

            action_key = (action.side_index, action.pokemon_index)
            forced_switches = self.forced_switch_keys(session)
            if forced_switches and action.action_type != "switch":
                raise PokemonBattleError("Ha Pokemon desmaiado em campo. Resolva as trocas antes de atacar ou usar item.")
            if forced_switches and action_key not in forced_switches:
                raise PokemonBattleError("Escolha a troca do Pokemon desmaiado antes das outras acoes.")

            if action_key not in self.required_action_keys(session):
                raise PokemonBattleError("Esse Pokemon nao precisa de uma acao agora.")
            if action_key in session.pending_actions:
                raise PokemonBattleError("Essa acao ja foi escolhida para este Pokemon.")

            self._validate_action_payload(session, action, forced_switches=forced_switches)

            if action.action_type == "item":
                item_name = action.item_name or "potion"
                remaining = session.items_remaining[action.side_index].get(item_name, 0)
                if remaining <= 0:
                    raise PokemonBattleError("Voce nao tem mais esse item nesta batalha.")
                session.items_remaining[action.side_index][item_name] = remaining - 1
                await self.battle_repository.consume_item(
                    guild_id=session.guild_id,
                    user_id=session.state.sides[action.side_index].user_id,
                    item_key=item_name,
                    quantity=1,
                )

            session.pending_actions[action_key] = action
            selected, total = self.pending_count_for_side(session, action.side_index)
            self.logger.info(
                "Pokemon battle action queued session=%s guild=%s side=%s user=%s action=%s pending=%s/%s",
                session.id,
                session.guild_id,
                action.side_index,
                session.state.sides[action.side_index].user_id,
                self._action_summary(session, action),
                selected,
                total,
            )
            if not self.is_turn_ready(session):
                return None

            actions = list(session.pending_actions.values())
            session.pending_actions.clear()
            result = self.battle_service.run_turn(session.state, actions)
            self.logger.info(
                "Pokemon battle turn resolved session=%s guild=%s turn=%s actions=%s hits=%s events=%s winner_side=%s",
                session.id,
                session.guild_id,
                result.turn_number,
                [self._action_summary(session, action) for action in actions],
                [hit.message for hit in result.hits],
                result.events,
                result.winner_side_index,
            )
            if result.winner_side_index is not None:
                session.is_finished = True
                self._release_session(session)
            return result

    def get_session(self, session_id: str) -> PokemonBattleSession | None:
        return self.sessions_by_id.get(session_id)

    def get_session_by_channel_id(self, channel_id: int) -> PokemonBattleSession | None:
        session_id = self.sessions_by_channel_id.get(channel_id)
        if session_id is None:
            return None
        return self.sessions_by_id.get(session_id)

    def required_action_keys(self, session: PokemonBattleSession, side_index: int | None = None) -> set[tuple[int, int]]:
        forced_switches = self.forced_switch_keys(session)
        if forced_switches:
            if side_index is None:
                return forced_switches
            return {key for key in forced_switches if key[0] == side_index}
        return self.regular_action_keys(session, side_index)

    def forced_switch_keys(self, session: PokemonBattleSession, side_index: int | None = None) -> set[tuple[int, int]]:
        keys: set[tuple[int, int]] = set()
        for current_side_index, side in enumerate(session.state.sides):
            if side_index is not None and current_side_index != side_index:
                continue
            if not any(not pokemon.is_fainted for pokemon in side.bench_pokemon):
                continue
            for pokemon_index, pokemon in enumerate(side.active_pokemon):
                if pokemon.is_fainted:
                    keys.add((current_side_index, pokemon_index))
        return keys

    def regular_action_keys(self, session: PokemonBattleSession, side_index: int | None = None) -> set[tuple[int, int]]:
        keys: set[tuple[int, int]] = set()
        for current_side_index, side in enumerate(session.state.sides):
            if side_index is not None and current_side_index != side_index:
                continue
            for pokemon_index, pokemon in enumerate(side.active_pokemon):
                if not pokemon.is_fainted:
                    keys.add((current_side_index, pokemon_index))
        return keys

    def pending_count_for_side(self, session: PokemonBattleSession, side_index: int) -> tuple[int, int]:
        required = self.required_action_keys(session, side_index)
        selected = len(required.intersection(session.pending_actions.keys()))
        return selected, len(required)

    def is_turn_ready(self, session: PokemonBattleSession) -> bool:
        return self.required_action_keys(session).issubset(session.pending_actions.keys())

    @classmethod
    def team_size_limits(cls, field_size: int) -> tuple[int, int]:
        return cls.TEAM_SIZE_LIMITS_BY_FIELD_SIZE[field_size]

    @classmethod
    def min_team_size(cls, field_size: int) -> int:
        return cls.team_size_limits(field_size)[0]

    @classmethod
    def max_team_size(cls, field_size: int) -> int:
        return cls.team_size_limits(field_size)[1]

    @classmethod
    def team_size_label(cls, field_size: int) -> str:
        min_team_size, max_team_size = cls.team_size_limits(field_size)
        if min_team_size == max_team_size:
            return f"exatamente {max_team_size}"
        return f"de {min_team_size} a {max_team_size}"

    async def finish_and_schedule_cleanup(
        self,
        session: PokemonBattleSession,
        channel: discord.TextChannel,
        *,
        delay_seconds: int = 120,
    ) -> None:
        session.is_finished = True
        self._release_session(session)
        await asyncio.sleep(delay_seconds)
        try:
            await channel.delete(reason="Pokemon battle finished")
        except discord.HTTPException:
            self.logger.warning("Failed to delete Pokemon battle channel %s", channel.id, exc_info=True)

    async def close(self) -> None:
        await self.data_service.close()

    def _with_default_items(self, item_quantities: dict[str, int]) -> dict[str, int]:
        merged = dict(item_quantities)
        for item_key, quantity in self.DEFAULT_ITEMS.items():
            merged[item_key] = max(quantity, merged.get(item_key, 0))
        return merged

    async def _create_battle_channel(
        self,
        *,
        guild: discord.Guild,
        source_channel: discord.abc.GuildChannel,
        challenger: discord.Member,
        opponent: discord.Member,
    ) -> discord.TextChannel:
        bot_member = guild.me
        if bot_member is None:
            raise PokemonBattleError("Nao consegui identificar o bot neste servidor.")

        overwrites: dict[discord.Role | discord.Member, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            challenger: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
            ),
            opponent: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
            ),
            bot_member: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True,
                embed_links=True,
            ),
        }
        category = source_channel.category if isinstance(source_channel, discord.TextChannel) else None
        name = self._channel_name(challenger.display_name, opponent.display_name)
        try:
            return await guild.create_text_channel(
                name=name,
                category=category,
                overwrites=overwrites,
                reason="Pokemon private battle channel",
            )
        except discord.Forbidden as exc:
            raise PokemonBattleError("Preciso da permissao `Gerenciar Canais` para criar a arena privada.") from exc

    def _release_session(self, session: PokemonBattleSession) -> None:
        self.sessions_by_channel_id.pop(session.channel_id, None)
        self.sessions_by_user_id.pop(session.challenger_id, None)
        self.sessions_by_user_id.pop(session.opponent_id, None)

    def _validate_action_payload(
        self,
        session: PokemonBattleSession,
        action: PokemonBattleAction,
        *,
        forced_switches: set[tuple[int, int]],
    ) -> None:
        if action.side_index < 0 or action.side_index >= len(session.state.sides):
            raise PokemonBattleError("Lado de batalha invalido.")
        side = session.state.sides[action.side_index]
        if action.pokemon_index < 0 or action.pokemon_index >= len(side.active_pokemon):
            raise PokemonBattleError("Pokemon ativo invalido.")

        pokemon = side.active_pokemon[action.pokemon_index]
        if action.action_type == "move":
            if forced_switches:
                raise PokemonBattleError("Resolva as trocas forcadas antes de atacar.")
            if pokemon.is_fainted:
                raise PokemonBattleError("Pokemon desmaiado nao pode atacar.")
            if action.move_index is None or action.move_index < 0 or action.move_index >= len(pokemon.moves):
                raise PokemonBattleError("Ataque invalido para este Pokemon.")
            return

        if action.action_type == "item":
            if forced_switches:
                raise PokemonBattleError("Resolva as trocas forcadas antes de usar item.")
            if pokemon.is_fainted:
                raise PokemonBattleError("Pokemon desmaiado nao pode usar item.")
            if action.target_pokemon_index is None:
                raise PokemonBattleError("Escolha o alvo do item.")
            if action.target_pokemon_index < 0 or action.target_pokemon_index >= len(side.active_pokemon):
                raise PokemonBattleError("Alvo de item invalido.")
            target = side.active_pokemon[action.target_pokemon_index]
            if target.is_fainted:
                raise PokemonBattleError("Nao da para usar item em Pokemon desmaiado nesta versao.")
            return

        if action.action_type == "switch":
            if action.switch_bench_index is None:
                raise PokemonBattleError("Escolha qual Pokemon vai entrar.")
            if action.switch_bench_index < 0 or action.switch_bench_index >= len(side.bench_pokemon):
                raise PokemonBattleError("Pokemon do banco invalido.")
            incoming = side.bench_pokemon[action.switch_bench_index]
            if incoming.is_fainted:
                raise PokemonBattleError("Esse Pokemon do banco esta desmaiado.")
            return

        raise PokemonBattleError("Acao de batalha invalida.")

    @staticmethod
    def _action_summary(session: PokemonBattleSession, action: PokemonBattleAction) -> str:
        side = session.state.sides[action.side_index]
        pokemon_name = "desconhecido"
        if 0 <= action.pokemon_index < len(side.active_pokemon):
            pokemon_name = side.active_pokemon[action.pokemon_index].name
        if action.action_type == "move":
            move_name = "ataque invalido"
            if (
                0 <= action.pokemon_index < len(side.active_pokemon)
                and action.move_index is not None
                and 0 <= action.move_index < len(side.active_pokemon[action.pokemon_index].moves)
            ):
                move_name = side.active_pokemon[action.pokemon_index].moves[action.move_index].name
            return f"move:{pokemon_name}->{move_name}"
        if action.action_type == "switch":
            incoming_name = "banco invalido"
            if action.switch_bench_index is not None and 0 <= action.switch_bench_index < len(side.bench_pokemon):
                incoming_name = side.bench_pokemon[action.switch_bench_index].name
            return f"switch:{pokemon_name}->{incoming_name}"
        if action.action_type == "item":
            return f"item:{pokemon_name}->{action.item_name or 'potion'}"
        return action.action_type

    @staticmethod
    def _channel_name(first_name: str, second_name: str) -> str:
        raw_name = f"batalha-{first_name}-{second_name}".lower()
        normalized = re.sub(r"[^a-z0-9-]+", "-", raw_name)
        normalized = re.sub(r"-+", "-", normalized).strip("-")
        return normalized[:90] or "batalha-pokemon"
