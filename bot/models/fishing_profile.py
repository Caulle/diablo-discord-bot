from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FishingProfile:
    guild_id: int
    user_id: int
    has_upgraded_rod: bool
    has_harpoon: bool
    last_fished_at: int | None
    failed_fishing_attempts: int = 0
