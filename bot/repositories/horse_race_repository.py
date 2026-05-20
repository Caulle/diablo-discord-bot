from __future__ import annotations

from bot.database.connection import Database
from bot.models.horse_race import HorseRaceProfile


class HorseRaceRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def ensure_profile(self, guild_id: int, user_id: int) -> HorseRaceProfile:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO horse_race_profiles (guild_id, user_id)
            VALUES (?, ?)
            """,
            (guild_id, user_id),
        )
        profile = await self.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Failed to ensure horse race profile.")
        return profile

    async def get_profile(self, guild_id: int, user_id: int) -> HorseRaceProfile | None:
        row = await self.database.fetchone(
            """
            SELECT guild_id, user_id, last_raced_at
            FROM horse_race_profiles
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        if row is None:
            return None

        return HorseRaceProfile(
            guild_id=row["guild_id"],
            user_id=row["user_id"],
            last_raced_at=row["last_raced_at"],
        )

    async def update_last_raced_at(self, guild_id: int, user_id: int, raced_at: int) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE horse_race_profiles
            SET last_raced_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (raced_at, guild_id, user_id),
        )
