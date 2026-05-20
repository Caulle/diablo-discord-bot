from __future__ import annotations

import random
from datetime import UTC, datetime

from bot.models.horse_race import Horse, HorseRaceResult, HorseRaceState
from bot.repositories.horse_race_repository import HorseRaceRepository
from bot.services.economy.economy_service import EconomyService


class HorseRaceCooldownError(Exception):
    def __init__(self, retry_at: int) -> None:
        super().__init__("Horse race is on cooldown.")
        self.retry_at = retry_at


class InvalidHorseError(Exception):
    pass


class InvalidBetError(Exception):
    pass


class HorseRaceService:
    COOLDOWN_SECONDS = 30 * 60
    FINISH_LINE = 18
    MIN_BET = 1
    HORSES = [
        Horse("azul", "Azul", "🔵🐎"),
        Horse("verde", "Verde", "🟢🐎"),
        Horse("amarelo", "Amarelo", "🟡🐎"),
        Horse("vermelho", "Vermelho", "🔴🐎"),
        Horse("branco", "Branco", "⚪🐎"),
        Horse("preto", "Preto", "⚫🐎"),
    ]

    def __init__(
        self,
        repository: HorseRaceRepository,
        economy_service: EconomyService,
    ) -> None:
        self.repository = repository
        self.economy_service = economy_service

    async def prepare_race(
        self,
        *,
        guild_id: int,
        user_id: int,
        horse_key: str,
        bet_amount: int,
    ) -> HorseRaceState:
        profile = await self.repository.ensure_profile(guild_id, user_id)
        now = int(datetime.now(tz=UTC).timestamp())
        if profile.last_raced_at is not None:
            retry_at = profile.last_raced_at + self.COOLDOWN_SECONDS
            if now < retry_at:
                raise HorseRaceCooldownError(retry_at)

        chosen_horse = self.get_horse(horse_key)
        if chosen_horse is None:
            raise InvalidHorseError("Escolha um cavalo valido: azul, verde, amarelo, vermelho, branco ou preto.")
        if bet_amount < self.MIN_BET:
            raise InvalidBetError("A aposta precisa ser maior que zero.")

        await self.economy_service.spend_user_balance(
            guild_id=guild_id,
            user_id=user_id,
            amount=bet_amount,
            source="horse_race_bet",
            description=f"Aposta na corrida de cavalo ({chosen_horse.name}).",
        )
        await self.repository.update_last_raced_at(guild_id, user_id, now)

        return HorseRaceState(
            horses=self.HORSES,
            positions={horse.key: 0 for horse in self.HORSES},
            finish_line=self.FINISH_LINE,
            chosen_horse_key=chosen_horse.key,
            bet_amount=bet_amount,
        )

    async def finish_race(
        self,
        *,
        guild_id: int,
        user_id: int,
        state: HorseRaceState,
    ) -> HorseRaceResult:
        winner = max(
            state.horses,
            key=lambda horse: (state.positions[horse.key], random.random()),
        )
        chosen_horse = self.get_horse(state.chosen_horse_key)
        if chosen_horse is None:
            raise RuntimeError("Chosen horse disappeared.")

        won = winner.key == chosen_horse.key
        payout = state.bet_amount * 2 if won else 0
        if won:
            await self.economy_service.reward_user(
                guild_id=guild_id,
                user_id=user_id,
                amount=payout,
                source="horse_race_win",
                description=f"Vitoria na corrida de cavalo ({winner.name}).",
            )

        return HorseRaceResult(
            winner=winner,
            chosen_horse=chosen_horse,
            bet_amount=state.bet_amount,
            payout=payout,
            won=won,
        )

    @classmethod
    def advance(cls, state: HorseRaceState) -> HorseRaceState:
        positions = dict(state.positions)
        for horse in state.horses:
            positions[horse.key] = min(
                state.finish_line,
                positions[horse.key] + random.randint(1, 4),
            )
        return HorseRaceState(
            horses=state.horses,
            positions=positions,
            finish_line=state.finish_line,
            chosen_horse_key=state.chosen_horse_key,
            bet_amount=state.bet_amount,
        )

    @classmethod
    def has_finished(cls, state: HorseRaceState) -> bool:
        return any(position >= state.finish_line for position in state.positions.values())

    @classmethod
    def render_track(cls, state: HorseRaceState) -> str:
        lines = []
        for horse in state.horses:
            position = state.positions[horse.key]
            before = "─" * position
            after = "─" * max(0, state.finish_line - position)
            chosen = " 👈 sua aposta" if horse.key == state.chosen_horse_key else ""
            lines.append(f"{horse.marker} {before}{horse.marker}{after}🏁 {horse.name}{chosen}")
        return "\n".join(lines)

    @classmethod
    def get_horse(cls, horse_key: str) -> Horse | None:
        normalized = horse_key.strip().lower()
        aliases = {
            "blue": "azul",
            "green": "verde",
            "yellow": "amarelo",
            "red": "vermelho",
            "white": "branco",
            "black": "preto",
        }
        normalized = aliases.get(normalized, normalized)
        return next((horse for horse in cls.HORSES if horse.key == normalized), None)

    @classmethod
    def format_horses(cls) -> str:
        return "\n".join(f"`{horse.key}` - {horse.marker} {horse.name}" for horse in cls.HORSES)
