from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PokemonCapture:
    id: int
    guild_id: int
    user_id: int
    pokemon_id: int
    pokemon_name: str
    image_url: str
    captured_at: int
    rarity: str = "common"
    is_shiny: bool = False
