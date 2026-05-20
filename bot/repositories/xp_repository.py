from __future__ import annotations

from typing import Any

from bot.database.connection import Database
from bot.repositories.season_repository import SeasonRepository
from bot.services.seasons.season_service import SeasonService


class XpRepository:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.season_repository = SeasonRepository(database)

    async def ensure_profile(self, guild_id: int, user_id: int) -> None:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO user_profiles (guild_id, user_id)
            VALUES (?, ?)
            """,
            (guild_id, user_id),
        )

    async def get_last_message_xp_at(self, guild_id: int, user_id: int) -> int | None:
        row = await self.database.fetchone(
            """
            SELECT last_message_xp_at
            FROM user_profiles
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        if row is None:
            return None
        return row["last_message_xp_at"]

    async def add_message_xp(
        self,
        guild_id: int,
        user_id: int,
        xp_amount: int,
        awarded_at: int,
    ) -> None:
        await self.database.execute(
            """
            UPDATE user_profiles
            SET total_xp = total_xp + ?,
                last_message_xp_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (xp_amount, awarded_at, guild_id, user_id),
        )
        await self.season_repository.add_xp(
            guild_id,
            user_id,
            SeasonService.current_season_key(),
            xp_amount,
        )

    async def list_active_voice_sessions(self) -> list[dict[str, Any]]:
        rows = await self.database.fetchall(
            """
            SELECT guild_id, user_id, started_at, last_xp_awarded_at
            FROM active_voice_sessions
            """
        )
        return [dict(row) for row in rows]

    async def add_voice_xp(
        self,
        guild_id: int,
        user_id: int,
        xp_amount: int,
        awarded_until: int,
    ) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE user_profiles
            SET total_xp = total_xp + ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (xp_amount, guild_id, user_id),
        )
        await self.database.execute(
            """
            UPDATE active_voice_sessions
            SET last_xp_awarded_at = ?
            WHERE guild_id = ? AND user_id = ?
            """,
            (awarded_until, guild_id, user_id),
        )
        await self.season_repository.add_xp(
            guild_id,
            user_id,
            SeasonService.current_season_key(),
            xp_amount,
        )
