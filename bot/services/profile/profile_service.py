from __future__ import annotations

from datetime import UTC, datetime
from dataclasses import dataclass
import discord

from bot.models.user_profile import UserProfile
from bot.repositories.profile_repository import ProfileRepository


@dataclass(frozen=True, slots=True)
class XpProgress:
    level: int
    current_xp: int
    required_xp: int


class ProfileService:
    BASE_XP_PER_LEVEL = 100
    XP_GROWTH_PER_LEVEL = 25

    def __init__(self, repository: ProfileRepository) -> None:
        self.repository = repository

    async def get_or_create_profile(self, guild_id: int, user_id: int) -> UserProfile:
        return await self.repository.ensure_profile(guild_id, user_id)

    async def update_description(self, guild_id: int, user_id: int, description: str) -> UserProfile:
        sanitized_description = " ".join(description.strip().split())
        if not sanitized_description:
            sanitized_description = "Vegetando."
        await self.repository.update_description(guild_id, user_id, sanitized_description[:140])
        profile = await self.repository.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Profile not found after description update.")
        return profile

    async def update_embed_color(self, guild_id: int, user_id: int, color_value: int | None) -> UserProfile:
        await self.repository.update_embed_color(guild_id, user_id, color_value)
        profile = await self.repository.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Profile not found after color update.")
        return profile

    async def update_featured_pokemon(self, guild_id: int, user_id: int, capture_id: int | None) -> UserProfile:
        await self.repository.update_featured_pokemon(guild_id, user_id, capture_id)
        profile = await self.repository.get_profile(guild_id, user_id)
        if profile is None:
            raise RuntimeError("Profile not found after featured pokemon update.")
        return profile

    @staticmethod
    def parse_embed_color(raw_value: str) -> int | None:
        sanitized = raw_value.strip().lower()
        if sanitized in {"default", "padrao", "reset"}:
            return None

        if sanitized.startswith("#"):
            sanitized = sanitized[1:]
        if sanitized.startswith("0x"):
            sanitized = sanitized[2:]

        if len(sanitized) != 6 or any(character not in "0123456789abcdef" for character in sanitized):
            raise ValueError("Informe uma cor hexadecimal valida, por exemplo #5865F2.")

        return int(sanitized, 16)

    async def start_voice_session(self, guild_id: int, user_id: int) -> None:
        now = int(datetime.now(tz=UTC).timestamp())
        await self.repository.start_voice_session(guild_id, user_id, now)

    async def stop_voice_session(self, guild_id: int, user_id: int) -> None:
        now = int(datetime.now(tz=UTC).timestamp())
        await self.repository.stop_voice_session(guild_id, user_id, now)

    async def restart_voice_session(self, guild_id: int, user_id: int) -> None:
        now = int(datetime.now(tz=UTC).timestamp())
        await self.repository.restart_voice_session(guild_id, user_id, now)

    async def increment_message_count(self, guild_id: int, user_id: int) -> int:
        return await self.repository.increment_message_count(guild_id, user_id)

    async def increment_call_join_count(self, guild_id: int, user_id: int) -> int:
        return await self.repository.increment_call_join_count(guild_id, user_id)

    def get_total_voice_seconds(self, profile: UserProfile) -> int:
        active_voice_seconds = profile.total_voice_seconds
        if profile.active_voice_started_at is not None:
            active_voice_seconds += max(
                0,
                int(datetime.now(tz=UTC).timestamp()) - profile.active_voice_started_at,
            )
        return active_voice_seconds

    @staticmethod
    def get_current_voice_session_seconds(profile: UserProfile) -> int:
        if profile.active_voice_started_at is None:
            return 0
        return max(
            0,
            int(datetime.now(tz=UTC).timestamp()) - profile.active_voice_started_at,
        )

    @staticmethod
    def xp_required_for_level(level: int) -> int:
        safe_level = max(1, level)
        return ProfileService.BASE_XP_PER_LEVEL + ((safe_level - 1) * ProfileService.XP_GROWTH_PER_LEVEL)

    @classmethod
    def calculate_level(cls, total_xp: int) -> int:
        remaining_xp = max(0, total_xp)
        level = 1

        while remaining_xp >= cls.xp_required_for_level(level):
            remaining_xp -= cls.xp_required_for_level(level)
            level += 1

        return level

    @classmethod
    def get_xp_progress(cls, total_xp: int) -> XpProgress:
        remaining_xp = max(0, total_xp)
        level = 1

        while remaining_xp >= cls.xp_required_for_level(level):
            remaining_xp -= cls.xp_required_for_level(level)
            level += 1

        return XpProgress(
            level=level,
            current_xp=remaining_xp,
            required_xp=cls.xp_required_for_level(level),
        )

    @staticmethod
    def build_progress_bar(current_xp: int, required_xp: int, size: int = 10) -> str:
        safe_required = max(1, required_xp)
        ratio = min(max(current_xp / safe_required, 0), 1)
        filled = round(ratio * size)
        return "█" * filled + "░" * (size - filled)

    @staticmethod
    def format_duration(total_seconds: int) -> str:
        hours, remainder = divmod(total_seconds, 3600)
        minutes = remainder // 60
        return f"{hours}h {minutes:02d}min"

    @staticmethod
    def format_account_age(created_at: datetime) -> str:
        now = datetime.now(tz=UTC)
        delta = now - created_at.astimezone(UTC)
        return f"{max(0, delta.days)} dias"
