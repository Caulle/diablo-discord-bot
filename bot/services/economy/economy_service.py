from __future__ import annotations

from datetime import UTC, datetime

from bot.models.economy_account import EconomyAccount, EconomyTransaction
from bot.repositories.economy_repository import EconomyRepository


class DailyRewardCooldownError(Exception):
    def __init__(self, retry_at: int) -> None:
        super().__init__("Daily reward is on cooldown.")
        self.retry_at = retry_at


class EconomyService:
    CURRENCY_NAME = "moedas"
    DAILY_REWARD_AMOUNT = 100
    DAILY_REWARD_COOLDOWN_SECONDS = 24 * 60 * 60

    def __init__(self, repository: EconomyRepository) -> None:
        self.repository = repository

    async def get_or_create_account(self, guild_id: int, user_id: int) -> EconomyAccount:
        return await self.repository.ensure_account(guild_id, user_id)

    async def claim_daily(self, guild_id: int, user_id: int) -> EconomyAccount:
        account = await self.repository.ensure_account(guild_id, user_id)
        now = int(datetime.now(tz=UTC).timestamp())

        if account.last_daily_at is not None:
            retry_at = account.last_daily_at + self.DAILY_REWARD_COOLDOWN_SECONDS
            if now < retry_at:
                raise DailyRewardCooldownError(retry_at)

        return await self.repository.claim_daily(
            guild_id=guild_id,
            user_id=user_id,
            amount=self.DAILY_REWARD_AMOUNT,
            claimed_at=now,
        )

    async def reward_user(
        self,
        *,
        guild_id: int,
        user_id: int,
        amount: int,
        source: str,
        description: str,
    ) -> EconomyAccount:
        if amount <= 0:
            raise ValueError("Economy rewards must be greater than zero.")

        return await self.repository.add_balance(
            guild_id=guild_id,
            user_id=user_id,
            amount=amount,
            source=source,
            description=description,
        )

    async def spend_user_balance(
        self,
        *,
        guild_id: int,
        user_id: int,
        amount: int,
        source: str,
        description: str,
    ) -> EconomyAccount:
        if amount <= 0:
            raise ValueError("Economy costs must be greater than zero.")

        return await self.repository.subtract_balance(
            guild_id=guild_id,
            user_id=user_id,
            amount=amount,
            source=source,
            description=description,
        )

    async def transfer_user_balance(
        self,
        *,
        guild_id: int,
        payer_id: int,
        recipient_id: int,
        amount: int,
        payer_name: str,
        recipient_name: str,
    ) -> tuple[EconomyAccount, EconomyAccount]:
        if amount <= 0:
            raise ValueError("Economy transfers must be greater than zero.")
        if payer_id == recipient_id:
            raise ValueError("Users cannot transfer money to themselves.")

        return await self.repository.transfer_balance(
            guild_id=guild_id,
            payer_id=payer_id,
            recipient_id=recipient_id,
            amount=amount,
            payer_description=f"Transferencia enviada para {recipient_name}.",
            recipient_description=f"Transferencia recebida de {payer_name}.",
        )

    async def get_recent_transactions(
        self,
        guild_id: int,
        user_id: int,
        limit: int = 5,
    ) -> list[EconomyTransaction]:
        return await self.repository.list_recent_transactions(guild_id, user_id, limit)

    @classmethod
    def format_money(cls, amount: int) -> str:
        return f"{amount:,}".replace(",", ".") + f" {cls.CURRENCY_NAME}"
