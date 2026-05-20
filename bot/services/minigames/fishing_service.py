from __future__ import annotations

import random
from datetime import UTC, datetime

from bot.models.fishing_profile import FishingProfile
from bot.models.fishing_result import FishDefinition, FishingCatch, FishingResult
from bot.repositories.fishing_repository import FishingRepository
from bot.services.economy.economy_service import EconomyService


class FishingCooldownError(Exception):
    def __init__(self, retry_at: int) -> None:
        super().__init__("Fishing is on cooldown.")
        self.retry_at = retry_at


class FishingUpgradeAlreadyOwnedError(Exception):
    pass


class FishingUpgradeRequirementError(Exception):
    pass


class FishingService:
    BASE_COOLDOWN_SECONDS = 15 * 60
    ROD_UPGRADE_COOLDOWN_SECONDS = 20 * 60
    HARPOON_COOLDOWN_SECONDS = 10 * 60
    BASE_ROWS = 3
    ROD_UPGRADE_EXTRA_ROWS = 2
    BASE_COLUMNS = 3
    HARPOON_EXTRA_COLUMNS = 1
    ROD_UPGRADE_COST = 7500
    HARPOON_COST = 25000
    ROD_UPGRADE_LINE_CATCH_RATE = 2 / 9
    ROD_UPGRADE_POST_CATCH_PENALTY = 0.05
    HARPOON_LINE_CATCH_RATE = 0.20
    HARPOON_POST_CATCH_PENALTY = 0.03
    FAILED_ATTEMPT_BONUS_RATE = 0.03

    STARTER_FISH = [
        FishDefinition("🐟", "Peixe", 50, "Inicial"),
        FishDefinition("🐠", "Peixe tropical", 65, "Inicial"),
        FishDefinition("🐡", "Baiacu", 80, "Inicial"),
    ]
    UPGRADED_ROD_FISH = [
        FishDefinition("🦐", "Camarao", 65, "Vara melhorada"),
        FishDefinition("🦀", "Caranguejo", 75, "Vara melhorada"),
        FishDefinition("🐙", "Polvo", 90, "Vara melhorada"),
        FishDefinition("🦑", "Lula", 120, "Vara melhorada"),
        FishDefinition("🦞", "Lagosta", 150, "Vara melhorada"),
    ]
    HARPOON_FISH = [
        FishDefinition("🐬", "Golfinho", 75, "Arpao"),
        FishDefinition("🦭", "Foca", 90, "Arpao"),
        FishDefinition("🦈", "Tubarao", 150, "Arpao"),
        FishDefinition("🐊", "Jacare", 180, "Arpao"),
        FishDefinition("🐋", "Baleia", 250, "Arpao"),
    ]

    def __init__(
        self,
        fishing_repository: FishingRepository,
        economy_service: EconomyService,
    ) -> None:
        self.fishing_repository = fishing_repository
        self.economy_service = economy_service

    async def get_or_create_profile(self, guild_id: int, user_id: int) -> FishingProfile:
        return await self.fishing_repository.ensure_profile(guild_id, user_id)

    async def fish(self, guild_id: int, user_id: int) -> FishingResult:
        profile = await self.fishing_repository.ensure_profile(guild_id, user_id)
        now = int(datetime.now(tz=UTC).timestamp())
        retry_at = self.get_next_available_at(profile)

        if profile.last_fished_at is not None and now < retry_at:
            raise FishingCooldownError(retry_at)

        available_fish = self.get_available_fish(profile)
        row_count, column_count = self.get_grid_size(profile)
        grid = self._build_fishing_grid(
            profile=profile,
            available_fish=available_fish,
            row_count=row_count,
            column_count=column_count,
        )
        catches = self._get_catches(grid)
        total_reward = sum(catch.fish.value for catch in catches)

        await self.fishing_repository.update_after_fishing(
            guild_id,
            user_id,
            fished_at=now,
            caught_anything=bool(catches),
        )
        if total_reward > 0:
            await self.economy_service.reward_user(
                guild_id=guild_id,
                user_id=user_id,
                amount=total_reward,
                source="fishing",
                description=self.format_catches(catches),
            )

        return FishingResult(
            grid=grid,
            catches=catches,
            total_reward=total_reward,
            next_available_at=now + self.get_cooldown_seconds(profile),
        )

    async def buy_rod_upgrade(self, guild_id: int, user_id: int) -> FishingProfile:
        profile = await self.fishing_repository.ensure_profile(guild_id, user_id)
        if profile.has_upgraded_rod:
            raise FishingUpgradeAlreadyOwnedError("Voce ja possui a vara de pesca melhorada.")

        await self.economy_service.spend_user_balance(
            guild_id=guild_id,
            user_id=user_id,
            amount=self.ROD_UPGRADE_COST,
            source="fishing_upgrade",
            description="Compra da vara de pesca melhorada.",
        )
        return await self.fishing_repository.set_upgraded_rod(guild_id, user_id)

    async def buy_harpoon(self, guild_id: int, user_id: int) -> FishingProfile:
        profile = await self.fishing_repository.ensure_profile(guild_id, user_id)
        if profile.has_harpoon:
            raise FishingUpgradeAlreadyOwnedError("Voce ja possui o arpao.")
        if not profile.has_upgraded_rod:
            raise FishingUpgradeRequirementError("Compre a vara melhorada antes de comprar o arpao.")

        await self.economy_service.spend_user_balance(
            guild_id=guild_id,
            user_id=user_id,
            amount=self.HARPOON_COST,
            source="fishing_upgrade",
            description="Compra do arpao.",
        )
        return await self.fishing_repository.set_harpoon(guild_id, user_id)

    def get_next_available_at(self, profile: FishingProfile) -> int:
        if profile.last_fished_at is None:
            return 0
        return profile.last_fished_at + self.get_cooldown_seconds(profile)

    @classmethod
    def get_cooldown_seconds(cls, profile: FishingProfile) -> int:
        if profile.has_harpoon:
            return cls.HARPOON_COOLDOWN_SECONDS
        if profile.has_upgraded_rod:
            return cls.ROD_UPGRADE_COOLDOWN_SECONDS
        return cls.BASE_COOLDOWN_SECONDS

    @classmethod
    def get_grid_size(cls, profile: FishingProfile) -> tuple[int, int]:
        rows = cls.BASE_ROWS
        columns = cls.BASE_COLUMNS

        if profile.has_upgraded_rod:
            rows += cls.ROD_UPGRADE_EXTRA_ROWS
        if profile.has_harpoon:
            columns += cls.HARPOON_EXTRA_COLUMNS

        return rows, columns

    @classmethod
    def get_available_fish(cls, profile: FishingProfile) -> list[FishDefinition]:
        if profile.has_harpoon:
            return list(cls.HARPOON_FISH)
        if profile.has_upgraded_rod:
            return list(cls.UPGRADED_ROD_FISH)
        return list(cls.STARTER_FISH)

    @classmethod
    def get_base_line_catch_rate(cls, profile: FishingProfile) -> float:
        if profile.has_harpoon:
            return cls.HARPOON_LINE_CATCH_RATE
        if profile.has_upgraded_rod:
            return cls.ROD_UPGRADE_LINE_CATCH_RATE

        fish_count = len(cls.STARTER_FISH)
        return 1 / fish_count ** (cls.BASE_COLUMNS - 1)

    @classmethod
    def get_failed_attempt_bonus_rate(cls, profile: FishingProfile) -> float:
        return max(0, profile.failed_fishing_attempts) * cls.FAILED_ATTEMPT_BONUS_RATE

    @classmethod
    def get_current_line_catch_rate(cls, profile: FishingProfile) -> float:
        return min(1.0, cls.get_base_line_catch_rate(profile) + cls.get_failed_attempt_bonus_rate(profile))

    @classmethod
    def get_post_catch_penalty(cls, profile: FishingProfile) -> float:
        if profile.has_harpoon:
            return cls.HARPOON_POST_CATCH_PENALTY
        if profile.has_upgraded_rod:
            return cls.ROD_UPGRADE_POST_CATCH_PENALTY
        return 0

    @classmethod
    def _build_fishing_grid(
        cls,
        *,
        profile: FishingProfile,
        available_fish: list[FishDefinition],
        row_count: int,
        column_count: int,
    ) -> list[list[FishDefinition]]:
        current_line_rate = cls.get_current_line_catch_rate(profile)
        post_catch_penalty = cls.get_post_catch_penalty(profile)
        grid = []

        for _ in range(row_count):
            if random.random() < current_line_rate:
                fish = random.choice(available_fish)
                grid.append([fish for _ in range(column_count)])
                current_line_rate = max(0, current_line_rate - post_catch_penalty)
                continue

            grid.append(cls._build_miss_row(available_fish, column_count))

        return grid

    @staticmethod
    def _build_miss_row(
        available_fish: list[FishDefinition],
        column_count: int,
    ) -> list[FishDefinition]:
        row = [random.choice(available_fish) for _ in range(column_count)]
        if not row or not all(fish.emoji == row[0].emoji for fish in row):
            return row

        alternatives = [fish for fish in available_fish if fish.emoji != row[0].emoji]
        if alternatives:
            row[-1] = random.choice(alternatives)
        return row

    @staticmethod
    def format_grid(grid: list[list[FishDefinition]]) -> str:
        return "\n".join(" ".join(fish.emoji for fish in row) for row in grid)

    @staticmethod
    def format_catches(catches: list[FishingCatch]) -> str:
        if not catches:
            return "Pescaria sem captura."
        return ", ".join(
            f"{catch.fish.emoji} {catch.fish.name} ({catch.fish.value})"
            for catch in catches
        )

    @staticmethod
    def _get_catches(grid: list[list[FishDefinition]]) -> list[FishingCatch]:
        catches = []
        for row_index, row in enumerate(grid, start=1):
            if row and all(fish.emoji == row[0].emoji for fish in row):
                catches.append(FishingCatch(fish=row[0], row_index=row_index))
        return catches
