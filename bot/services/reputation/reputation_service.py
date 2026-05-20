from __future__ import annotations

from bot.repositories.reputation_repository import ReputationRepository


class ReputationService:
    def __init__(self, repository: ReputationRepository) -> None:
        self.repository = repository

    async def like(self, guild_id: int, target_user_id: int, voter_user_id: int) -> int:
        self._validate_vote(target_user_id, voter_user_id)
        return await self.repository.set_vote(guild_id, target_user_id, voter_user_id, 1)

    async def dislike(self, guild_id: int, target_user_id: int, voter_user_id: int) -> int:
        self._validate_vote(target_user_id, voter_user_id)
        return await self.repository.set_vote(guild_id, target_user_id, voter_user_id, -1)

    async def get_score(self, guild_id: int, target_user_id: int) -> int:
        return await self.repository.get_score(guild_id, target_user_id)

    @staticmethod
    def _validate_vote(target_user_id: int, voter_user_id: int) -> None:
        if target_user_id == voter_user_id:
            raise ValueError("Voce nao pode votar no seu proprio perfil.")
