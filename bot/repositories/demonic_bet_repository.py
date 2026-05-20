from __future__ import annotations

from bot.database.connection import Database


class DemonicBetRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def ensure_profile(self, guild_id: int, user_id: int) -> dict:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO demonic_bet_profiles (guild_id, user_id)
            VALUES (?, ?)
            """,
            (guild_id, user_id),
        )
        profile = await self.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Failed to ensure demonic bet profile.")
        return profile

    async def get_profile(self, guild_id: int, user_id: int) -> dict | None:
        row = await self.database.fetchone(
            """
            SELECT guild_id, user_id, last_bet_at
            FROM demonic_bet_profiles
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        if row is None:
            return None
        return dict(row)

    async def update_last_bet_at(self, guild_id: int, user_id: int, bet_at: int) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE demonic_bet_profiles
            SET last_bet_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (bet_at, guild_id, user_id),
        )
