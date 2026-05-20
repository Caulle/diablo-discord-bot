from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from bot.models.pokemon_capture import PokemonCapture
from bot.models.pokemon_trade import PokemonTradeOffer
from bot.repositories.pokemon_repository import PokemonRepository


class PokemonTradeError(Exception):
    """Base trade error."""


class InvalidTradeOfferError(PokemonTradeError):
    """Raised when a trade offer is invalid."""


class PokemonTradeService:
    TRADE_TIMEOUT_SECONDS = 180

    def __init__(self, repository: PokemonRepository) -> None:
        self.repository = repository
        self._offers: dict[tuple[int, int, int], PokemonTradeOffer] = {}

    async def create_trade_offer(
        self,
        *,
        guild_id: int,
        requester_id: int,
        target_id: int,
        requester_capture_id: int,
        target_capture_id: int,
    ) -> tuple[PokemonTradeOffer, PokemonCapture, PokemonCapture]:
        if requester_id == target_id:
            raise InvalidTradeOfferError("Voce nao pode trocar Pokemon com voce mesmo.")

        requester_capture = await self.repository.get_capture(guild_id, requester_capture_id)
        target_capture = await self.repository.get_capture(guild_id, target_capture_id)

        if requester_capture is None:
            raise InvalidTradeOfferError("Nao encontrei o Pokemon que voce quer oferecer.")
        if target_capture is None:
            raise InvalidTradeOfferError("Nao encontrei o Pokemon que voce quer receber.")
        if requester_capture.user_id != requester_id:
            raise InvalidTradeOfferError("Esse Pokemon nao pertence a voce.")
        if target_capture.user_id != target_id:
            raise InvalidTradeOfferError("Esse Pokemon nao pertence ao usuario alvo.")

        offer = PokemonTradeOffer(
            guild_id=guild_id,
            requester_id=requester_id,
            target_id=target_id,
            requester_capture_id=requester_capture_id,
            target_capture_id=target_capture_id,
            created_at=int(datetime.now(tz=UTC).timestamp()),
        )
        self._offers[(guild_id, requester_id, target_id)] = offer
        return offer, requester_capture, target_capture

    async def accept_trade_offer(
        self,
        *,
        guild_id: int,
        requester_id: int,
        target_id: int,
    ) -> tuple[PokemonCapture, PokemonCapture]:
        offer = self._offers.get((guild_id, requester_id, target_id))
        if offer is None:
            raise InvalidTradeOfferError("Nao existe uma troca pendente entre esses usuarios.")

        requester_capture = await self.repository.get_capture(guild_id, offer.requester_capture_id)
        target_capture = await self.repository.get_capture(guild_id, offer.target_capture_id)

        if requester_capture is None or requester_capture.user_id != requester_id:
            self._offers.pop((guild_id, requester_id, target_id), None)
            raise InvalidTradeOfferError("O Pokemon oferecido nao esta mais disponivel.")
        if target_capture is None or target_capture.user_id != target_id:
            self._offers.pop((guild_id, requester_id, target_id), None)
            raise InvalidTradeOfferError("O Pokemon solicitado nao esta mais disponivel.")

        await self.repository.swap_capture_owners(
            guild_id=guild_id,
            first_capture_id=requester_capture.id,
            first_new_owner_id=target_id,
            second_capture_id=target_capture.id,
            second_new_owner_id=requester_id,
        )
        self._offers.pop((guild_id, requester_id, target_id), None)
        return requester_capture, target_capture

    def cancel_offer(self, guild_id: int, requester_id: int, target_id: int) -> None:
        self._offers.pop((guild_id, requester_id, target_id), None)

    async def expire_offer_later(self, guild_id: int, requester_id: int, target_id: int) -> None:
        await asyncio.sleep(self.TRADE_TIMEOUT_SECONDS)
        self._offers.pop((guild_id, requester_id, target_id), None)
