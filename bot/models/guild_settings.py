from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GuildSettings:
    guild_id: int
    prefix: str
    command_channel_id: int | None
    log_channel_id: int | None
    auto_role_id: int | None
    dj_role_id: int | None
    created_at: str
