from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import logging

import aiosqlite

from app.config import get_settings
from app.services.settings_store import resolve_sqlite_path


MAX_FLAPPY_REWARD = 100
logger = logging.getLogger("dashboard.flappy_rewards")


@dataclass(frozen=True, slots=True)
class FlappyClaimResult:
    reward: int
    balance: int
    already_claimed: bool


async def claim_flappy_reward(
    *,
    guild_id: int,
    user_id: int,
    nonce: str,
    score: int,
) -> FlappyClaimResult:
    reward = max(0, min(int(score), MAX_FLAPPY_REWARD))
    db_path = resolve_sqlite_path(get_settings().bot_database_url)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    connection = await aiosqlite.connect(db_path, timeout=10)
    connection.row_factory = aiosqlite.Row
    try:
        await connection.execute("PRAGMA busy_timeout = 10000")
        await ensure_flappy_schema(connection)
        await connection.execute("BEGIN IMMEDIATE")

        existing_claim = await _fetch_one(
            connection,
            """
            SELECT reward
            FROM flappy_game_claims
            WHERE nonce = ?
            """,
            (nonce,),
        )
        if existing_claim is not None:
            balance = await _load_balance(connection, guild_id, user_id)
            await connection.commit()
            return FlappyClaimResult(
                reward=int(existing_claim["reward"]),
                balance=balance,
                already_claimed=True,
            )

        await connection.execute(
            """
            INSERT OR IGNORE INTO economy_accounts (guild_id, user_id)
            VALUES (?, ?)
            """,
            (guild_id, user_id),
        )

        if reward > 0:
            await connection.execute(
                """
                UPDATE economy_accounts
                SET balance = balance + ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND user_id = ?
                """,
                (reward, guild_id, user_id),
            )

        balance = await _load_balance(connection, guild_id, user_id)
        if reward > 0:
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
                (
                    guild_id,
                    user_id,
                    reward,
                    balance,
                    "flappy",
                    f"Flappy Demon: {reward} obstaculo(s) ultrapassado(s).",
                ),
            )
            await _add_seasonal_economy(connection, guild_id, user_id, reward)

        await connection.execute(
            """
            INSERT INTO flappy_game_claims (
                nonce,
                guild_id,
                user_id,
                score,
                reward
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (nonce, guild_id, user_id, max(0, int(score)), reward),
        )
        await connection.commit()
        logger.info(
            "Flappy reward claimed: guild_id=%s user_id=%s score=%s reward=%s balance=%s",
            guild_id,
            user_id,
            score,
            reward,
            balance,
        )
        return FlappyClaimResult(reward=reward, balance=balance, already_claimed=False)
    except Exception:
        await connection.rollback()
        logger.exception("Failed to claim flappy reward: guild_id=%s user_id=%s", guild_id, user_id)
        raise
    finally:
        await connection.close()


async def ensure_flappy_schema(connection: aiosqlite.Connection) -> None:
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS economy_accounts (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            balance INTEGER NOT NULL DEFAULT 0,
            last_daily_at INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS economy_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            balance_after INTEGER NOT NULL,
            source TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS seasonal_stats (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            season_key TEXT NOT NULL,
            xp_gained INTEGER NOT NULL DEFAULT 0,
            voice_seconds INTEGER NOT NULL DEFAULT 0,
            message_count INTEGER NOT NULL DEFAULT 0,
            economy_earned INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id, season_key)
        )
        """
    )
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS flappy_game_claims (
            nonce TEXT PRIMARY KEY,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            score INTEGER NOT NULL,
            reward INTEGER NOT NULL,
            claimed_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    await connection.commit()


async def _load_balance(connection: aiosqlite.Connection, guild_id: int, user_id: int) -> int:
    row = await _fetch_one(
        connection,
        """
        SELECT balance
        FROM economy_accounts
        WHERE guild_id = ? AND user_id = ?
        """,
        (guild_id, user_id),
    )
    return int(row["balance"]) if row is not None else 0


async def _add_seasonal_economy(
    connection: aiosqlite.Connection,
    guild_id: int,
    user_id: int,
    amount: int,
) -> None:
    season_key = datetime.now(tz=UTC).strftime("%Y-%m")
    await connection.execute(
        """
        INSERT OR IGNORE INTO seasonal_stats (guild_id, user_id, season_key)
        VALUES (?, ?, ?)
        """,
        (guild_id, user_id, season_key),
    )
    await connection.execute(
        """
        UPDATE seasonal_stats
        SET economy_earned = economy_earned + ?
        WHERE guild_id = ? AND user_id = ? AND season_key = ?
        """,
        (amount, guild_id, user_id, season_key),
    )


async def _fetch_one(
    connection: aiosqlite.Connection,
    query: str,
    parameters: tuple[object, ...],
) -> aiosqlite.Row | None:
    async with connection.execute(query, parameters) as cursor:
        return await cursor.fetchone()


def format_money(amount: int) -> str:
    return f"{amount:,}".replace(",", ".") + " moedas"
