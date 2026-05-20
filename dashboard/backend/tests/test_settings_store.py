import unittest
from pathlib import Path
import shutil
from uuid import uuid4

from app.config import get_settings
from app.services.settings_store import (
    ensure_guild_settings,
    ensure_pokemon_settings,
    get_log_settings,
    update_guild_settings,
    update_log_settings,
    update_pokemon_settings,
)


class SettingsStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.original_database_url = get_settings().bot_database_url
        self.temp_dir = Path.cwd() / ".test-data" / uuid4().hex
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        db_path = self.temp_dir / "settings.sqlite3"
        get_settings().bot_database_url = f"sqlite:///{db_path}"

    async def asyncTearDown(self) -> None:
        get_settings().bot_database_url = self.original_database_url
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_ensure_guild_settings_creates_default_record(self) -> None:
        settings = await ensure_guild_settings(123)

        self.assertEqual(settings.guild_id, 123)
        self.assertEqual(settings.prefix, "d_")
        self.assertIsNone(settings.command_channel_id)
        self.assertIsNone(settings.log_channel_id)
        self.assertIsNone(settings.auto_role_id)
        self.assertIsNone(settings.dj_role_id)

    async def test_update_guild_settings_updates_and_clears_values(self) -> None:
        updated = await update_guild_settings(
            123,
            prefix="!",
            command_channel_id="1495307882550268000",
            log_channel_id="1495302563459891200",
            auto_role_id="1138491426099970200",
            dj_role_id="1138491426099970201",
        )

        self.assertEqual(updated.prefix, "!")
        self.assertEqual(updated.command_channel_id, "1495307882550268000")
        self.assertEqual(updated.log_channel_id, "1495302563459891200")
        self.assertEqual(updated.auto_role_id, "1138491426099970200")
        self.assertEqual(updated.dj_role_id, "1138491426099970201")

        cleared = await update_guild_settings(
            123,
            clear_command_channel=True,
            clear_log_channel=True,
            clear_auto_role=True,
            clear_dj_role=True,
        )

        self.assertIsNone(cleared.command_channel_id)
        self.assertIsNone(cleared.log_channel_id)
        self.assertIsNone(cleared.auto_role_id)
        self.assertIsNone(cleared.dj_role_id)

    async def test_log_settings_default_to_enabled_and_update_individual_events(self) -> None:
        defaults = await get_log_settings(123)

        self.assertTrue(defaults.events)
        self.assertTrue(all(event.enabled for event in defaults.events))

        updated = await update_log_settings(
            123,
            {
                "member_join": False,
                "message_delete": False,
            },
        )
        enabled_by_key = {event.key: event.enabled for event in updated.events}

        self.assertFalse(enabled_by_key["member_join"])
        self.assertFalse(enabled_by_key["message_delete"])
        self.assertTrue(enabled_by_key["member_leave"])

    async def test_pokemon_settings_updates_spawn_tuning(self) -> None:
        defaults = await ensure_pokemon_settings(123)

        self.assertEqual(defaults.check_interval_seconds, 300)
        self.assertEqual(defaults.base_spawn_chance, 10)

        updated = await update_pokemon_settings(
            123,
            spawn_channel_id="1495307882550268000",
            check_interval_seconds=120,
            base_spawn_chance=25,
            spawn_chance_increment=7,
            min_seconds_between_spawns=600,
            capture_window_seconds=240,
        )

        self.assertEqual(updated.spawn_channel_id, "1495307882550268000")
        self.assertEqual(updated.check_interval_seconds, 120)
        self.assertEqual(updated.base_spawn_chance, 25)
        self.assertEqual(updated.spawn_chance_increment, 7)
        self.assertEqual(updated.min_seconds_between_spawns, 600)
        self.assertEqual(updated.capture_window_seconds, 240)
