from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Achievement:
    key: str
    name: str
    badge: str
    description: str


@dataclass(frozen=True, slots=True)
class UserAchievement:
    guild_id: int
    user_id: int
    achievement_key: str
    unlocked_at: int
