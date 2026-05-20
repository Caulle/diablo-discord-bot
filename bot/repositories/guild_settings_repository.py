from __future__ import annotations

from bot.database.connection import Database
from bot.models.guild_settings import GuildSettings


class GuildSettingsRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def ensure_guild(self, guild_id: int, default_prefix: str) -> GuildSettings:
        await self.database.execute(
            "INSERT OR IGNORE INTO guild_settings (guild_id, prefix) VALUES (?, ?)",
            (guild_id, default_prefix),
        )

        row = await self.database.fetchone(
            """
            SELECT guild_id, prefix, command_channel_id, log_channel_id, auto_role_id, dj_role_id, created_at
            FROM guild_settings
            WHERE guild_id = ?
            """,
            (guild_id,),
        )
        if row is None:
            raise RuntimeError("Failed to load guild settings after insert.")

        return GuildSettings(
            guild_id=row["guild_id"],
            prefix=row["prefix"],
            command_channel_id=row["command_channel_id"],
            log_channel_id=row["log_channel_id"],
            auto_role_id=row["auto_role_id"],
            dj_role_id=row["dj_role_id"],
            created_at=row["created_at"],
        )

    async def get_guild_settings(self, guild_id: int) -> GuildSettings | None:
        row = await self.database.fetchone(
            """
            SELECT guild_id, prefix, command_channel_id, log_channel_id, auto_role_id, dj_role_id, created_at
            FROM guild_settings
            WHERE guild_id = ?
            """,
            (guild_id,),
        )
        if row is None:
            return None

        return GuildSettings(
            guild_id=row["guild_id"],
            prefix=row["prefix"],
            command_channel_id=row["command_channel_id"],
            log_channel_id=row["log_channel_id"],
            auto_role_id=row["auto_role_id"],
            dj_role_id=row["dj_role_id"],
            created_at=row["created_at"],
        )

    async def update_prefix(self, guild_id: int, prefix: str) -> GuildSettings:
        await self.database.execute(
            "UPDATE guild_settings SET prefix = ? WHERE guild_id = ?",
            (prefix, guild_id),
        )
        updated = await self.get_guild_settings(guild_id)
        if updated is None:
            raise RuntimeError("Failed to load guild settings after updating prefix.")
        return updated

    async def update_command_channel(
        self,
        guild_id: int,
        channel_id: int | None,
    ) -> GuildSettings:
        await self.database.execute(
            "UPDATE guild_settings SET command_channel_id = ? WHERE guild_id = ?",
            (channel_id, guild_id),
        )
        updated = await self.get_guild_settings(guild_id)
        if updated is None:
            raise RuntimeError("Failed to load guild settings after updating command channel.")
        return updated

    async def update_log_channel(
        self,
        guild_id: int,
        channel_id: int | None,
    ) -> GuildSettings:
        await self.database.execute(
            "UPDATE guild_settings SET log_channel_id = ? WHERE guild_id = ?",
            (channel_id, guild_id),
        )
        updated = await self.get_guild_settings(guild_id)
        if updated is None:
            raise RuntimeError("Failed to load guild settings after updating log channel.")
        return updated

    async def update_auto_role(
        self,
        guild_id: int,
        role_id: int | None,
    ) -> GuildSettings:
        await self.database.execute(
            "UPDATE guild_settings SET auto_role_id = ? WHERE guild_id = ?",
            (role_id, guild_id),
        )
        updated = await self.get_guild_settings(guild_id)
        if updated is None:
            raise RuntimeError("Failed to load guild settings after updating auto role.")
        return updated

    async def update_dj_role(
        self,
        guild_id: int,
        role_id: int | None,
    ) -> GuildSettings:
        await self.database.execute(
            "UPDATE guild_settings SET dj_role_id = ? WHERE guild_id = ?",
            (role_id, guild_id),
        )
        updated = await self.get_guild_settings(guild_id)
        if updated is None:
            raise RuntimeError("Failed to load guild settings after updating DJ role.")
        return updated
