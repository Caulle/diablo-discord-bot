from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bot.database.connection import Database
from bot.models.fishing_profile import FishingProfile
from bot.repositories.fishing_repository import FishingRepository
from bot.services.minigames.fishing_service import FishingService, FishingUpgradeRequirementError


class FishingServiceTests(unittest.IsolatedAsyncioTestCase):
    def test_fish_pool_is_exclusive_by_equipment_tier(self) -> None:
        base_profile = _profile(has_upgraded_rod=False, has_harpoon=False)
        rod_profile = _profile(has_upgraded_rod=True, has_harpoon=False)
        harpoon_profile = _profile(has_upgraded_rod=True, has_harpoon=True)

        self.assertEqual(
            ["Inicial"],
            sorted({fish.tier for fish in FishingService.get_available_fish(base_profile)}),
        )
        self.assertEqual(
            ["Vara melhorada"],
            sorted({fish.tier for fish in FishingService.get_available_fish(rod_profile)}),
        )
        self.assertEqual(
            ["Arpao"],
            sorted({fish.tier for fish in FishingService.get_available_fish(harpoon_profile)}),
        )

    async def test_buying_fishing_upgrades_resets_cooldown_timestamp(self) -> None:
        temp_root = Path(__file__).resolve().parents[1] / ".test-tmp"
        temp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root, ignore_cleanup_errors=True) as temp_dir:
            database_path = (Path(temp_dir) / "bot.sqlite3").as_posix()
            database = Database(f"sqlite:///{database_path}")
            await database.connect()
            try:
                await database.execute(
                    """
                    CREATE TABLE fishing_profiles (
                        guild_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        has_upgraded_rod INTEGER NOT NULL DEFAULT 0,
                        has_harpoon INTEGER NOT NULL DEFAULT 0,
                        last_fished_at INTEGER,
                        failed_fishing_attempts INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (guild_id, user_id)
                    )
                    """
                )
                repository = FishingRepository(database)
                await repository.update_last_fished_at(guild_id=123, user_id=456, fished_at=1_700_000_000)

                rod_profile = await repository.set_upgraded_rod(guild_id=123, user_id=456)
                self.assertTrue(rod_profile.has_upgraded_rod)
                self.assertIsNone(rod_profile.last_fished_at)

                await repository.update_last_fished_at(guild_id=123, user_id=456, fished_at=1_700_000_100)
                harpoon_profile = await repository.set_harpoon(guild_id=123, user_id=456)
                self.assertTrue(harpoon_profile.has_harpoon)
                self.assertIsNone(harpoon_profile.last_fished_at)
            finally:
                await database.close()

    async def test_failed_fishing_attempts_increment_and_reset(self) -> None:
        temp_root = Path(__file__).resolve().parents[1] / ".test-tmp"
        temp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root, ignore_cleanup_errors=True) as temp_dir:
            database_path = (Path(temp_dir) / "bot.sqlite3").as_posix()
            database = Database(f"sqlite:///{database_path}")
            await database.connect()
            try:
                await database.execute(
                    """
                    CREATE TABLE fishing_profiles (
                        guild_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        has_upgraded_rod INTEGER NOT NULL DEFAULT 0,
                        has_harpoon INTEGER NOT NULL DEFAULT 0,
                        last_fished_at INTEGER,
                        failed_fishing_attempts INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (guild_id, user_id)
                    )
                    """
                )
                repository = FishingRepository(database)

                await repository.update_after_fishing(
                    guild_id=123,
                    user_id=456,
                    fished_at=1_700_000_000,
                    caught_anything=False,
                )
                failed_profile = await repository.get_profile(guild_id=123, user_id=456)
                self.assertIsNotNone(failed_profile)
                self.assertEqual(1, failed_profile.failed_fishing_attempts)

                await repository.update_after_fishing(
                    guild_id=123,
                    user_id=456,
                    fished_at=1_700_000_100,
                    caught_anything=True,
                )
                caught_profile = await repository.get_profile(guild_id=123, user_id=456)
                self.assertIsNotNone(caught_profile)
                self.assertEqual(0, caught_profile.failed_fishing_attempts)
            finally:
                await database.close()

    async def test_harpoon_requires_upgraded_rod(self) -> None:
        repository = _FakeFishingRepository(
            _profile(has_upgraded_rod=False, has_harpoon=False)
        )
        economy_service = _FakeEconomyService()
        service = FishingService(
            fishing_repository=repository,
            economy_service=economy_service,
        )

        with self.assertRaises(FishingUpgradeRequirementError):
            await service.buy_harpoon(guild_id=123, user_id=456)

        self.assertEqual(0, economy_service.spend_calls)
        self.assertFalse(repository.harpoon_was_set)

    def test_configured_line_rates(self) -> None:
        self.assertAlmostEqual(
            1 / 9,
            FishingService.get_base_line_catch_rate(_profile(has_upgraded_rod=False, has_harpoon=False)),
        )
        self.assertAlmostEqual(
            2 / 9,
            FishingService.get_base_line_catch_rate(_profile(has_upgraded_rod=True, has_harpoon=False)),
        )
        self.assertAlmostEqual(
            0.20,
            FishingService.get_base_line_catch_rate(_profile(has_upgraded_rod=True, has_harpoon=True)),
        )

    def test_upgraded_rod_rate_drops_after_each_catch(self) -> None:
        profile = _profile(has_upgraded_rod=True, has_harpoon=False)
        with patch("bot.services.minigames.fishing_service.random.random") as random_mock:
            random_mock.side_effect = [0.21, 0.18, 0.17, 0.12, 0.13]

            grid = FishingService._build_fishing_grid(
                profile=profile,
                available_fish=FishingService.get_available_fish(profile),
                row_count=5,
                column_count=3,
            )

        self.assertEqual(3, len(FishingService._get_catches(grid)))

    def test_harpoon_rate_drops_after_each_catch(self) -> None:
        profile = _profile(has_upgraded_rod=True, has_harpoon=True)
        with patch("bot.services.minigames.fishing_service.random.random") as random_mock:
            random_mock.side_effect = [0.19, 0.18, 0.16, 0.15, 0.13]

            grid = FishingService._build_fishing_grid(
                profile=profile,
                available_fish=FishingService.get_available_fish(profile),
                row_count=5,
                column_count=4,
            )

        self.assertEqual(3, len(FishingService._get_catches(grid)))

    def test_failed_attempt_bonus_is_applied_to_next_fishing_rate(self) -> None:
        profile = _profile(has_upgraded_rod=True, has_harpoon=False, failed_fishing_attempts=2)

        self.assertAlmostEqual((2 / 9) + 0.06, FishingService.get_current_line_catch_rate(profile))
        with patch("bot.services.minigames.fishing_service.random.random") as random_mock:
            random_mock.side_effect = [0.25, 0.99, 0.99, 0.99, 0.99]

            grid = FishingService._build_fishing_grid(
                profile=profile,
                available_fish=FishingService.get_available_fish(profile),
                row_count=5,
                column_count=3,
            )

        self.assertEqual(1, len(FishingService._get_catches(grid)))


def _profile(
    *,
    has_upgraded_rod: bool,
    has_harpoon: bool,
    failed_fishing_attempts: int = 0,
) -> FishingProfile:
    return FishingProfile(
        guild_id=123,
        user_id=456,
        has_upgraded_rod=has_upgraded_rod,
        has_harpoon=has_harpoon,
        last_fished_at=None,
        failed_fishing_attempts=failed_fishing_attempts,
    )


class _FakeFishingRepository:
    def __init__(self, profile: FishingProfile) -> None:
        self.profile = profile
        self.harpoon_was_set = False

    async def ensure_profile(self, guild_id: int, user_id: int) -> FishingProfile:
        return self.profile

    async def set_harpoon(self, guild_id: int, user_id: int) -> FishingProfile:
        self.harpoon_was_set = True
        return _profile(has_upgraded_rod=True, has_harpoon=True)


class _FakeEconomyService:
    def __init__(self) -> None:
        self.spend_calls = 0

    async def spend_user_balance(self, **kwargs) -> None:
        self.spend_calls += 1
