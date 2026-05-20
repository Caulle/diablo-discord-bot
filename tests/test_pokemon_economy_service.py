from __future__ import annotations

import unittest
from types import SimpleNamespace

from bot.models.economy_account import EconomyAccount
from bot.models.pokemon_capture import PokemonCapture
from bot.models.pokemon_economy import PokemonDollarAccount, PokemonSpeciesDust
from bot.services.pokemon.pokemon_economy_service import PokemonEconomyService


class PokemonEconomyServiceTests(unittest.IsolatedAsyncioTestCase):
    def test_shiny_costs_scale_by_rarity(self) -> None:
        self.assertEqual(50_000, PokemonEconomyService.shiny_cost_for_rarity("common"))
        self.assertEqual(80_000, PokemonEconomyService.shiny_cost_for_rarity("uncommon"))
        self.assertEqual(140_000, PokemonEconomyService.shiny_cost_for_rarity("rare"))
        self.assertEqual(2_400_000, PokemonEconomyService.shiny_cost_for_rarity("ultra_rare"))
        self.assertEqual(5_000_000, PokemonEconomyService.shiny_cost_for_rarity("mythical"))
        self.assertEqual(7_500_000, PokemonEconomyService.shiny_cost_for_rarity("legendary"))

    def test_dust_economy_uses_legendary_as_highest_tier(self) -> None:
        expected_sell_values = {
            "common": 40,
            "uncommon": 80,
            "rare": 210,
            "ultra_rare": 600,
            "mythical": 4_050,
            "legendary": 8_400,
        }
        expected_dust = {
            "common": 5,
            "uncommon": 8,
            "rare": 14,
            "ultra_rare": 24,
            "mythical": 45,
            "legendary": 70,
        }
        expected_unit_values = {
            "common": 8,
            "uncommon": 10,
            "rare": 15,
            "ultra_rare": 25,
            "mythical": 90,
            "legendary": 120,
        }

        for rarity, dust_amount in expected_dust.items():
            self.assertEqual(expected_sell_values[rarity], PokemonEconomyService.sell_value_for_rarity(rarity))
            self.assertEqual(dust_amount, PokemonEconomyService.species_dust_value_for_rarity(rarity))
            self.assertEqual(
                expected_unit_values[rarity],
                PokemonEconomyService.species_dust_sell_unit_value_for_rarity(rarity),
            )

        self.assertGreater(
            PokemonEconomyService.species_dust_value_for_rarity("legendary"),
            PokemonEconomyService.species_dust_value_for_rarity("mythical"),
        )
        self.assertGreater(
            PokemonEconomyService.species_dust_sell_unit_value_for_rarity("legendary"),
            PokemonEconomyService.species_dust_sell_unit_value_for_rarity("mythical"),
        )
        self.assertGreater(
            PokemonEconomyService.sell_value_for_rarity("legendary"),
            PokemonEconomyService.sell_value_for_rarity("mythical"),
        )

    async def test_make_shiny_spends_dust_from_capture_species_only(self) -> None:
        repository = _FakePokemonRepository()
        repository.captures[10] = _capture(capture_id=10, pokemon_id=74, pokemon_name="Geodude")
        repository.dust[(1, 74)] = _dust(user_id=1, pokemon_id=74, pokemon_name="Geodude", amount=60_000)
        repository.dust[(1, 95)] = _dust(user_id=1, pokemon_id=95, pokemon_name="Onix", amount=999)
        service = PokemonEconomyService(repository=repository, pokedex_service=_FakePokedexService())

        result = await service.make_shiny(guild_id=123, user_id=1, capture_id=10)

        self.assertEqual("Geodude", result.capture.pokemon_name)
        self.assertEqual(50_000, result.cost)
        self.assertEqual(10_000, result.species_dust_after)
        self.assertEqual(999, repository.dust[(1, 95)].amount)
        self.assertEqual((10, "https://img.example/shiny/74.png"), repository.marked_shiny[0])

    async def test_sell_species_dust_rewards_pokecoins(self) -> None:
        repository = _FakePokemonRepository()
        repository.dust[(1, 74)] = _dust(user_id=1, pokemon_id=74, pokemon_name="Geodude", amount=7)
        service = PokemonEconomyService(repository=repository, pokedex_service=_FakePokedexService())

        result = await service.sell_species_dust(user_id=1, pokemon="geodude", amount=3)

        self.assertEqual(3, result.amount)
        self.assertEqual(8, result.unit_value)
        self.assertEqual(24, result.total)
        self.assertEqual(4, result.species_dust_after)
        self.assertEqual(24, result.balance_after)

    async def test_sell_captures_batch_rewards_pokecoins_once_per_unique_capture(self) -> None:
        repository = _FakePokemonRepository()
        repository.captures[10] = _capture(capture_id=10, pokemon_id=74, pokemon_name="Geodude")
        repository.captures[11] = _capture(capture_id=11, pokemon_id=95, pokemon_name="Onix")
        service = PokemonEconomyService(repository=repository, pokedex_service=_FakePokedexService())

        result = await service.sell_captures(
            guild_id=123,
            user_id=1,
            capture_ids=[10, 11, 10],
        )

        self.assertEqual(2, len(result.captures))
        self.assertEqual(80, result.amount)
        self.assertEqual(80, result.balance_after)
        self.assertNotIn(10, repository.captures)
        self.assertNotIn(11, repository.captures)

    async def test_convert_pokecoins_to_server_coins(self) -> None:
        repository = _FakePokemonRepository()
        repository.accounts[1] = _account(user_id=1, balance=100)
        economy = _FakeEconomyService()
        service = PokemonEconomyService(
            repository=repository,
            pokedex_service=_FakePokedexService(),
            economy_service=economy,
        )

        result = await service.convert_pokecoins_to_coins(
            guild_id=123,
            user_id=1,
            pokecoin_amount=40,
        )

        self.assertEqual(40, result.pokecoin_amount)
        self.assertEqual(20, result.coin_amount)
        self.assertEqual(60, result.pokecoin_balance_after)
        self.assertEqual(20, result.coin_balance_after)


class _FakePokemonRepository:
    def __init__(self) -> None:
        self.captures: dict[int, PokemonCapture] = {}
        self.dust: dict[tuple[int, int], PokemonSpeciesDust] = {}
        self.accounts: dict[int, PokemonDollarAccount] = {}
        self.marked_shiny: list[tuple[int, str]] = []

    async def get_capture(self, guild_id: int, capture_id: int) -> PokemonCapture | None:
        return self.captures.get(capture_id)

    async def update_capture_rarity(self, capture_id: int, rarity: str) -> None:
        capture = self.captures[capture_id]
        self.captures[capture_id] = PokemonCapture(
            id=capture.id,
            guild_id=capture.guild_id,
            user_id=capture.user_id,
            pokemon_id=capture.pokemon_id,
            pokemon_name=capture.pokemon_name,
            image_url=capture.image_url,
            captured_at=capture.captured_at,
            rarity=rarity,
            is_shiny=capture.is_shiny,
        )

    async def mark_capture_shiny(self, capture_id: int, shiny_image_url: str) -> None:
        self.marked_shiny.append((capture_id, shiny_image_url))

    async def delete_capture(self, *, user_id: int, capture_id: int) -> None:
        capture = self.captures[capture_id]
        if capture.user_id != user_id:
            raise ValueError("Capture does not belong to user.")
        del self.captures[capture_id]

    async def spend_species_dust(self, **kwargs) -> PokemonSpeciesDust:
        user_id = kwargs["user_id"]
        pokemon_id = kwargs["pokemon_id"]
        amount = kwargs["amount"]
        key = (user_id, pokemon_id)
        dust = self.dust[key]
        if dust.amount < amount:
            raise ValueError("Insufficient species dust.")
        updated = _dust(
            user_id=user_id,
            pokemon_id=pokemon_id,
            pokemon_name=dust.pokemon_name,
            amount=dust.amount - amount,
        )
        self.dust[key] = updated
        return updated

    async def find_species_dust(self, *, user_id: int, pokemon: str) -> PokemonSpeciesDust | None:
        for (candidate_user_id, _), dust in self.dust.items():
            if candidate_user_id == user_id and dust.pokemon_name.lower() == pokemon.lower():
                return dust
        return None

    async def add_pokedollars(self, *, user_id: int, amount: int, source: str, description: str) -> PokemonDollarAccount:
        account = self.accounts.get(user_id, _account(user_id=user_id, balance=0))
        updated = _account(user_id=user_id, balance=account.balance + amount)
        self.accounts[user_id] = updated
        return updated

    async def spend_pokedollars(self, *, user_id: int, amount: int, source: str, description: str) -> PokemonDollarAccount:
        account = self.accounts.get(user_id, _account(user_id=user_id, balance=0))
        if account.balance < amount:
            raise ValueError("Insufficient Pokemon dollars.")
        updated = _account(user_id=user_id, balance=account.balance - amount)
        self.accounts[user_id] = updated
        return updated


class _FakePokedexService:
    async def get_pokemon(self, name_or_id: str):
        return SimpleNamespace(rarity="common")

    def shiny_image_url_for_id(self, pokemon_id: int) -> str:
        return f"https://img.example/shiny/{pokemon_id}.png"


class _FakeEconomyService:
    def __init__(self) -> None:
        self.balance = 0

    async def reward_user(self, *, guild_id: int, user_id: int, amount: int, source: str, description: str):
        self.balance += amount
        return EconomyAccount(
            guild_id=guild_id,
            user_id=user_id,
            balance=self.balance,
            last_daily_at=None,
            created_at="now",
            updated_at="now",
        )


def _capture(*, capture_id: int, pokemon_id: int, pokemon_name: str) -> PokemonCapture:
    return PokemonCapture(
        id=capture_id,
        guild_id=123,
        user_id=1,
        pokemon_id=pokemon_id,
        pokemon_name=pokemon_name,
        image_url=f"https://img.example/{pokemon_id}.png",
        captured_at=1,
        rarity="common",
        is_shiny=False,
    )


def _dust(*, user_id: int, pokemon_id: int, pokemon_name: str, amount: int) -> PokemonSpeciesDust:
    return PokemonSpeciesDust(
        user_id=user_id,
        pokemon_id=pokemon_id,
        pokemon_name=pokemon_name,
        amount=amount,
        updated_at=1,
    )


def _account(*, user_id: int, balance: int) -> PokemonDollarAccount:
    return PokemonDollarAccount(
        user_id=user_id,
        balance=balance,
        created_at="now",
        updated_at="now",
    )


if __name__ == "__main__":
    unittest.main()
