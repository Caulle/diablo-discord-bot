from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class HorseRaceProfile:
    guild_id: int
    user_id: int
    last_raced_at: int | None


@dataclass(frozen=True, slots=True)
class Horse:
    key: str
    name: str
    marker: str


@dataclass(frozen=True, slots=True)
class HorseRaceState:
    horses: list[Horse]
    positions: dict[str, int]
    finish_line: int
    chosen_horse_key: str
    bet_amount: int


@dataclass(frozen=True, slots=True)
class HorseRaceResult:
    winner: Horse
    chosen_horse: Horse
    bet_amount: int
    payout: int
    won: bool
