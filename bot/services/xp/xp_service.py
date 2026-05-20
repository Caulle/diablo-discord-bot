from __future__ import annotations

from datetime import UTC, datetime

from bot.repositories.xp_repository import XpRepository


class XpService:
    MESSAGE_XP_AMOUNT = 10
    MESSAGE_XP_COOLDOWN_SECONDS = 300
    VOICE_XP_AMOUNT = 20
    VOICE_XP_INTERVAL_SECONDS = 600

    def __init__(self, repository: XpRepository) -> None:
        self.repository = repository

    async def award_message_xp_if_eligible(self, guild_id: int, user_id: int) -> bool:
        await self.repository.ensure_profile(guild_id, user_id)

        now = int(datetime.now(tz=UTC).timestamp())
        last_award = await self.repository.get_last_message_xp_at(guild_id, user_id)

        if last_award is not None and now - last_award < self.MESSAGE_XP_COOLDOWN_SECONDS:
            return False

        await self.repository.add_message_xp(
            guild_id=guild_id,
            user_id=user_id,
            xp_amount=self.MESSAGE_XP_AMOUNT,
            awarded_at=now,
        )
        return True

    async def award_voice_xp_for_active_sessions(self) -> int:
        now = int(datetime.now(tz=UTC).timestamp())
        awarded_users = 0

        for session in await self.repository.list_active_voice_sessions():
            last_award = session["last_xp_awarded_at"] or session["started_at"]
            elapsed_seconds = now - last_award
            completed_intervals = elapsed_seconds // self.VOICE_XP_INTERVAL_SECONDS

            if completed_intervals <= 0:
                continue

            xp_amount = completed_intervals * self.VOICE_XP_AMOUNT
            awarded_until = last_award + (completed_intervals * self.VOICE_XP_INTERVAL_SECONDS)
            await self.repository.add_voice_xp(
                guild_id=session["guild_id"],
                user_id=session["user_id"],
                xp_amount=xp_amount,
                awarded_until=awarded_until,
            )
            awarded_users += 1

        return awarded_users
