from __future__ import annotations

from dataclasses import dataclass

from bot.models.pokemon_capture import PokemonCapture
from bot.repositories.pokemon_repository import PokemonRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.pokemon.pokedex_service import PokedexService


class PokemonEconomyError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class PokemonSellResult:
    capture: PokemonCapture
    amount: int
    balance_after: int


@dataclass(frozen=True, slots=True)
class PokemonBatchSellResult:
    captures: list[PokemonCapture]
    amount: int
    balance_after: int


@dataclass(frozen=True, slots=True)
class PokemonDismantleResult:
    capture: PokemonCapture
    amount: int
    species_dust_after: int


@dataclass(frozen=True, slots=True)
class PokemonDustSellResult:
    pokemon_id: int
    pokemon_name: str
    amount: int
    unit_value: int
    total: int
    species_dust_after: int
    balance_after: int


@dataclass(frozen=True, slots=True)
class PokemonCoinConvertResult:
    pokecoin_amount: int
    coin_amount: int
    pokecoin_balance_after: int
    coin_balance_after: int


@dataclass(frozen=True, slots=True)
class PokemonShinyResult:
    capture: PokemonCapture
    cost: int
    species_dust_after: int


class PokemonEconomyService:
    POKEDOLLAR_NAME = "Pokecoin"
    POKEDOLLAR_SYMBOL = "₱"
    POKEDOLLAR_SYMBOL = "PC"
    RARITY_SELL_VALUES = {
        "common": 40,
        "uncommon": 80,
        "rare": 210,
        "ultra_rare": 600,
        "mythical": 4_050,
        "legendary": 8_400,
    }
    RARITY_SPECIES_DUST_VALUES = {
        "common": 5,
        "uncommon": 8,
        "rare": 14,
        "ultra_rare": 24,
        "mythical": 45,
        "legendary": 70,
    }
    RARITY_SPECIES_DUST_SELL_UNIT_VALUES = {
        "common": 8,
        "uncommon": 10,
        "rare": 15,
        "ultra_rare": 25,
        "mythical": 90,
        "legendary": 120,
    }
    RARITY_SHINY_COSTS = {
        "common": 50_000,
        "uncommon": 80_000,
        "rare": 140_000,
        "ultra_rare": 2_400_000,
        "mythical": 5_000_000,
        "legendary": 7_500_000,
    }
    SHINY_VALUE_MULTIPLIER = 2
    POKEDOLLAR_SHOP_PRICE_MULTIPLIER = 2
    POKECOIN_TO_COIN_NUMERATOR = 1
    POKECOIN_TO_COIN_DENOMINATOR = 2

    def __init__(
        self,
        *,
        repository: PokemonRepository,
        pokedex_service: PokedexService,
        economy_service: EconomyService | None = None,
    ) -> None:
        self.repository = repository
        self.pokedex_service = pokedex_service
        self.economy_service = economy_service

    async def sell_capture(self, *, guild_id: int, user_id: int, capture_id: int) -> PokemonSellResult:
        capture = await self._get_owned_capture(guild_id, user_id, capture_id)
        rarity = await self._resolve_rarity(capture)
        amount = self.sell_value_for_rarity(rarity, is_shiny=capture.is_shiny)

        await self.repository.delete_capture(user_id=user_id, capture_id=capture.id)
        account = await self.repository.add_pokedollars(
            user_id=user_id,
            amount=amount,
            source="pokemon_sell",
            description=f"Venda de Pokemon: {capture.pokemon_name}.",
        )
        return PokemonSellResult(capture=capture, amount=amount, balance_after=account.balance)

    async def sell_captures(
        self,
        *,
        guild_id: int,
        user_id: int,
        capture_ids: list[int],
    ) -> PokemonBatchSellResult:
        unique_capture_ids = list(dict.fromkeys(capture_ids))
        if not unique_capture_ids:
            raise PokemonEconomyError("Selecione pelo menos um Pokemon para vender.")

        captures: list[PokemonCapture] = []
        total_amount = 0
        for capture_id in unique_capture_ids:
            capture = await self._get_owned_capture(guild_id, user_id, capture_id)
            rarity = await self._resolve_rarity(capture)
            total_amount += self.sell_value_for_rarity(rarity, is_shiny=capture.is_shiny)
            captures.append(capture)

        for capture in captures:
            await self.repository.delete_capture(user_id=user_id, capture_id=capture.id)

        account = await self.repository.add_pokedollars(
            user_id=user_id,
            amount=total_amount,
            source="pokemon_sell_batch",
            description=f"Venda em lote de {len(captures)} Pokemon.",
        )
        return PokemonBatchSellResult(
            captures=captures,
            amount=total_amount,
            balance_after=account.balance,
        )

    async def dismantle_capture(
        self,
        *,
        guild_id: int,
        user_id: int,
        capture_id: int,
    ) -> PokemonDismantleResult:
        capture = await self._get_owned_capture(guild_id, user_id, capture_id)
        rarity = await self._resolve_rarity(capture)
        amount = self.species_dust_value_for_rarity(rarity, is_shiny=capture.is_shiny)

        await self.repository.delete_capture(user_id=user_id, capture_id=capture.id)
        dust = await self.repository.add_species_dust(
            user_id=user_id,
            pokemon_id=capture.pokemon_id,
            pokemon_name=capture.pokemon_name,
            amount=amount,
            source="pokemon_dismantle",
            description=f"Pokemon desfeito: {capture.pokemon_name}.",
        )
        return PokemonDismantleResult(capture=capture, amount=amount, species_dust_after=dust.amount)

    async def sell_species_dust(
        self,
        *,
        user_id: int,
        pokemon: str,
        amount: int | None = None,
    ) -> PokemonDustSellResult:
        dust = await self.repository.find_species_dust(user_id=user_id, pokemon=pokemon)
        if dust is None or dust.amount <= 0:
            raise PokemonEconomyError("Voce nao tem dust dessa especie.")

        amount_to_sell = dust.amount if amount is None else amount
        if amount_to_sell <= 0:
            raise PokemonEconomyError("A quantidade de dust precisa ser maior que zero.")
        if amount_to_sell > dust.amount:
            raise PokemonEconomyError(f"Voce tem apenas {dust.amount} dust de {dust.pokemon_name}.")

        rarity = await self._resolve_rarity_by_species_id(dust.pokemon_id)
        unit_value = self.species_dust_sell_unit_value_for_rarity(rarity)
        total = amount_to_sell * unit_value
        updated_dust = await self.repository.spend_species_dust(
            user_id=user_id,
            pokemon_id=dust.pokemon_id,
            pokemon_name=dust.pokemon_name,
            amount=amount_to_sell,
            source="pokemon_dust_sell",
            description=f"Venda de dust especifico: {dust.pokemon_name}.",
        )
        account = await self.repository.add_pokedollars(
            user_id=user_id,
            amount=total,
            source="pokemon_dust_sell",
            description=f"Venda de {amount_to_sell} dust de {dust.pokemon_name}.",
        )
        return PokemonDustSellResult(
            pokemon_id=dust.pokemon_id,
            pokemon_name=dust.pokemon_name,
            amount=amount_to_sell,
            unit_value=unit_value,
            total=total,
            species_dust_after=updated_dust.amount,
            balance_after=account.balance,
        )

    async def convert_pokecoins_to_coins(
        self,
        *,
        guild_id: int,
        user_id: int,
        pokecoin_amount: int,
    ) -> PokemonCoinConvertResult:
        if self.economy_service is None:
            raise PokemonEconomyError("Conversao indisponivel: economia principal nao configurada.")
        if pokecoin_amount <= 0:
            raise PokemonEconomyError("A quantidade de Pokecoins precisa ser maior que zero.")

        coin_amount = self.pokecoins_to_coins(pokecoin_amount)
        if coin_amount <= 0:
            raise PokemonEconomyError("A conversao minima e de 2 Pokecoins para 1 moeda.")

        try:
            pokecoin_account = await self.repository.spend_pokedollars(
                user_id=user_id,
                amount=pokecoin_amount,
                source="pokemon_coin_convert",
                description=f"Conversao de {pokecoin_amount} Pokecoins para moedas normais.",
            )
        except ValueError as exc:
            raise PokemonEconomyError("Pokecoins insuficientes para essa conversao.") from exc

        coin_account = await self.economy_service.reward_user(
            guild_id=guild_id,
            user_id=user_id,
            amount=coin_amount,
            source="pokemon_coin_convert",
            description=f"Conversao de {pokecoin_amount} Pokecoins.",
        )
        return PokemonCoinConvertResult(
            pokecoin_amount=pokecoin_amount,
            coin_amount=coin_amount,
            pokecoin_balance_after=pokecoin_account.balance,
            coin_balance_after=coin_account.balance,
        )

    async def make_shiny(self, *, guild_id: int, user_id: int, capture_id: int) -> PokemonShinyResult:
        capture = await self._get_owned_capture(guild_id, user_id, capture_id)
        if capture.is_shiny:
            raise PokemonEconomyError("Esse Pokemon ja e shiny.")

        rarity = await self._resolve_rarity(capture)
        cost = self.shiny_cost_for_rarity(rarity)
        try:
            dust = await self.repository.spend_species_dust(
                user_id=user_id,
                pokemon_id=capture.pokemon_id,
                pokemon_name=capture.pokemon_name,
                amount=cost,
                source="pokemon_shiny",
                description=f"Transformacao shiny: {capture.pokemon_name}.",
            )
        except ValueError as exc:
            raise PokemonEconomyError(
                f"Dust especifico insuficiente. Voce precisa de {cost} dust de {capture.pokemon_name}."
            ) from exc
        shiny_image_url = self.pokedex_service.shiny_image_url_for_id(capture.pokemon_id)
        await self.repository.mark_capture_shiny(capture.id, shiny_image_url)
        return PokemonShinyResult(capture=capture, cost=cost, species_dust_after=dust.amount)

    async def _get_owned_capture(self, guild_id: int, user_id: int, capture_id: int) -> PokemonCapture:
        capture = await self.repository.get_capture(guild_id, capture_id)
        if capture is None:
            raise PokemonEconomyError("Nao encontrei esse Pokemon.")
        if capture.user_id != user_id:
            raise PokemonEconomyError("Esse Pokemon nao pertence a voce.")
        return capture

    async def _resolve_rarity(self, capture: PokemonCapture) -> str:
        try:
            species = await self.pokedex_service.get_pokemon(str(capture.pokemon_id))
        except RuntimeError:
            return capture.rarity or "common"

        if species.rarity != capture.rarity:
            await self.repository.update_capture_rarity(capture.id, species.rarity)
        return species.rarity

    async def _resolve_rarity_by_species_id(self, pokemon_id: int) -> str:
        try:
            species = await self.pokedex_service.get_pokemon(str(pokemon_id))
        except RuntimeError:
            return "common"
        return species.rarity

    @classmethod
    def sell_value_for_rarity(cls, rarity: str, *, is_shiny: bool = False) -> int:
        value = cls.RARITY_SELL_VALUES.get(rarity, cls.RARITY_SELL_VALUES["common"])
        return value * cls.SHINY_VALUE_MULTIPLIER if is_shiny else value

    @classmethod
    def species_dust_value_for_rarity(cls, rarity: str, *, is_shiny: bool = False) -> int:
        value = cls.RARITY_SPECIES_DUST_VALUES.get(rarity, cls.RARITY_SPECIES_DUST_VALUES["common"])
        return value * cls.SHINY_VALUE_MULTIPLIER if is_shiny else value

    @classmethod
    def species_dust_sell_unit_value_for_rarity(cls, rarity: str) -> int:
        return cls.RARITY_SPECIES_DUST_SELL_UNIT_VALUES.get(
            rarity,
            cls.RARITY_SPECIES_DUST_SELL_UNIT_VALUES["common"],
        )

    @classmethod
    def shiny_cost_for_rarity(cls, rarity: str) -> int:
        return cls.RARITY_SHINY_COSTS.get(rarity, cls.RARITY_SHINY_COSTS["common"])

    @classmethod
    def pokedollar_shop_price(cls, coin_price: int) -> int:
        return coin_price * cls.POKEDOLLAR_SHOP_PRICE_MULTIPLIER

    @classmethod
    def pokecoins_to_coins(cls, pokecoin_amount: int) -> int:
        return pokecoin_amount * cls.POKECOIN_TO_COIN_NUMERATOR // cls.POKECOIN_TO_COIN_DENOMINATOR

    @classmethod
    def format_pokedollars(cls, amount: int) -> str:
        return f"{cls.POKEDOLLAR_SYMBOL} {amount:,}".replace(",", ".")
