from __future__ import annotations

from bot.database.connection import Database
from bot.models.user_profile import UserProfile
from bot.repositories.season_repository import SeasonRepository
from bot.services.seasons.season_service import SeasonService


class ProfileRepository:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.season_repository = SeasonRepository(database)

    async def ensure_global_profile(self, user_id: int) -> None:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO global_user_profiles (user_id)
            VALUES (?)
            """,
            (user_id,),
        )

    async def ensure_profile(self, guild_id: int, user_id: int) -> UserProfile:
        await self.ensure_global_profile(user_id)
        await self.database.execute(
            """
            INSERT OR IGNORE INTO user_profiles (guild_id, user_id)
            VALUES (?, ?)
            """,
            (guild_id, user_id),
        )
        profile = await self.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Failed to ensure user profile.")
        return profile

    async def get_profile(self, guild_id: int, user_id: int) -> UserProfile | None:
        row = await self.database.fetchone(
            """
            SELECT
                up.guild_id,
                up.user_id,
                gp.description,
                gp.embed_color,
                gp.featured_pokemon_capture_id,
                up.total_xp,
                gp.total_messages,
                gp.total_call_joins,
                gp.total_voice_seconds,
                gp.created_at,
                avs.started_at AS active_voice_started_at
            FROM user_profiles up
            JOIN global_user_profiles gp
                ON gp.user_id = up.user_id
            LEFT JOIN active_voice_sessions avs
                ON avs.guild_id = up.guild_id
               AND avs.user_id = up.user_id
            WHERE up.guild_id = ?
              AND up.user_id = ?
            """,
            (guild_id, user_id),
        )
        if row is None:
            return None

        return UserProfile(
            guild_id=row["guild_id"],
            user_id=row["user_id"],
            description=row["description"],
            embed_color=row["embed_color"],
            featured_pokemon_capture_id=row["featured_pokemon_capture_id"],
            total_xp=row["total_xp"],
            total_messages=row["total_messages"],
            total_call_joins=row["total_call_joins"],
            total_voice_seconds=row["total_voice_seconds"],
            active_voice_started_at=row["active_voice_started_at"],
            created_at=row["created_at"],
        )

    async def update_description(self, guild_id: int, user_id: int, description: str) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE global_user_profiles
            SET description = ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (description, user_id),
        )

    async def update_embed_color(self, guild_id: int, user_id: int, embed_color: int | None) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE global_user_profiles
            SET embed_color = ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (embed_color, user_id),
        )

    async def update_featured_pokemon(self, guild_id: int, user_id: int, capture_id: int | None) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE global_user_profiles
            SET featured_pokemon_capture_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (capture_id, user_id),
        )

    async def start_voice_session(self, guild_id: int, user_id: int, started_at: int) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            INSERT OR IGNORE INTO active_voice_sessions (
                guild_id,
                user_id,
                started_at,
                last_xp_awarded_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (guild_id, user_id, started_at, started_at),
        )

    async def increment_message_count(self, guild_id: int, user_id: int) -> int:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE global_user_profiles
            SET total_messages = total_messages + 1,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (user_id,),
        )
        row = await self.database.fetchone(
            "SELECT total_messages FROM global_user_profiles WHERE user_id = ?",
            (user_id,),
        )
        return int(row["total_messages"]) if row is not None else 0

    async def increment_call_join_count(self, guild_id: int, user_id: int) -> int:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE global_user_profiles
            SET total_call_joins = total_call_joins + 1,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (user_id,),
        )
        row = await self.database.fetchone(
            "SELECT total_call_joins FROM global_user_profiles WHERE user_id = ?",
            (user_id,),
        )
        return int(row["total_call_joins"]) if row is not None else 0

    async def clear_active_voice_sessions(self, guild_id: int | None = None) -> None:
        if guild_id is None:
            await self.database.execute("DELETE FROM active_voice_sessions")
            return

        await self.database.execute(
            """
            DELETE FROM active_voice_sessions
            WHERE guild_id = ?
            """,
            (guild_id,),
        )

    async def stop_voice_session(self, guild_id: int, user_id: int, ended_at: int) -> None:
        row = await self.database.fetchone(
            """
            SELECT started_at
            FROM active_voice_sessions
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        if row is None:
            return

        elapsed_seconds = max(0, ended_at - row["started_at"])
        await self.database.execute(
            """
            UPDATE global_user_profiles
            SET total_voice_seconds = total_voice_seconds + ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (elapsed_seconds, user_id),
        )
        await self.season_repository.add_voice_seconds(
            guild_id,
            user_id,
            SeasonService.current_season_key(),
            elapsed_seconds,
        )
        await self.database.execute(
            """
            DELETE FROM active_voice_sessions
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )

    async def restart_voice_session(self, guild_id: int, user_id: int, restarted_at: int) -> None:
        row = await self.database.fetchone(
            """
            SELECT started_at
            FROM active_voice_sessions
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        if row is not None:
            elapsed_seconds = max(0, restarted_at - row["started_at"])
            await self.database.execute(
                """
                UPDATE global_user_profiles
                SET total_voice_seconds = total_voice_seconds + ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (elapsed_seconds, user_id),
            )
            await self.season_repository.add_voice_seconds(
                guild_id,
                user_id,
                SeasonService.current_season_key(),
                elapsed_seconds,
            )
            await self.database.execute(
                """
                UPDATE active_voice_sessions
                SET started_at = ?,
                    last_xp_awarded_at = ?
                WHERE guild_id = ? AND user_id = ?
                """,
                (restarted_at, restarted_at, guild_id, user_id),
            )
            return

        await self.start_voice_session(guild_id, user_id, restarted_at)
