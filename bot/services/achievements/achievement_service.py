from __future__ import annotations

from bot.models.achievement import Achievement
from bot.repositories.achievement_repository import AchievementRepository


class AchievementService:
    MESSAGE_MASTER = Achievement(
        key="messages_1000",
        name="Mandou 1000 mensagens",
        badge="💬",
        description="Enviou 1000 mensagens no servidor.",
    )
    VOICE_REGULAR = Achievement(
        key="voice_joins_50",
        name="Entrou 50 vezes em call",
        badge="🎙️",
        description="Entrou 50 vezes em canais de voz.",
    )
    ACHIEVEMENTS = {
        MESSAGE_MASTER.key: MESSAGE_MASTER,
        VOICE_REGULAR.key: VOICE_REGULAR,
    }

    def __init__(self, repository: AchievementRepository) -> None:
        self.repository = repository

    async def check_message_achievements(self, guild_id: int, user_id: int, total_messages: int) -> None:
        if total_messages >= 1000:
            await self.repository.unlock(guild_id, user_id, self.MESSAGE_MASTER.key)

    async def check_voice_achievements(self, guild_id: int, user_id: int, total_call_joins: int) -> None:
        if total_call_joins >= 50:
            await self.repository.unlock(guild_id, user_id, self.VOICE_REGULAR.key)

    async def get_user_badges(self, guild_id: int, user_id: int) -> list[Achievement]:
        keys = await self.repository.list_user_achievement_keys(guild_id, user_id)
        return [self.ACHIEVEMENTS[key] for key in keys if key in self.ACHIEVEMENTS]
