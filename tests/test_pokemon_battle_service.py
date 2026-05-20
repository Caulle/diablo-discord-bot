from __future__ import annotations

import random
import unittest

from bot.models.pokemon_battle import (
    PokemonBattleAction,
    PokemonBattleMove,
    PokemonBattlePokemon,
    PokemonBattleSession,
    PokemonBattleSide,
    PokemonBattleState,
)
from bot.services.pokemon.battle_service import PokemonBattleService
from bot.services.pokemon.battle_session_service import PokemonBattleSessionService


class PokemonBattleServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = PokemonBattleService()

    def test_type_effectiveness_uses_game_chart(self) -> None:
        self.assertEqual(2.0, self.service.calculate_type_effectiveness("fire", ("grass",)))
        self.assertEqual(0.0, self.service.calculate_type_effectiveness("normal", ("ghost",)))

    def test_stab_damage_is_higher_than_non_stab(self) -> None:
        defender = _pokemon("Bulbasaur", ("grass",))
        fire_attacker = _pokemon("Charmander", ("fire",))
        normal_attacker = _pokemon("Eevee", ("normal",))
        move = _move("Flamethrower", "fire", 90)

        stab_damage, _ = self.service.calculate_damage(
            fire_attacker,
            defender,
            move,
            rng=random.Random(1),
        )
        non_stab_damage, _ = self.service.calculate_damage(
            normal_attacker,
            defender,
            move,
            rng=random.Random(1),
        )

        self.assertGreater(stab_damage, non_stab_damage)

    def test_run_turn_orders_by_priority_then_speed(self) -> None:
        quick = _move("Quick Attack", "normal", 40, priority=1)
        tackle = _move("Tackle", "normal", 40)
        fast = _pokemon("Fast", ("normal",), speed=120, moves=[quick])
        slow = _pokemon("Slow", ("normal",), speed=30, moves=[tackle])
        state = PokemonBattleState(
            sides=[
                PokemonBattleSide(1, "A", [fast]),
                PokemonBattleSide(2, "B", [slow]),
            ],
            field_size=1,
        )

        result = self.service.run_turn(
            state,
            [
                PokemonBattleAction(0, 0, "move", move_index=0, target_side_index=1, target_pokemon_index=0),
                PokemonBattleAction(1, 0, "move", move_index=0, target_side_index=0, target_pokemon_index=0),
            ],
            rng=random.Random(1),
        )

        self.assertEqual("Fast", result.hits[0].attacker_name)

    def test_2v2_can_target_second_slot(self) -> None:
        strong = _move("Strong Hit", "normal", 250)
        state = PokemonBattleState(
            sides=[
                PokemonBattleSide(1, "A", [_pokemon("A1", ("normal",), moves=[strong]), _pokemon("A2", ("normal",))]),
                PokemonBattleSide(2, "B", [_pokemon("B1", ("normal",)), _pokemon("B2", ("normal",), hp=20)]),
            ],
            field_size=2,
        )

        result = self.service.run_turn(
            state,
            [
                PokemonBattleAction(0, 0, "move", move_index=0, target_side_index=1, target_pokemon_index=1),
            ],
            rng=random.Random(1),
        )

        self.assertEqual("B2", result.hits[0].target_name)
        self.assertTrue(state.sides[1].active_pokemon[1].is_fainted)

    def test_fainted_pokemon_is_not_auto_replaced(self) -> None:
        strong = _move("Strong Hit", "normal", 250)
        state = PokemonBattleState(
            sides=[
                PokemonBattleSide(1, "A", [_pokemon("A1", ("normal",), moves=[strong])]),
                PokemonBattleSide(
                    2,
                    "B",
                    [_pokemon("B1", ("normal",), hp=20)],
                    bench_pokemon=[_pokemon("B2", ("normal",))],
                ),
            ],
            field_size=1,
        )

        result = self.service.run_turn(
            state,
            [PokemonBattleAction(0, 0, "move", move_index=0, target_side_index=1, target_pokemon_index=0)],
            rng=random.Random(1),
        )

        self.assertIsNone(result.winner_side_index)
        self.assertEqual("B1", state.sides[1].active_pokemon[0].name)
        self.assertTrue(state.sides[1].active_pokemon[0].is_fainted)
        self.assertEqual(["B2"], [pokemon.name for pokemon in state.sides[1].bench_pokemon])

    def test_switch_can_replace_fainted_active_pokemon(self) -> None:
        state = PokemonBattleState(
            sides=[
                PokemonBattleSide(1, "A", [_pokemon("A1", ("normal",))]),
                PokemonBattleSide(
                    2,
                    "B",
                    [_pokemon("B1", ("normal",), hp=0)],
                    bench_pokemon=[_pokemon("B2", ("normal",))],
                ),
            ],
            field_size=1,
        )

        self.service.run_turn(
            state,
            [PokemonBattleAction(1, 0, "switch", switch_bench_index=0)],
            rng=random.Random(1),
        )

        self.assertEqual("B2", state.sides[1].active_pokemon[0].name)
        self.assertEqual([], state.sides[1].bench_pokemon)

    def test_required_actions_prioritize_forced_switches(self) -> None:
        session_service = PokemonBattleSessionService(
            repository=None,
            battle_repository=None,
            data_service=None,
            battle_service=self.service,
        )
        session = PokemonBattleSession(
            id="test",
            guild_id=1,
            channel_id=10,
            result_channel_id=None,
            result_message_id=None,
            challenger_id=1,
            opponent_id=2,
            state=PokemonBattleState(
                sides=[
                    PokemonBattleSide(1, "A", [_pokemon("A1", ("normal",))]),
                    PokemonBattleSide(
                        2,
                        "B",
                        [_pokemon("B1", ("normal",), hp=0)],
                        bench_pokemon=[_pokemon("B2", ("normal",))],
                    ),
                ],
                field_size=1,
            ),
            is_started=True,
        )

        self.assertEqual({(1, 0)}, session_service.forced_switch_keys(session))
        self.assertEqual({(1, 0)}, session_service.required_action_keys(session))

    def test_team_size_limits_follow_battle_mode(self) -> None:
        self.assertEqual((6, 6), PokemonBattleSessionService.team_size_limits(1))
        self.assertEqual((2, 4), PokemonBattleSessionService.team_size_limits(2))
        self.assertEqual("exatamente 6", PokemonBattleSessionService.team_size_label(1))
        self.assertEqual("de 2 a 4", PokemonBattleSessionService.team_size_label(2))


def _move(name: str, type_name: str, power: int, *, priority: int = 0) -> PokemonBattleMove:
    return PokemonBattleMove(
        id=1,
        name=name,
        type_name=type_name,
        damage_class="physical",
        power=power,
        accuracy=100,
        priority=priority,
        pp=20,
        target="selected-pokemon",
    )


def _pokemon(
    name: str,
    types: tuple[str, ...],
    *,
    hp: int = 100,
    speed: int = 60,
    moves: list[PokemonBattleMove] | None = None,
) -> PokemonBattlePokemon:
    return PokemonBattlePokemon(
        capture_id=1,
        pokemon_id=1,
        name=name,
        level=50,
        types=types,
        max_hp=hp,
        current_hp=hp,
        attack=100,
        defense=80,
        special_attack=100,
        special_defense=80,
        speed=speed,
        moves=moves or [_move("Tackle", "normal", 40)],
    )


if __name__ == "__main__":
    unittest.main()
