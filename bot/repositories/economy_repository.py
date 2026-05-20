from __future__ import annotations

from bot.database.connection import Database
from bot.models.economy_account import EconomyAccount, EconomyTransaction
from bot.repositories.season_repository import SeasonRepository
from bot.services.seasons.season_service import SeasonService


class EconomyRepository:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.season_repository = SeasonRepository(database)

    async def ensure_account(self, guild_id: int, user_id: int) -> EconomyAccount:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO economy_accounts (guild_id, user_id)
            VALUES (?, ?)
            """,
            (guild_id, user_id),
        )
        account = await self.get_account(guild_id, user_id)
        if account is None:
            raise RuntimeError("Failed to ensure economy account.")
        return account

    async def get_account(self, guild_id: int, user_id: int) -> EconomyAccount | None:
        row = await self.database.fetchone(
            """
            SELECT guild_id, user_id, balance, last_daily_at, created_at, updated_at
            FROM economy_accounts
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        )
        if row is None:
            return None

        return EconomyAccount(
            guild_id=row["guild_id"],
            user_id=row["user_id"],
            balance=row["balance"],
            last_daily_at=row["last_daily_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    async def add_balance(
        self,
        *,
        guild_id: int,
        user_id: int,
        amount: int,
        source: str,
        description: str,
    ) -> EconomyAccount:
        await self.ensure_account(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE economy_accounts
            SET balance = balance + ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (amount, guild_id, user_id),
        )
        account = await self.get_account(guild_id, user_id)
        if account is None:
            raise RuntimeError("Failed to load account after balance update.")

        await self.database.execute(
            """
            INSERT INTO economy_transactions (
                guild_id,
                user_id,
                amount,
                balance_after,
                source,
                description
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (guild_id, user_id, amount, account.balance, source, description),
        )
        if amount > 0:
            await self.season_repository.add_economy_earned(
                guild_id,
                user_id,
                SeasonService.current_season_key(),
                amount,
        )
        return account

    async def claim_daily(
        self,
        *,
        guild_id: int,
        user_id: int,
        amount: int,
        claimed_at: int,
    ) -> EconomyAccount:
        await self.ensure_account(guild_id, user_id)
        await self.database.execute(
            """
            UPDATE economy_accounts
            SET balance = balance + ?,
                last_daily_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (amount, claimed_at, guild_id, user_id),
        )
        account = await self.get_account(guild_id, user_id)
        if account is None:
            raise RuntimeError("Failed to load account after daily reward.")

        await self.database.execute(
            """
            INSERT INTO economy_transactions (
                guild_id,
                user_id,
                amount,
                balance_after,
                source,
                description
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (guild_id, user_id, amount, account.balance, "daily", "Resgate diario."),
        )
        await self.season_repository.add_economy_earned(
            guild_id,
            user_id,
            SeasonService.current_season_key(),
            amount,
        )
        return account

    async def subtract_balance(
        self,
        *,
        guild_id: int,
        user_id: int,
        amount: int,
        source: str,
        description: str,
    ) -> EconomyAccount:
        account = await self.ensure_account(guild_id, user_id)
        if account.balance < amount:
            raise ValueError("Insufficient balance.")

        await self.database.execute(
            """
            UPDATE economy_accounts
            SET balance = balance - ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND user_id = ?
            """,
            (amount, guild_id, user_id),
        )
        updated_account = await self.get_account(guild_id, user_id)
        if updated_account is None:
            raise RuntimeError("Failed to load account after balance subtraction.")

        await self.database.execute(
            """
            INSERT INTO economy_transactions (
                guild_id,
                user_id,
                amount,
                balance_after,
                source,
                description
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (guild_id, user_id, -amount, updated_account.balance, source, description),
        )
        return updated_account

    async def transfer_balance(
        self,
        *,
        guild_id: int,
        payer_id: int,
        recipient_id: int,
        amount: int,
        payer_description: str,
        recipient_description: str,
    ) -> tuple[EconomyAccount, EconomyAccount]:
        payer_account = await self.ensure_account(guild_id, payer_id)
        await self.ensure_account(guild_id, recipient_id)

        if payer_account.balance < amount:
            raise ValueError("Insufficient balance.")

        connection = self.database.connection
        try:
            await connection.execute("BEGIN")
            await connection.execute(
                """
                UPDATE economy_accounts
                SET balance = balance - ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND user_id = ?
                """,
                (amount, guild_id, payer_id),
            )
            await connection.execute(
                """
                UPDATE economy_accounts
                SET balance = balance + ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND user_id = ?
                """,
                (amount, guild_id, recipient_id),
            )

            async with connection.execute(
                """
                SELECT balance
                FROM economy_accounts
                WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, payer_id),
            ) as cursor:
                payer_row = await cursor.fetchone()

            async with connection.execute(
                """
                SELECT balance
                FROM economy_accounts
                WHERE guild_id = ? AND user_id = ?
                """,
                (guild_id, recipient_id),
            ) as cursor:
                recipient_row = await cursor.fetchone()

            if payer_row is None or recipient_row is None:
                raise RuntimeError("Failed to load accounts during transfer.")

            await connection.execute(
                """
                INSERT INTO economy_transactions (
                    guild_id,
                    user_id,
                    amount,
                    balance_after,
                    source,
                    description
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (guild_id, payer_id, -amount, payer_row["balance"], "pay", payer_description),
            )
            await connection.execute(
                """
                INSERT INTO economy_transactions (
                    guild_id,
                    user_id,
                    amount,
                    balance_after,
                    source,
                    description
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (guild_id, recipient_id, amount, recipient_row["balance"], "pay", recipient_description),
            )
            await connection.commit()
        except Exception:
            await connection.rollback()
            raise

        updated_payer = await self.get_account(guild_id, payer_id)
        updated_recipient = await self.get_account(guild_id, recipient_id)
        if updated_payer is None or updated_recipient is None:
            raise RuntimeError("Failed to load accounts after transfer.")
        return updated_payer, updated_recipient

    async def list_recent_transactions(
        self,
        guild_id: int,
        user_id: int,
        limit: int = 5,
    ) -> list[EconomyTransaction]:
        rows = await self.database.fetchall(
            """
            SELECT id, guild_id, user_id, amount, balance_after, source, description, created_at
            FROM economy_transactions
            WHERE guild_id = ? AND user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (guild_id, user_id, limit),
        )
        return [
            EconomyTransaction(
                id=row["id"],
                guild_id=row["guild_id"],
                user_id=row["user_id"],
                amount=row["amount"],
                balance_after=row["balance_after"],
                source=row["source"],
                description=row["description"],
                created_at=row["created_at"],
            )
            for row in rows
        ]
