from __future__ import annotations

from bot.database.connection import Database


class ReputationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def set_vote(
        self,
        guild_id: int,
        target_user_id: int,
        voter_user_id: int,
        vote_value: int,
    ) -> int:
        await self.database.execute(
            """
            INSERT INTO global_user_reputation_votes (
                target_user_id,
                voter_user_id,
                vote_value,
                updated_at
            )
            VALUES (?, ?, ?, strftime('%s', 'now'))
            ON CONFLICT(target_user_id, voter_user_id)
            DO UPDATE SET
                vote_value = excluded.vote_value,
                updated_at = excluded.updated_at
            """,
            (target_user_id, voter_user_id, vote_value),
        )
        return await self.get_score(guild_id, target_user_id)

    async def get_score(self, guild_id: int, target_user_id: int) -> int:
        row = await self.database.fetchone(
            """
            SELECT COALESCE(SUM(vote_value), 0) AS score
            FROM global_user_reputation_votes
            WHERE target_user_id = ?
            """,
            (target_user_id,),
        )
        return int(row["score"]) if row is not None else 0
