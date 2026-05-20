from __future__ import annotations

import unittest

from bot.models.pokemon_battle import PokemonBattleMove
from bot.models.pokemon_capture import PokemonCapture
from bot.services.pokemon.battle_shop_service import PokemonShopError, PokemonShopService


class PokemonBattleShopServiceTests(unittest.IsolatedAsyncioTestCase):
    def test_prices_scale_with_move_power(self) -> None:
        self.assertEqual(1500, PokemonShopService.price_for_move(40))
        self.assertEqual(2500, PokemonShopService.price_for_move(60))
        self.assertEqual(3500, PokemonShopService.price_for_move(75))
        self.assertEqual(5000, PokemonShopService.price_for_move(90))
        self.assertEqual(6500, PokemonShopService.price_for_move(100))

    async def test_buy_move_unlocks_for_specific_capture(self) -> None:
        repository = _FakeBattleRepository()
        economy = _FakeEconomyService()
        service = PokemonShopService(
            repository=repository,
            pokemon_repository=_FakePokemonRepository(),
            economy_service=economy,
            data_service=_FakeBattleDataService([_move("Flamethrower")]),
        )
        capture = _capture(capture_id=55, user_id=10)

        move = await service.buy_move(
            guild_id=1,
            user_id=10,
            capture=capture,
            move_key="flamethrower",
        )

        self.assertEqual("flamethrower", move.key)
        self.assertEqual((1, 10, 55, "flamethrower"), repository.unlocked[0])
        self.assertEqual(5000, economy.spent[0])

    async def test_buy_move_rejects_unlearnable_move(self) -> None:
        service = PokemonShopService(
            repository=_FakeBattleRepository(),
            pokemon_repository=_FakePokemonRepository(),
            economy_service=_FakeEconomyService(),
            data_service=_FakeBattleDataService([_move("Tackle")]),
        )

        with self.assertRaises(PokemonShopError):
            await service.buy_move(
                guild_id=1,
                user_id=10,
                capture=_capture(capture_id=55, user_id=10),
                move_key="flamethrower",
            )

    async def test_buy_item_can_use_pokedollar_at_double_coin_price(self) -> None:
        pokemon_repository = _FakePokemonRepository()
        service = PokemonShopService(
            repository=_FakeBattleRepository(),
            pokemon_repository=pokemon_repository,
            economy_service=_FakeEconomyService(),
            data_service=_FakeBattleDataService([]),
        )

        item = await service.buy_item(
            guild_id=1,
            user_id=10,
            item_key="potion",
            currency="pokedollar",
        )

        self.assertEqual("potion", item.key)
        self.assertEqual(300, pokemon_repository.spent_pokedollars[0])


class _FakeBattleRepository:
    def __init__(self) -> None:
        self.unlocked: list[tuple[int, int, int, str]] = []
        self.items: list[tuple[int, int, str, int]] = []

    async def has_move(self, guild_id: int, user_id: int, capture_id: int, move_name: str) -> bool:
        return (guild_id, user_id, capture_id, move_name) in self.unlocked

    async def unlock_move(self, *, guild_id: int, user_id: int, capture_id: int, move_name: str) -> None:
        self.unlocked.append((guild_id, user_id, capture_id, move_name))

    async def add_item(self, *, guild_id: int, user_id: int, item_key: str, quantity: int) -> None:
        self.items.append((guild_id, user_id, item_key, quantity))


class _FakeEconomyService:
    def __init__(self) -> None:
        self.spent: list[int] = []

    async def spend_user_balance(self, **kwargs):
        self.spent.append(kwargs["amount"])


class _FakePokemonRepository:
    def __init__(self) -> None:
        self.spent_pokedollars: list[int] = []

    async def spend_pokedollars(self, **kwargs):
        self.spent_pokedollars.append(kwargs["amount"])


class _FakeBattleDataService:
    def __init__(self, moves: list[PokemonBattleMove]) -> None:
        self.moves = moves

    async def list_learnable_damaging_moves(self, pokemon_id: int):
        return self.moves


def _move(name: str) -> PokemonBattleMove:
    return PokemonBattleMove(
        id=1,
        name=name,
        type_name="fire",
        damage_class="special",
        power=90,
        accuracy=100,
        priority=0,
        pp=15,
        target="selected-pokemon",
    )


def _capture(capture_id: int, user_id: int) -> PokemonCapture:
    return PokemonCapture(
        id=capture_id,
        guild_id=1,
        user_id=user_id,
        pokemon_id=4,
        pokemon_name="Charmander",
        image_url="https://example.com/charmander.png",
        captured_at=1,
    )


if __name__ == "__main__":
    unittest.main()
