from __future__ import annotations

import tempfile
from pathlib import Path
import unittest

from bot.database.connection import Database
from bot.database.schema import initialize_schema
from bot.repositories.treasure_hunt_repository import TreasureHuntRepository
from bot.services.treasure_hunt.game_api import TreasureHuntError, TreasureHuntGameAPI


class TreasureHuntGameApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp_root = Path(__file__).resolve().parents[1] / ".test_tmp"
        temp_root.mkdir(exist_ok=True)
        self.temp_dir = tempfile.TemporaryDirectory(dir=temp_root)
        db_path = Path(self.temp_dir.name) / "treasure.sqlite3"
        self.database = Database(f"sqlite:///{db_path}")
        await self.database.connect()
        await initialize_schema(self.database)
        self.repository = TreasureHuntRepository(self.database)
        self.api = TreasureHuntGameAPI(self.repository)
        self.user_id = 852728578541748244
        self.guild_id = 1138490955226431550

    async def asyncTearDown(self) -> None:
        await self.database.close()
        self.temp_dir.cleanup()

    async def test_combat_does_not_advance_stage_until_victory(self) -> None:
        await self.repository.ensure_player(self.user_id)
        session = await self.repository.create_session(
            code="COMBAT",
            guild_id=self.guild_id,
            owner_user_id=self.user_id,
            mode="solo",
            level=2,
            biome="pantano",
            total_stages=6,
            party_user_ids=[self.user_id],
            carried_item_ids=[],
            current_event={
                "type": "combat",
                "rank": "combat",
                "biome": "pantano",
                "level": 2,
                "monster_name": "Servo do Pantano",
                "monster_hp": 999,
                "monster_max_hp": 999,
                "monster_damage": 11,
                "monster_dodge": 0,
                "status": None,
            },
        )

        result = await self.api.perform_action(
            guild_id=self.guild_id,
            user_id=self.user_id,
            action="light_attack",
        )

        self.assertEqual(result.session.id, session.id)
        self.assertEqual(result.session.stage_index, 0)
        self.assertEqual(result.session.current_event["type"], "combat")
        self.assertGreater(result.session.current_event["monster_hp"], 0)

    async def test_adventure_starts_with_three_path_choices(self) -> None:
        player = await self.repository.ensure_player(self.user_id)
        adventures = await self.api.get_available_adventures(player.user_id)

        result = await self.api.start_solo_adventure(
            guild_id=self.guild_id,
            user_id=self.user_id,
            adventure_key=adventures[0]["key"],
        )

        self.assertEqual(result.session.current_event["type"], "choice")
        self.assertEqual(len(result.session.current_event["choices"]), 3)
        self.assertIn("choose_path:0", self.api.available_actions_for_event(result.session.current_event))

    async def test_path_choice_reveals_event_without_advancing_stage(self) -> None:
        player = await self.repository.ensure_player(self.user_id)
        adventures = await self.api.get_available_adventures(player.user_id)
        started = await self.api.start_solo_adventure(
            guild_id=self.guild_id,
            user_id=self.user_id,
            adventure_key=adventures[0]["key"],
        )

        result = await self.api.perform_action(
            guild_id=self.guild_id,
            user_id=self.user_id,
            action="choose_path:0",
        )

        self.assertEqual(result.session.id, started.session.id)
        self.assertEqual(result.session.stage_index, 0)
        self.assertNotEqual(result.session.current_event["type"], "choice")
        self.assertEqual(result.session.clues, 0)

    async def test_exploration_can_collect_investigation_clues(self) -> None:
        await self.repository.ensure_player(self.user_id)
        session = await self.repository.create_session(
            code="CLUES",
            guild_id=self.guild_id,
            owner_user_id=self.user_id,
            mode="solo",
            level=1,
            biome="ruinas",
            total_stages=6,
            party_user_ids=[self.user_id],
            carried_item_ids=[],
            current_event={
                "type": "path",
                "biome": "ruinas",
                "level": 1,
                "text": "Marcas antigas cruzam o piso.",
            },
        )

        original_roll = self.api._roll_stat_check
        self.api._roll_stat_check = lambda player, trait, difficulty: {  # type: ignore[method-assign]
            "success": True,
            "roll": difficulty,
            "difficulty": difficulty,
            "trait": trait,
        }
        try:
            result = await self.api.perform_action(
                guild_id=self.guild_id,
                user_id=self.user_id,
                action="interact",
            )
        finally:
            self.api._roll_stat_check = original_roll  # type: ignore[method-assign]

        self.assertEqual(result.session.id, session.id)
        self.assertEqual(result.session.clues, 1)
        self.assertEqual(result.session.stage_index, 1)

    async def test_zero_sanity_fails_adventure(self) -> None:
        await self.repository.ensure_player(self.user_id)
        await self.repository.update_player_state(user_id=self.user_id, sanity=1)
        session = await self.repository.create_session(
            code="SANITY",
            guild_id=self.guild_id,
            owner_user_id=self.user_id,
            mode="solo",
            level=10,
            biome="abismo",
            total_stages=6,
            party_user_ids=[self.user_id],
            carried_item_ids=[],
            current_event={
                "type": "psychological",
                "biome": "abismo",
                "level": 10,
                "text": "A sala dobra para dentro.",
            },
        )

        result = await self.api.perform_action(
            guild_id=self.guild_id,
            user_id=self.user_id,
            action="path",
        )

        self.assertEqual(result.session.id, session.id)
        self.assertEqual(result.session.status, "failed")
        self.assertEqual(result.player.sanity, 0)

    async def test_invalid_event_action_does_not_apply_hesitation_damage(self) -> None:
        player = await self.repository.ensure_player(self.user_id)
        await self.repository.create_session(
            code="BADACT",
            guild_id=self.guild_id,
            owner_user_id=self.user_id,
            mode="solo",
            level=2,
            biome="pantano",
            total_stages=6,
            party_user_ids=[self.user_id],
            carried_item_ids=[],
            current_event={
                "type": "combat",
                "rank": "combat",
                "biome": "pantano",
                "level": 2,
                "monster_name": "Servo do Pantano",
                "monster_hp": 999,
                "monster_max_hp": 999,
                "monster_damage": 11,
                "monster_dodge": 0,
                "status": None,
            },
        )

        with self.assertRaises(TreasureHuntError):
            await self.api.perform_action(
                guild_id=self.guild_id,
                user_id=self.user_id,
                action="interact",
            )

        unchanged = await self.repository.get_player(self.user_id)
        self.assertIsNotNone(unchanged)
        self.assertEqual(unchanged.hp, player.hp)

    async def test_player_has_dexterity_and_basic_combat_actions(self) -> None:
        player = await self.repository.ensure_player(self.user_id)
        self.assertGreater(player.dexterity, 0)

        actions = self.api.available_actions_for_event({"type": "combat"})
        self.assertIn("light_attack", actions)
        self.assertIn("heavy_attack", actions)
        self.assertIn("skill:guarded_stance", actions)
        self.assertIn("skill:quick_focus", actions)
        self.assertIn("skill:arcane_spark", actions)

        light = self.api._combat_attack_profile(player, "light_attack")
        heavy = self.api._combat_attack_profile(player, "heavy_attack")
        self.assertGreater(light["hit_chance"], heavy["hit_chance"])
        self.assertGreater(heavy["base_damage"], light["base_damage"])

    async def test_active_adventure_expires_after_timeout(self) -> None:
        player = await self.repository.ensure_player(self.user_id)
        adventures = await self.api.get_available_adventures(player.user_id)
        started = await self.api.start_solo_adventure(
            guild_id=self.guild_id,
            user_id=self.user_id,
            adventure_key=adventures[0]["key"],
        )

        await self.database.execute(
            """
            UPDATE treasure_sessions
            SET started_at = strftime('%s', 'now') - 1801
            WHERE id = ?
            """,
            (started.session.id,),
        )

        expired_sessions = await self.api.expire_stale_adventures(max_age_seconds=1800)
        active_session = await self.repository.get_active_session_for_user(self.user_id)
        expired_session = await self.repository.get_session_by_id(started.session.id)

        self.assertEqual([session.id for session in expired_sessions], [started.session.id])
        self.assertIsNone(active_session)
        self.assertEqual(expired_session.status, "expired")

    async def test_toggle_item_equipment(self) -> None:
        await self.repository.ensure_player(self.user_id)
        item = await self.repository.add_item(
            owner_user_id=self.user_id,
            template_key="test_ring",
            name="Anel de Teste",
            slot="anel",
            rarity="comum",
            min_level=1,
            durability=100,
            internal_value=10,
            market_price=20,
            is_cursed=False,
            attributes={},
            effects={},
            status="inventory",
        )

        equipped = await self.api.toggle_item_equipment(user_id=self.user_id, item_id=item.id)
        equipped_item = await self.repository.get_item(item.id)
        self.assertEqual(equipped.title, "Equipamento equipado")
        self.assertEqual(equipped_item.status, "equipped")

        removed = await self.api.toggle_item_equipment(user_id=self.user_id, item_id=item.id)
        removed_item = await self.repository.get_item(item.id)
        self.assertEqual(removed.title, "Equipamento removido")
        self.assertEqual(removed_item.status, "inventory")


if __name__ == "__main__":
    unittest.main()
