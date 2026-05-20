from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PokemonSpecies:
    id: int
    name: str
    image_url: str
    rarity: str = "common"
    capture_rate: int | None = None
    is_legendary: bool = False
    is_mythical: bool = False
