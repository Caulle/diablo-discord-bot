from __future__ import annotations

from bot.database.connection import Database
from bot.models.fishing_profile import FishingProfile


class FishingRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def ensure_profile(self, guild_id: int, user_id: int) -> FishingProfile:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO fishing_profiles (guild_id, user_id)
            VALUES (?, ?)
            """,
            (guild_id, user_id),
        )
        profile = await self.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Failed to ensure fishing profile.")
        return profile

    async def get_profile(self, guild_id: int, user_id: int) -> FishingProfile | None:
        row = await self.database.fetchone(
            """
            SELECT
                guild_id,
                user_id,
                has_upgraded_rod,
                has_harpoon,
                last_fished_at,
                failed_fishing_attempts
            FROM fishing_profiles
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        if row is None:
            return None

        return FishingProfile(
            guild_id=row["guild_id"],
            user_id=row["user_id"],
            has_upgraded_rod=bool(row["has_upgraded_rod"]),
            has_harpoon=bool(row["has_harpoon"]),
            last_fished_at=row["last_fished_at"],
            failed_fishing_attempts=row["failed_fishing_attempts"],
        )

    async def update_last_fished_at(self, guild_id: int, user_id: int, fished_at: int) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE fishing_profiles
            SET last_fished_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (fished_at, guild_id, user_id),
        )

    async def update_after_fishing(
        self,
        guild_id: int,
        user_id: int,
        *,
        fished_at: int,
        caught_anything: bool,
    ) -> None:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE fishing_profiles
            SET last_fished_at = ?,
                failed_fishing_attempts = CASE
                    WHEN ? THEN 0
                    ELSE failed_fishing_attempts + 1
                END,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (fished_at, int(caught_anything), guild_id, user_id),
        )

    async def set_upgraded_rod(self, guild_id: int, user_id: int) -> FishingProfile:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE fishing_profiles
            SET has_upgraded_rod = 1,
                last_fished_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        profile = await self.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Failed to load fishing profile after rod upgrade.")
        return profile

    async def set_harpoon(self, guild_id: int, user_id: int) -> FishingProfile:
        await self.ensure_profile(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE fishing_profiles
            SET has_harpoon = 1,
                last_fished_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        profile = await self.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Failed to load fishing profile after harpoon purchase.")
        return profile
