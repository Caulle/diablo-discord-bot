from __future__ import annotations

from bot.database.connection import Database
from bot.models.pokemon_battle_shop import PokemonUserItem, PokemonUserMove


class PokemonBattleRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def list_user_items(self, guild_id: int, user_id: int) -> list[PokemonUserItem]:
        rows = await self.database.fetchall(
            """
            SELECT guild_id, user_id, item_key, quantity
            FROM pokemon_user_items
            WHERE guild_id = ? AND user_id = ? AND quantity > 0
            ORDER BY item_key
            """,
            (guild_id, user_id),
        )
        return [
            PokemonUserItem(
                guild_id=row["guild_id"],
                user_id=row["user_id"],
                item_key=row["item_key"],
                quantity=row["quantity"],
            )
            for row in rows
        ]

    async def get_item_quantities(self, guild_id: int, user_id: int) -> dict[str, int]:
        return {
            item.item_key: item.quantity
            for item in await self.list_user_items(guild_id, user_id)
        }

    async def add_item(
        self,
        *,
        guild_id: int,
        user_id: int,
        item_key: str,
        quantity: int = 1,
    ) -> None:
        await self.database.execute(
            """
            INSERT INTO pokemon_user_items (guild_id, user_id, item_key, quantity)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id, item_key)
            DO UPDATE SET
                quantity = quantity + excluded.quantity,
                updated_at = strftime('%s', 'now')
            """,
            (guild_id, user_id, item_key, quantity),
        )

    async def consume_item(
        self,
        *,
        guild_id: int,
        user_id: int,
        item_key: str,
        quantity: int = 1,
    ) -> None:
        current_quantity = (await self.get_item_quantities(guild_id, user_id)).get(item_key, 0)
        if current_quantity < quantity:
            raise ValueError("Insufficient item quantity.")

        await self.database.execute(
            """
            UPDATE pokemon_user_items
            SET quantity = quantity - ?,
                updated_at = strftime('%s', 'now')
            WHERE guild_id = ? AND user_id = ? AND item_key = ?
            """,
            (quantity, guild_id, user_id, item_key),
        )

    async def list_user_moves(self, guild_id: int, user_id: int) -> list[PokemonUserMove]:
        rows = await self.database.fetchall(
            """
            SELECT guild_id, user_id, capture_id, move_name
            FROM pokemon_capture_moves
            WHERE guild_id = ? AND user_id = ?
            ORDER BY capture_id, move_name
            """,
            (guild_id, user_id),
        )
        return [
            PokemonUserMove(
                guild_id=row["guild_id"],
                user_id=row["user_id"],
                capture_id=row["capture_id"],
                move_name=row["move_name"],
            )
            for row in rows
        ]

    async def get_unlocked_moves_by_capture(self, guild_id: int, user_id: int) -> dict[int, set[str]]:
        moves_by_capture: dict[int, set[str]] = {}
        for move in await self.list_user_moves(guild_id, user_id):
            moves_by_capture.setdefault(move.capture_id, set()).add(move.move_name)
        return moves_by_capture

    async def get_unlocked_move_names_for_capture(
        self,
        guild_id: int,
        user_id: int,
        capture_id: int,
    ) -> set[str]:
        row_moves = await self.database.fetchall(
            """
            SELECT move_name
            FROM pokemon_capture_moves
            WHERE guild_id = ? AND user_id = ? AND capture_id = ?
            ORDER BY move_name
            """,
            (guild_id, user_id, capture_id),
        )
        return {row["move_name"] for row in row_moves}

    async def has_move(self, guild_id: int, user_id: int, capture_id: int, move_name: str) -> bool:
        row = await self.database.fetchone(
            """
            SELECT 1
            FROM pokemon_capture_moves
            WHERE guild_id = ? AND user_id = ? AND capture_id = ? AND move_name = ?
            """,
            (guild_id, user_id, capture_id, move_name),
        )
        return row is not None

    async def unlock_move(
        self,
        *,
        guild_id: int,
        user_id: int,
        capture_id: int,
        move_name: str,
    ) -> None:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO pokemon_capture_moves (guild_id, user_id, capture_id, move_name)
            VALUES (?, ?, ?, ?)
            """,
            (guild_id, user_id, capture_id, move_name),
        )
