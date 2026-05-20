from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PokemonShopItem:
    key: str
    name: str
    description: str
    price: int
    kind: str


@dataclass(frozen=True, slots=True)
class PokemonUserItem:
    guild_id: int
    user_id: int
    item_key: str
    quantity: int


@dataclass(frozen=True, slots=True)
class PokemonUserMove:
    guild_id: int
    user_id: int
    capture_id: int
    move_name: str
