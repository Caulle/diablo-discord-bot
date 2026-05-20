from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class UserProfile:
    guild_id: int
    user_id: int
    description: str
    embed_color: int | None
    featured_pokemon_capture_id: int | None
    total_xp: int
    total_messages: int
    total_call_joins: int
    total_voice_seconds: int
    active_voice_started_at: int | None
    created_at: str
