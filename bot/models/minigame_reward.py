from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MinigameReward:
    source: str
    amount: int
    description: str
