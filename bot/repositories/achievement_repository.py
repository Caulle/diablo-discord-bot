from __future__ import annotations

from bot.database.connection import Database


class AchievementRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def unlock(self, guild_id: int, user_id: int, achievement_key: str) -> bool:
        before = self.database.connection.total_changes
        await self.database.execute(
            """
            INSERT OR IGNORE INTO global_user_achievements (user_id, achievement_key)
            VALUES (?, ?)
            """,
            (user_id, achievement_key),
        )
        return self.database.connection.total_changes > before

    async def list_user_achievement_keys(self, guild_id: int, user_id: int) -> list[str]:
        rows = await self.database.fetchall(
            """
            SELECT achievement_key
            FROM global_user_achievements
            WHERE user_id = ?
            ORDER BY unlocked_at ASC
            """,
            (user_id,),
        )
        return [row["achievement_key"] for row in rows]
