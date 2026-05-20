from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PokemonDollarAccount:
    user_id: int
    balance: int
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class PokemonSpeciesDust:
    user_id: int
    pokemon_id: int
    pokemon_name: str
    amount: int
    updated_at: int
