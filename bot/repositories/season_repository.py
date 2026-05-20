from __future__ import annotations

from bot.database.connection import Database


class SeasonRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def add_xp(self, guild_id: int, user_id: int, season_key: str, amount: int) -> None:
        await self._increment(guild_id, user_id, season_key, "xp_gained", amount)

    async def add_voice_seconds(self, guild_id: int, user_id: int, season_key: str, seconds: int) -> None:
        await self._increment(guild_id, user_id, season_key, "voice_seconds", seconds)

    async def add_message(self, guild_id: int, user_id: int, season_key: str) -> None:
        await self._increment(guild_id, user_id, season_key, "message_count", 1)

    async def add_economy_earned(self, guild_id: int, user_id: int, season_key: str, amount: int) -> None:
        await self._increment(guild_id, user_id, season_key, "economy_earned", amount)

    async def _increment(
        self,
        guild_id: int,
        user_id: int,
        season_key: str,
        column: str,
        amount: int,
    ) -> None:
        if amount <= 0:
            return

        allowed_columns = {"xp_gained", "voice_seconds", "message_count", "economy_earned"}
        if column not in allowed_columns:
            raise ValueError(f"Invalid seasonal column: {column}")

        await self.database.execute(
            """
            INSERT OR IGNORE INTO seasonal_stats (guild_id, user_id, season_key)
            VALUES (?, ?, ?)
            """,
            (guild_id, user_id, season_key),
        )
        await self.database.execute(
            f"""
            UPDATE seasonal_stats
            SET {column} = {column} + ?
            WHERE guild_id = ? AND user_id = ? AND season_key = ?
            """,
            (amount, guild_id, user_id, season_key),
        )

    async def get_top_user(self, guild_id: int, season_key: str, category: str) -> tuple[int, int] | None:
        allowed_categories = {
            "level": "xp_gained",
            "voice": "voice_seconds",
            "messages": "message_count",
            "economy": "economy_earned",
        }
        column = allowed_categories[category]
        row = await self.database.fetchone(
            f"""
            SELECT user_id, {column} AS value
            FROM seasonal_stats
            WHERE guild_id = ? AND season_key = ? AND {column} > 0
            ORDER BY {column} DESC, user_id ASC
            LIMIT 1
            """,
            (guild_id, season_key),
        )
        if row is None:
            return None
        return row["user_id"], row["value"]

    async def list_top_users(
        self,
        guild_id: int,
        season_key: str,
        category: str,
        limit: int = 10,
    ) -> list[tuple[int, int]]:
        allowed_categories = {
            "level": "xp_gained",
            "voice": "voice_seconds",
            "messages": "message_count",
            "economy": "economy_earned",
        }
        column = allowed_categories[category]
        rows = await self.database.fetchall(
            f"""
            SELECT user_id, {column} AS value
            FROM seasonal_stats
            WHERE guild_id = ? AND season_key = ? AND {column} > 0
            ORDER BY {column} DESC, user_id ASC
            LIMIT ?
            """,
            (guild_id, season_key, limit),
        )
        return [(row["user_id"], row["value"]) for row in rows]

    async def get_last_processed_season(self, guild_id: int) -> str | None:
        row = await self.database.fetchone(
            "SELECT last_processed_season FROM season_state WHERE guild_id = ?",
            (guild_id,),
        )
        return row["last_processed_season"] if row is not None else None

    async def set_last_processed_season(self, guild_id: int, season_key: str) -> None:
        await self.database.execute(
            """
            INSERT INTO season_state (guild_id, last_processed_season)
            VALUES (?, ?)
            ON CONFLICT(guild_id)
            DO UPDATE SET last_processed_season = excluded.last_processed_season
            """,
            (guild_id, season_key),
        )

    async def get_reward_state(self, guild_id: int, category: str):
        return await self.database.fetchone(
            """
            SELECT guild_id, category, role_id, user_id, season_key
            FROM season_role_rewards
            WHERE guild_id = ? AND category = ?
            """,
            (guild_id, category),
        )

    async def set_reward_state(
        self,
        guild_id: int,
        category: str,
        role_id: int,
        user_id: int | None,
        season_key: str,
    ) -> None:
        await self.database.execute(
            """
            INSERT INTO season_role_rewards (
                guild_id,
                category,
                role_id,
                user_id,
                season_key,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, strftime('%s', 'now'))
            ON CONFLICT(guild_id, category)
            DO UPDATE SET
                role_id = excluded.role_id,
                user_id = excluded.user_id,
                season_key = excluded.season_key,
                updated_at = excluded.updated_at
            """,
            (guild_id, category, role_id, user_id, season_key),
        )
