from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EconomyAccount:
    guild_id: int
    user_id: int
    balance: int
    last_daily_at: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class EconomyTransaction:
    id: int
    guild_id: int
    user_id: int
    amount: int
    balance_after: int
    source: str
    description: str
    created_at: int
