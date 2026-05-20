from __future__ import annotations

import random

from bot.models.pokemon_battle import (
    PokemonBattleAction,
    PokemonBattleHit,
    PokemonBattleMove,
    PokemonBattlePokemon,
    PokemonBattleState,
    PokemonBattleTurnResult,
)


SUPER_EFFECTIVE: dict[str, set[str]] = {
    "normal": set(),
    "fire": {"grass", "ice", "bug", "steel"},
    "water": {"fire", "ground", "rock"},
    "electric": {"water", "flying"},
    "grass": {"water", "ground", "rock"},
    "ice": {"grass", "ground", "flying", "dragon"},
    "fighting": {"normal", "ice", "rock", "dark", "steel"},
    "poison": {"grass", "fairy"},
    "ground": {"fire", "electric", "poison", "rock", "steel"},
    "flying": {"grass", "fighting", "bug"},
    "psychic": {"fighting", "poison"},
    "bug": {"grass", "psychic", "dark"},
    "rock": {"fire", "ice", "flying", "bug"},
    "ghost": {"psychic", "ghost"},
    "dragon": {"dragon"},
    "dark": {"psychic", "ghost"},
    "steel": {"ice", "rock", "fairy"},
    "fairy": {"fighting", "dragon", "dark"},
}

NOT_VERY_EFFECTIVE: dict[str, set[str]] = {
    "normal": {"rock", "steel"},
    "fire": {"fire", "water", "rock", "dragon"},
    "water": {"water", "grass", "dragon"},
    "electric": {"electric", "grass", "dragon"},
    "grass": {"fire", "grass", "poison", "flying", "bug", "dragon", "steel"},
    "ice": {"fire", "water", "ice", "steel"},
    "fighting": {"poison", "flying", "psychic", "bug", "fairy"},
    "poison": {"poison", "ground", "rock", "ghost"},
    "ground": {"grass", "bug"},
    "flying": {"electric", "rock", "steel"},
    "psychic": {"psychic", "steel"},
    "bug": {"fire", "fighting", "poison", "flying", "ghost", "steel", "fairy"},
    "rock": {"fighting", "ground", "steel"},
    "ghost": {"dark"},
    "dragon": {"steel"},
    "dark": {"fighting", "dark", "fairy"},
    "steel": {"fire", "water", "electric", "steel"},
    "fairy": {"fire", "poison", "steel"},
}

IMMUNE: dict[str, set[str]] = {
    "normal": {"ghost"},
    "electric": {"ground"},
    "fighting": {"ghost"},
    "poison": {"steel"},
    "ground": {"flying"},
    "psychic": {"dark"},
    "ghost": {"normal"},
    "dragon": {"fairy"},
}


class PokemonBattleService:
    ITEM_HEALING = {
        "potion": 20,
        "super-potion": 50,
        "hyper-potion": 120,
        "max-potion": 999999,
    }

    def run_turn(
        self,
        state: PokemonBattleState,
        actions: list[PokemonBattleAction],
        *,
        rng: random.Random | None = None,
    ) -> PokemonBattleTurnResult:
        randomizer = rng or random.Random()
        current_turn = state.turn_number
        hits: list[PokemonBattleHit] = []
        events: list[str] = []

        for action in sorted(actions, key=lambda item: self._action_sort_key(state, item, randomizer), reverse=True):
            if action.action_type == "forfeit":
                state.sides[action.side_index].active_pokemon.clear()
                state.sides[action.side_index].bench_pokemon.clear()
                events.append(f"{state.sides[action.side_index].display_name} fugiu da batalha.")
                break
            if action.action_type == "switch":
                events.extend(self._apply_switch(state, action))
                continue
            if action.action_type == "item":
                events.extend(self._apply_item(state, action))
                continue
            if action.action_type == "move":
                hit = self._apply_move(state, action, randomizer)
                if hit is not None:
                    hits.append(hit)

        winner = self._winner_side_index(state)
        state.turn_number += 1
        return PokemonBattleTurnResult(
            turn_number=current_turn,
            hits=hits,
            winner_side_index=winner,
            events=events,
        )

    def calculate_type_effectiveness(self, move_type: str, defender_types: tuple[str, ...]) -> float:
        effectiveness = 1.0
        for defender_type in defender_types:
            if defender_type in IMMUNE.get(move_type, set()):
                effectiveness *= 0
            elif defender_type in SUPER_EFFECTIVE.get(move_type, set()):
                effectiveness *= 2
            elif defender_type in NOT_VERY_EFFECTIVE.get(move_type, set()):
                effectiveness *= 0.5
        return effectiveness

    def calculate_damage(
        self,
        attacker: PokemonBattlePokemon,
        defender: PokemonBattlePokemon,
        move: PokemonBattleMove,
        *,
        rng: random.Random | None = None,
    ) -> tuple[int, float]:
        if move.damage_class not in {"physical", "special"} or not move.power:
            return 0, 1.0

        effectiveness = self.calculate_type_effectiveness(move.type_name, defender.types)
        if effectiveness <= 0:
            return 0, effectiveness

        if move.damage_class == "physical":
            attack = max(1, attacker.attack)
            defense = max(1, defender.defense)
        else:
            attack = max(1, attacker.special_attack)
            defense = max(1, defender.special_defense)

        randomizer = rng or random.Random()
        base_damage = int((((2 * attacker.level / 5 + 2) * move.power * attack / defense) / 50) + 2)
        stab = 1.5 if move.type_name in attacker.types else 1.0
        random_factor = randomizer.uniform(0.85, 1.0)
        damage = int(base_damage * stab * effectiveness * random_factor)
        return max(1, damage), effectiveness

    def _apply_move(
        self,
        state: PokemonBattleState,
        action: PokemonBattleAction,
        rng: random.Random,
    ) -> PokemonBattleHit | None:
        attacker = self._get_active_pokemon(state, action.side_index, action.pokemon_index)
        if attacker is None or attacker.is_fainted:
            return None
        if action.move_index is None or action.move_index >= len(attacker.moves):
            return None

        move = attacker.moves[action.move_index]
        target = self._resolve_target(state, action)
        if target is None:
            return None

        if move.accuracy is not None and rng.randint(1, 100) > move.accuracy:
            return PokemonBattleHit(
                attacker_name=attacker.name,
                target_name=target.name,
                move_name=move.name,
                damage=0,
                effectiveness=1.0,
                missed=True,
                target_fainted=target.is_fainted,
                message=f"{attacker.name} usou {move.name}, mas errou.",
            )

        damage, effectiveness = self.calculate_damage(attacker, target, move, rng=rng)
        target.current_hp = max(0, target.current_hp - damage)
        message = f"{attacker.name} usou {move.name} em {target.name} e causou {damage} de dano."
        if effectiveness == 0:
            message = f"{attacker.name} usou {move.name}, mas nao afetou {target.name}."
        elif effectiveness >= 2:
            message += " Foi super efetivo."
        elif 0 < effectiveness < 1:
            message += " Nao foi muito efetivo."
        if target.is_fainted:
            message += f" {target.name} desmaiou."

        return PokemonBattleHit(
            attacker_name=attacker.name,
            target_name=target.name,
            move_name=move.name,
            damage=damage,
            effectiveness=effectiveness,
            missed=False,
            target_fainted=target.is_fainted,
            message=message,
        )

    def _apply_switch(self, state: PokemonBattleState, action: PokemonBattleAction) -> list[str]:
        side = state.sides[action.side_index]
        if action.switch_bench_index is None:
            return []
        if action.pokemon_index >= len(side.active_pokemon) or action.switch_bench_index >= len(side.bench_pokemon):
            return []
        active = side.active_pokemon[action.pokemon_index]
        incoming = side.switch_with_bench(action.pokemon_index, action.switch_bench_index)
        return [f"{side.display_name} trocou {active.name} por {incoming.name}."]

    def _apply_item(self, state: PokemonBattleState, action: PokemonBattleAction) -> list[str]:
        side = state.sides[action.side_index]
        target = self._get_active_pokemon(state, action.side_index, action.target_pokemon_index or 0)
        if target is None or target.is_fainted:
            return []
        item_name = action.item_name or "potion"
        heal_amount = self.ITEM_HEALING.get(item_name, self.ITEM_HEALING["potion"])
        healed = min(heal_amount, target.max_hp - target.current_hp)
        target.current_hp += healed
        item_label = item_name.replace("-", " ").title()
        return [f"{side.display_name} usou {item_label} em {target.name} e recuperou {healed} HP."]

    def _resolve_target(
        self,
        state: PokemonBattleState,
        action: PokemonBattleAction,
    ) -> PokemonBattlePokemon | None:
        if action.target_side_index is not None and action.target_pokemon_index is not None:
            target = self._get_active_pokemon(state, action.target_side_index, action.target_pokemon_index)
            if target is not None and not target.is_fainted:
                return target

        opposing_side_index = 1 if action.side_index == 0 else 0
        for pokemon in state.sides[opposing_side_index].active_pokemon:
            if not pokemon.is_fainted:
                return pokemon
        return None

    @staticmethod
    def _get_active_pokemon(
        state: PokemonBattleState,
        side_index: int | None,
        pokemon_index: int | None,
    ) -> PokemonBattlePokemon | None:
        if side_index is None or pokemon_index is None:
            return None
        if side_index >= len(state.sides):
            return None
        side = state.sides[side_index]
        if pokemon_index >= len(side.active_pokemon):
            return None
        return side.active_pokemon[pokemon_index]

    def _action_sort_key(
        self,
        state: PokemonBattleState,
        action: PokemonBattleAction,
        rng: random.Random,
    ) -> tuple[int, int, float]:
        pokemon = self._get_active_pokemon(state, action.side_index, action.pokemon_index)
        speed = pokemon.speed if pokemon is not None else 0
        priority = 0
        if action.action_type in {"switch", "item", "forfeit"}:
            priority = 6
        elif action.action_type == "move" and pokemon is not None and action.move_index is not None:
            if action.move_index < len(pokemon.moves):
                priority = pokemon.moves[action.move_index].priority
        return priority, speed, rng.random()

    @staticmethod
    def _winner_side_index(state: PokemonBattleState) -> int | None:
        alive_sides = [
            index
            for index, side in enumerate(state.sides)
            if side.has_available_pokemon
        ]
        if len(alive_sides) == 1:
            return alive_sides[0]
        return None
