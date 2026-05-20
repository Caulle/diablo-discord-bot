from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PokemonSpawnSettings:
    guild_id: int
    spawn_channel_id: int | None
    missed_spawn_cycles: int
    last_spawned_at: int | None
    check_interval_seconds: int = 300
    base_spawn_chance: int = 10
    spawn_chance_increment: int = 5
    min_seconds_between_spawns: int = 900
    capture_window_seconds: int = 180
    last_spawn_checked_at: int | None = None


@dataclass(frozen=True, slots=True)
class ActivePokemonSpawn:
    guild_id: int
    channel_id: int
    message_id: int
    pokemon_id: int
    pokemon_name: str
    image_url: str
    expires_at: int
