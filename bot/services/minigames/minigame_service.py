from __future__ import annotations

from bot.models.minigame_reward import MinigameReward
from bot.services.economy.economy_service import EconomyService


class MinigameService:
    def __init__(self, economy_service: EconomyService) -> None:
        self.economy_service = economy_service

    async def apply_reward(
        self,
        *,
        guild_id: int,
        user_id: int,
        reward: MinigameReward,
    ) -> None:
        await self.economy_service.reward_user(
            guild_id=guild_id,
            user_id=user_id,
            amount=reward.amount,
            source=reward.source,
            description=reward.description,
        )
