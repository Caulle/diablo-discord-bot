from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PokemonTradeOffer:
    guild_id: int
    requester_id: int
    target_id: int
    requester_capture_id: int
    target_capture_id: int
    created_at: int
