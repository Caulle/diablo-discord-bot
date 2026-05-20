from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TreasurePlayer:
    user_id: int
    level: int
    xp: int
    money: int
    sanity: int
    hp: int
    max_hp: int
    shield: int
    magic_resistance: int
    physical_damage: int
    magic_damage: int
    attack_speed: int
    crit_chance: int
    luck: int
    dexterity: int
    precision: int
    dodge: int
    class_key: str | None
    guild_key: str | None
    adventures_completed: int
    deaths: int
    reputation: int


@dataclass(frozen=True, slots=True)
class TreasureSession:
    id: int
    code: str
    guild_id: int
    owner_user_id: int
    mode: str
    status: str
    level: int
    biome: str
    stage_index: int
    total_stages: int
    clues: int
    party_user_ids: list[int]
    current_event: dict
    carried_item_ids: list[int]
    loot_item_ids: list[int]
    started_at: int | None
    created_at: int
    updated_at: int


@dataclass(frozen=True, slots=True)
class TreasureItem:
    id: int
    owner_user_id: int | None
    template_key: str
    name: str
    slot: str
    rarity: str
    min_level: int
    durability: int
    max_durability: int
    internal_value: int
    market_price: int | None
    is_cursed: bool
    attributes: dict
    effects: dict
    status: str
