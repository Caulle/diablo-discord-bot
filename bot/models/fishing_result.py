from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FishDefinition:
    emoji: str
    name: str
    value: int
    tier: str


@dataclass(frozen=True, slots=True)
class FishingCatch:
    fish: FishDefinition
    row_index: int


@dataclass(frozen=True, slots=True)
class FishingResult:
    grid: list[list[FishDefinition]]
    catches: list[FishingCatch]
    total_reward: int
    next_available_at: int
