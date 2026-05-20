from __future__ import annotations

import logging
from datetime import UTC, datetime

import discord

from bot.repositories.season_repository import SeasonRepository


class SeasonService:
    ROLE_NAMES = {
        "level": "Temporada: Top Nivel",
        "voice": "Temporada: Top Call",
        "messages": "Temporada: Top Mensagens",
        "economy": "Temporada: Top Economia",
    }

    def __init__(self, repository: SeasonRepository) -> None:
        self.repository = repository
        self.logger = logging.getLogger(self.__class__.__name__)

    @staticmethod
    def current_season_key() -> str:
        return datetime.now(tz=UTC).strftime("%Y-%m")

    @staticmethod
    def previous_season_key(current_key: str | None = None) -> str:
        current_key = current_key or SeasonService.current_season_key()
        year, month = (int(part) for part in current_key.split("-"))
        if month == 1:
            return f"{year - 1}-12"
        return f"{year}-{month - 1:02d}"

    async def initialize_guild_state(self, guild_id: int) -> None:
        current = self.current_season_key()
        last_processed = await self.repository.get_last_processed_season(guild_id)
        if last_processed is None:
            await self.repository.set_last_processed_season(guild_id, current)

    async def process_monthly_rollover(self, guild: discord.Guild) -> None:
        current = self.current_season_key()
        last_processed = await self.repository.get_last_processed_season(guild.id)
        if last_processed is None:
            await self.repository.set_last_processed_season(guild.id, current)
            return

        if last_processed == current:
            return

        reward_season = self.previous_season_key(current)
        for category in self.ROLE_NAMES:
            await self._apply_category_reward(guild, category, reward_season)

        await self.repository.set_last_processed_season(guild.id, current)

    async def _apply_category_reward(
        self,
        guild: discord.Guild,
        category: str,
        reward_season: str,
    ) -> None:
        role = await self._get_or_create_reward_role(guild, category)
        top = await self.repository.get_top_user(guild.id, reward_season, category)
        state = await self.repository.get_reward_state(guild.id, category)
        previous_user_id = state["user_id"] if state is not None else None

        if previous_user_id is not None:
            previous_member = guild.get_member(previous_user_id)
            if previous_member is not None and role in previous_member.roles:
                await previous_member.remove_roles(role, reason="Atualizacao mensal de temporada")

        if top is None:
            await self.repository.set_reward_state(guild.id, category, role.id, None, reward_season)
            return

        user_id, value = top
        member = guild.get_member(user_id)
        if member is not None and role not in member.roles:
            await member.add_roles(role, reason=f"Vencedor da temporada {reward_season}: {category}")

        await self.repository.set_reward_state(guild.id, category, role.id, user_id, reward_season)
        self.logger.info(
            "Applied season reward | guild=%s category=%s user=%s value=%s season=%s",
            guild.id,
            category,
            user_id,
            value,
            reward_season,
        )

    async def _get_or_create_reward_role(self, guild: discord.Guild, category: str) -> discord.Role:
        role_name = self.ROLE_NAMES[category]
        existing_role = discord.utils.get(guild.roles, name=role_name)
        if existing_role is not None:
            return existing_role

        return await guild.create_role(
            name=role_name,
            reason="Cargo automatico de recompensa mensal de temporada",
        )
