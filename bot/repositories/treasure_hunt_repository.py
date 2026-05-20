from __future__ import annotations

import json

from bot.database.connection import Database
from bot.models.treasure_hunt import TreasureItem, TreasurePlayer, TreasureSession


class TreasureHuntRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def ensure_player(self, user_id: int) -> TreasurePlayer:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO treasure_players (user_id)
            VALUES (?)
            """,
            (user_id,),
        )
        player = await self.get_player(user_id)
        if player is None:
            raise RuntimeError("Failed to create treasure player.")
        return player

    async def get_player(self, user_id: int) -> TreasurePlayer | None:
        row = await self.database.fetchone(
            """
            SELECT user_id, level, xp, money, sanity, hp, max_hp, shield, magic_resistance,
                   physical_damage, magic_damage, attack_speed, crit_chance, luck, dexterity,
                   precision, dodge, class_key, guild_key, adventures_completed, deaths, reputation
            FROM treasure_players
            WHERE user_id = ?
            """,
            (user_id,),
        )
        if row is None:
            return None
        return self._player_from_row(row)

    async def update_player_state(
        self,
        *,
        user_id: int,
        hp: int | None = None,
        sanity: int | None = None,
        xp_delta: int = 0,
        money_delta: int = 0,
        level: int | None = None,
        deaths_delta: int = 0,
        completed_delta: int = 0,
    ) -> TreasurePlayer:
        await self.ensure_player(user_id)
        clauses = [
            "xp = MAX(0, xp + ?)",
            "money = MAX(0, money + ?)",
            "deaths = deaths + ?",
            "adventures_completed = adventures_completed + ?",
            "updated_at = strftime('%s', 'now')",
        ]
        parameters: list[int] = [xp_delta, money_delta, deaths_delta, completed_delta]
        if hp is not None:
            clauses.append("hp = ?")
            parameters.append(hp)
        if sanity is not None:
            clauses.append("sanity = ?")
            parameters.append(sanity)
        if level is not None:
            clauses.append("level = ?")
            parameters.append(level)
        parameters.append(user_id)
        await self.database.execute(
            f"""
            UPDATE treasure_players
            SET {", ".join(clauses)}
            WHERE user_id = ?
            """,
            tuple(parameters),
        )
        player = await self.get_player(user_id)
        if player is None:
            raise RuntimeError("Failed to update treasure player.")
        return player

    async def set_player_class(self, *, user_id: int, class_key: str) -> TreasurePlayer:
        await self.ensure_player(user_id)
        await self.database.execute(
            """
            UPDATE treasure_players
            SET class_key = ?,
                updated_at = strftime('%s', 'now')
            WHERE user_id = ?
            """,
            (class_key, user_id),
        )
        player = await self.get_player(user_id)
        if player is None:
            raise RuntimeError("Failed to update treasure class.")
        return player

    async def set_player_guild(self, *, user_id: int, guild_key: str) -> TreasurePlayer:
        await self.ensure_player(user_id)
        await self.database.execute(
            """
            UPDATE treasure_players
            SET guild_key = ?,
                updated_at = strftime('%s', 'now')
            WHERE user_id = ?
            """,
            (guild_key, user_id),
        )
        player = await self.get_player(user_id)
        if player is None:
            raise RuntimeError("Failed to update treasure guild.")
        return player

    async def create_session(
        self,
        *,
        code: str,
        guild_id: int,
        owner_user_id: int,
        mode: str,
        level: int,
        biome: str,
        total_stages: int,
        party_user_ids: list[int],
        carried_item_ids: list[int],
        current_event: dict,
        status: str = "active",
    ) -> TreasureSession:
        await self.database.execute(
            """
            INSERT INTO treasure_sessions (
                code, guild_id, owner_user_id, mode, status, level, biome, total_stages,
                party_user_ids_json, carried_item_ids_json, current_event_json, started_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 'active' THEN strftime('%s', 'now') ELSE NULL END)
            """,
            (
                code,
                guild_id,
                owner_user_id,
                mode,
                status,
                level,
                biome,
                total_stages,
                json.dumps(party_user_ids),
                json.dumps(carried_item_ids),
                json.dumps(current_event),
                status,
            ),
        )
        session = await self.get_session_by_code(code)
        if session is None:
            raise RuntimeError("Failed to create treasure session.")
        return session

    async def get_active_session_for_user(self, user_id: int) -> TreasureSession | None:
        rows = await self.database.fetchall(
            """
            SELECT id, code, guild_id, owner_user_id, mode, status, level, biome, stage_index,
                   total_stages, clues, party_user_ids_json, current_event_json, carried_item_ids_json,
                   loot_item_ids_json, started_at, created_at, updated_at
            FROM treasure_sessions
            WHERE status IN ('active', 'lobby')
            ORDER BY id DESC
            LIMIT 20
            """
        )
        for row in rows:
            session = self._session_from_row(row)
            if user_id in session.party_user_ids:
                return session
        return None

    async def get_session_by_id(self, session_id: int) -> TreasureSession | None:
        row = await self.database.fetchone(
            """
            SELECT id, code, guild_id, owner_user_id, mode, status, level, biome, stage_index,
                   total_stages, clues, party_user_ids_json, current_event_json, carried_item_ids_json,
                   loot_item_ids_json, started_at, created_at, updated_at
            FROM treasure_sessions
            WHERE id = ?
            """,
            (session_id,),
        )
        if row is None:
            return None
        return self._session_from_row(row)

    async def get_session_by_code(self, code: str) -> TreasureSession | None:
        row = await self.database.fetchone(
            """
            SELECT id, code, guild_id, owner_user_id, mode, status, level, biome, stage_index,
                   total_stages, clues, party_user_ids_json, current_event_json, carried_item_ids_json,
                   loot_item_ids_json, started_at, created_at, updated_at
            FROM treasure_sessions
            WHERE code = ?
            """,
            (code.upper(),),
        )
        if row is None:
            return None
        return self._session_from_row(row)

    async def update_session(
        self,
        *,
        session: TreasureSession,
        status: str | None = None,
        stage_index: int | None = None,
        current_event: dict | None = None,
        party_user_ids: list[int] | None = None,
        loot_item_ids: list[int] | None = None,
        clues: int | None = None,
    ) -> TreasureSession:
        new_status = status or session.status
        await self.database.execute(
            """
            UPDATE treasure_sessions
            SET status = ?,
                stage_index = ?,
                clues = ?,
                current_event_json = ?,
                party_user_ids_json = ?,
                loot_item_ids_json = ?,
                started_at = CASE
                    WHEN ? = 'active' AND started_at IS NULL THEN strftime('%s', 'now')
                    ELSE started_at
                END,
                updated_at = strftime('%s', 'now')
            WHERE id = ?
            """,
            (
                new_status,
                session.stage_index if stage_index is None else stage_index,
                session.clues if clues is None else clues,
                json.dumps(session.current_event if current_event is None else current_event),
                json.dumps(session.party_user_ids if party_user_ids is None else party_user_ids),
                json.dumps(session.loot_item_ids if loot_item_ids is None else loot_item_ids),
                new_status,
                session.id,
            ),
        )
        updated = await self.get_session_by_code(session.code)
        if updated is None:
            raise RuntimeError("Failed to update treasure session.")
        return updated

    async def expire_stale_active_sessions(self, *, max_age_seconds: int, now: int) -> list[TreasureSession]:
        threshold = now - max_age_seconds
        rows = await self.database.fetchall(
            """
            SELECT id, code, guild_id, owner_user_id, mode, status, level, biome, stage_index,
                   total_stages, clues, party_user_ids_json, current_event_json, carried_item_ids_json,
                   loot_item_ids_json, started_at, created_at, updated_at
            FROM treasure_sessions
            WHERE status = 'active'
              AND COALESCE(started_at, created_at) <= ?
            ORDER BY id ASC
            """,
            (threshold,),
        )
        sessions = [self._session_from_row(row) for row in rows]
        if not sessions:
            return []

        placeholders = ",".join("?" for _ in sessions)
        expired_event = json.dumps(
            {
                "type": "expired",
                "text": "A aventura foi encerrada automaticamente por ultrapassar 30 minutos.",
            }
        )
        await self.database.execute(
            f"""
            UPDATE treasure_sessions
            SET status = 'expired',
                current_event_json = ?,
                updated_at = strftime('%s', 'now')
            WHERE id IN ({placeholders})
            """,
            (expired_event, *(session.id for session in sessions)),
        )
        return sessions

    async def set_item_status(self, *, item_id: int, owner_user_id: int, status: str) -> TreasureItem:
        await self.database.execute(
            """
            UPDATE treasure_items
            SET status = ?,
                updated_at = strftime('%s', 'now')
            WHERE id = ? AND owner_user_id = ?
            """,
            (status, item_id, owner_user_id),
        )
        item = await self.get_item(item_id)
        if item is None:
            raise RuntimeError("Failed to update treasure item.")
        return item

    async def unequip_items_by_slot(self, *, owner_user_id: int, slot: str) -> None:
        await self.database.execute(
            """
            UPDATE treasure_items
            SET status = 'inventory',
                updated_at = strftime('%s', 'now')
            WHERE owner_user_id = ? AND slot = ? AND status = 'equipped'
            """,
            (owner_user_id, slot),
        )

    async def count_equipped_by_slot(self, *, owner_user_id: int, slot: str) -> int:
        row = await self.database.fetchone(
            """
            SELECT COUNT(*) AS total
            FROM treasure_items
            WHERE owner_user_id = ? AND slot = ? AND status = 'equipped'
            """,
            (owner_user_id, slot),
        )
        return int(row["total"] if row is not None else 0)

    async def add_history(
        self,
        *,
        user_id: int,
        guild_id: int,
        session_code: str,
        level: int,
        biome: str,
        result: str,
        xp_delta: int,
        money_delta: int,
        sanity_delta: int,
        stages_completed: int,
    ) -> None:
        await self.database.execute(
            """
            INSERT INTO treasure_adventure_history (
                user_id, guild_id, session_code, level, biome, result, xp_delta,
                money_delta, sanity_delta, stages_completed
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, guild_id, session_code, level, biome, result, xp_delta, money_delta, sanity_delta, stages_completed),
        )

    async def add_item(
        self,
        *,
        owner_user_id: int | None,
        template_key: str,
        name: str,
        slot: str,
        rarity: str,
        min_level: int,
        durability: int,
        internal_value: int,
        market_price: int | None,
        is_cursed: bool,
        attributes: dict,
        effects: dict,
        status: str,
    ) -> TreasureItem:
        await self.database.execute(
            """
            INSERT INTO treasure_items (
                owner_user_id, template_key, name, slot, rarity, min_level, durability,
                max_durability, internal_value, market_price, is_cursed, attributes_json,
                effects_json, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_user_id,
                template_key,
                name,
                slot,
                rarity,
                min_level,
                durability,
                durability,
                internal_value,
                market_price,
                int(is_cursed),
                json.dumps(attributes),
                json.dumps(effects),
                status,
            ),
        )
        row = await self.database.fetchone("SELECT last_insert_rowid() AS id")
        item_id = row["id"]
        item = await self.get_item(item_id)
        if item is None:
            raise RuntimeError("Failed to create treasure item.")
        return item

    async def get_item(self, item_id: int) -> TreasureItem | None:
        row = await self.database.fetchone(
            """
            SELECT id, owner_user_id, template_key, name, slot, rarity, min_level, durability,
                   max_durability, internal_value, market_price, is_cursed, attributes_json,
                   effects_json, status
            FROM treasure_items
            WHERE id = ?
            """,
            (item_id,),
        )
        if row is None:
            return None
        return self._item_from_row(row)

    async def list_inventory(self, user_id: int, *, limit: int = 25) -> list[TreasureItem]:
        rows = await self.database.fetchall(
            """
            SELECT id, owner_user_id, template_key, name, slot, rarity, min_level, durability,
                   max_durability, internal_value, market_price, is_cursed, attributes_json,
                   effects_json, status
            FROM treasure_items
            WHERE owner_user_id = ? AND status IN ('inventory', 'equipped')
            ORDER BY rarity DESC, id DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        return [self._item_from_row(row) for row in rows]

    async def delete_items(self, item_ids: list[int]) -> None:
        if not item_ids:
            return
        placeholders = ",".join("?" for _ in item_ids)
        await self.database.execute(
            f"DELETE FROM treasure_items WHERE id IN ({placeholders})",
            tuple(item_ids),
        )

    async def create_market_listing(
        self,
        *,
        guild_id: int,
        seller_user_id: int,
        item_id: int,
        price: int,
    ) -> dict:
        await self.database.execute(
            """
            UPDATE treasure_items
            SET status = 'market',
                market_price = ?,
                updated_at = strftime('%s', 'now')
            WHERE id = ? AND owner_user_id = ?
            """,
            (price, item_id, seller_user_id),
        )
        await self.database.execute(
            """
            INSERT INTO treasure_market_listings (guild_id, item_id, seller_user_id, price)
            VALUES (?, ?, ?, ?)
            """,
            (guild_id, item_id, seller_user_id, price),
        )
        row = await self.database.fetchone("SELECT last_insert_rowid() AS id")
        listing = await self.get_market_listing(row["id"])
        if listing is None:
            raise RuntimeError("Failed to create treasure market listing.")
        return listing

    async def get_market_listing(self, listing_id: int) -> dict | None:
        row = await self.database.fetchone(
            """
            SELECT ml.id, ml.guild_id, ml.item_id, ml.seller_user_id, ml.price, ml.status,
                   ti.name, ti.rarity, ti.min_level, ti.market_price
            FROM treasure_market_listings ml
            JOIN treasure_items ti ON ti.id = ml.item_id
            WHERE ml.id = ?
            """,
            (listing_id,),
        )
        if row is None:
            return None
        return dict(row)

    async def list_market_listings(self, guild_id: int, *, limit: int = 10) -> list[dict]:
        rows = await self.database.fetchall(
            """
            SELECT ml.id, ml.guild_id, ml.item_id, ml.seller_user_id, ml.price, ml.status,
                   ti.name, ti.rarity, ti.min_level, ti.market_price
            FROM treasure_market_listings ml
            JOIN treasure_items ti ON ti.id = ml.item_id
            WHERE ml.guild_id = ? AND ml.status = 'active'
            ORDER BY ml.id DESC
            LIMIT ?
            """,
            (guild_id, limit),
        )
        return [dict(row) for row in rows]

    async def complete_market_listing(self, *, listing_id: int, buyer_user_id: int) -> None:
        listing = await self.get_market_listing(listing_id)
        if listing is None:
            raise RuntimeError("Market listing not found.")
        await self.database.execute(
            """
            UPDATE treasure_market_listings
            SET status = 'sold',
                updated_at = strftime('%s', 'now')
            WHERE id = ? AND status = 'active'
            """,
            (listing_id,),
        )
        await self.database.execute(
            """
            UPDATE treasure_items
            SET owner_user_id = ?,
                status = 'inventory',
                updated_at = strftime('%s', 'now')
            WHERE id = ?
            """,
            (buyer_user_id, listing["item_id"]),
        )

    @staticmethod
    def _player_from_row(row) -> TreasurePlayer:
        return TreasurePlayer(
            user_id=row["user_id"],
            level=row["level"],
            xp=row["xp"],
            money=row["money"],
            sanity=row["sanity"],
            hp=row["hp"],
            max_hp=row["max_hp"],
            shield=row["shield"],
            magic_resistance=row["magic_resistance"],
            physical_damage=row["physical_damage"],
            magic_damage=row["magic_damage"],
            attack_speed=row["attack_speed"],
            crit_chance=row["crit_chance"],
            luck=row["luck"],
            dexterity=row["dexterity"],
            precision=row["precision"],
            dodge=row["dodge"],
            class_key=row["class_key"],
            guild_key=row["guild_key"],
            adventures_completed=row["adventures_completed"],
            deaths=row["deaths"],
            reputation=row["reputation"],
        )

    @staticmethod
    def _session_from_row(row) -> TreasureSession:
        return TreasureSession(
            id=row["id"],
            code=row["code"],
            guild_id=row["guild_id"],
            owner_user_id=row["owner_user_id"],
            mode=row["mode"],
            status=row["status"],
            level=row["level"],
            biome=row["biome"],
            stage_index=row["stage_index"],
            total_stages=row["total_stages"],
            clues=row["clues"],
            party_user_ids=json.loads(row["party_user_ids_json"] or "[]"),
            current_event=json.loads(row["current_event_json"] or "{}"),
            carried_item_ids=json.loads(row["carried_item_ids_json"] or "[]"),
            loot_item_ids=json.loads(row["loot_item_ids_json"] or "[]"),
            started_at=int(row["started_at"]) if row["started_at"] is not None else None,
            created_at=int(row["created_at"]),
            updated_at=int(row["updated_at"]),
        )

    @staticmethod
    def _item_from_row(row) -> TreasureItem:
        return TreasureItem(
            id=row["id"],
            owner_user_id=row["owner_user_id"],
            template_key=row["template_key"],
            name=row["name"],
            slot=row["slot"],
            rarity=row["rarity"],
            min_level=row["min_level"],
            durability=row["durability"],
            max_durability=row["max_durability"],
            internal_value=row["internal_value"],
            market_price=row["market_price"],
            is_cursed=bool(row["is_cursed"]),
            attributes=json.loads(row["attributes_json"] or "{}"),
            effects=json.loads(row["effects_json"] or "{}"),
            status=row["status"],
        )
