from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class PokemonBattleMove:
    id: int
    name: str
    type_name: str
    damage_class: str
    power: int | None
    accuracy: int | None
    priority: int
    pp: int | None
    target: str
    effect: str | None = None


@dataclass(frozen=True, slots=True)
class PokemonBattleItem:
    id: int
    name: str
    category: str
    cost: int | None
    fling_power: int | None
    effect: str | None = None


@dataclass(slots=True)
class PokemonBattlePokemon:
    capture_id: int | None
    pokemon_id: int
    name: str
    level: int
    types: tuple[str, ...]
    max_hp: int
    current_hp: int
    attack: int
    defense: int
    special_attack: int
    special_defense: int
    speed: int
    moves: list[PokemonBattleMove] = field(default_factory=list)
    item: PokemonBattleItem | None = None

    @property
    def is_fainted(self) -> bool:
        return self.current_hp <= 0


@dataclass(slots=True)
class PokemonBattleSide:
    user_id: int
    display_name: str
    active_pokemon: list[PokemonBattlePokemon]
    bench_pokemon: list[PokemonBattlePokemon] = field(default_factory=list)

    @property
    def has_available_pokemon(self) -> bool:
        return any(not pokemon.is_fainted for pokemon in self.active_pokemon + self.bench_pokemon)

    def switch_with_bench(self, active_index: int, bench_index: int) -> PokemonBattlePokemon:
        incoming = self.bench_pokemon.pop(bench_index)
        outgoing = self.active_pokemon[active_index]
        self.active_pokemon[active_index] = incoming
        if not outgoing.is_fainted:
            self.bench_pokemon.append(outgoing)
        return incoming

    def auto_replace_fainted(self) -> list[str]:
        replacements: list[str] = []
        for active_index, pokemon in enumerate(list(self.active_pokemon)):
            if not pokemon.is_fainted:
                continue
            replacement_index = next(
                (
                    index
                    for index, bench_pokemon in enumerate(self.bench_pokemon)
                    if not bench_pokemon.is_fainted
                ),
                None,
            )
            if replacement_index is None:
                continue
            incoming = self.switch_with_bench(active_index, replacement_index)
            replacements.append(f"{self.display_name} enviou {incoming.name} para o campo.")
        return replacements


@dataclass(frozen=True, slots=True)
class PokemonBattleAction:
    side_index: int
    pokemon_index: int
    action_type: str
    move_index: int | None = None
    target_side_index: int | None = None
    target_pokemon_index: int | None = None
    item_name: str | None = None
    switch_bench_index: int | None = None


@dataclass(slots=True)
class PokemonBattleState:
    sides: list[PokemonBattleSide]
    field_size: int
    turn_number: int = 1


@dataclass(frozen=True, slots=True)
class PokemonBattleHit:
    attacker_name: str
    target_name: str
    move_name: str
    damage: int
    effectiveness: float
    missed: bool
    target_fainted: bool
    message: str


@dataclass(frozen=True, slots=True)
class PokemonBattleTurnResult:
    turn_number: int
    hits: list[PokemonBattleHit]
    winner_side_index: int | None
    events: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PokemonBattleSession:
    id: str
    guild_id: int
    channel_id: int
    result_channel_id: int | None
    result_message_id: int | None
    challenger_id: int
    opponent_id: int
    state: PokemonBattleState
    pending_actions: dict[tuple[int, int], PokemonBattleAction] = field(default_factory=dict)
    items_remaining: dict[int, dict[str, int]] = field(default_factory=dict)
    is_started: bool = False
    is_finished: bool = False

    def side_index_for_user(self, user_id: int) -> int | None:
        for index, side in enumerate(self.state.sides):
            if side.user_id == user_id:
                return index
        return None
