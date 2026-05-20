from __future__ import annotations

from bot.models.pokemon_battle_shop import PokemonShopItem, PokemonUserItem, PokemonUserMove
from bot.models.pokemon_capture import PokemonCapture
from bot.repositories.pokemon_battle_repository import PokemonBattleRepository
from bot.repositories.pokemon_repository import PokemonRepository
from bot.services.economy.economy_service import EconomyService
from bot.services.pokemon.battle_data_service import PokemonBattleDataService
from bot.services.pokemon.pokemon_economy_service import PokemonEconomyService


class PokemonShopError(Exception):
    pass


class PokemonShopService:
    BATTLE_ITEMS = [
        PokemonShopItem("potion", "Pocao", "Recupera 20 HP em batalha.", 150, "item"),
        PokemonShopItem("super-potion", "Super Pocao", "Recupera 50 HP em batalha.", 700, "item"),
        PokemonShopItem("hyper-potion", "Hiper Pocao", "Recupera 120 HP em batalha.", 1500, "item"),
        PokemonShopItem("max-potion", "Pocao Maxima", "Recupera todo o HP em batalha.", 3500, "item"),
    ]

    def __init__(
        self,
        *,
        repository: PokemonBattleRepository,
        pokemon_repository: PokemonRepository,
        economy_service: EconomyService,
        data_service: PokemonBattleDataService,
    ) -> None:
        self.repository = repository
        self.pokemon_repository = pokemon_repository
        self.economy_service = economy_service
        self.data_service = data_service

    def list_items(self) -> list[PokemonShopItem]:
        return list(self.BATTLE_ITEMS)

    def get_catalog_entry(self, key: str, kind: str) -> PokemonShopItem:
        if kind != "item":
            raise PokemonShopError("Ataques sao liberados ao escolher um Pokemon especifico.")
        catalog = self.BATTLE_ITEMS
        normalized_key = self.normalize_key(key)
        for entry in catalog:
            if entry.key == normalized_key:
                return entry
        raise PokemonShopError("Esse produto nao existe na loja.")

    async def buy_item(
        self,
        guild_id: int,
        user_id: int,
        item_key: str,
        *,
        currency: str = "coins",
    ) -> PokemonShopItem:
        item = self.get_catalog_entry(item_key, "item")
        await self._spend_price(
            guild_id=guild_id,
            user_id=user_id,
            coin_price=item.price,
            currency=currency,
            description=f"Compra de item Pokemon: {item.name}.",
            insufficient_message="Saldo insuficiente para comprar esse item.",
        )

        await self.repository.add_item(
            guild_id=guild_id,
            user_id=user_id,
            item_key=item.key,
            quantity=1,
        )
        return item

    async def list_learnable_moves_for_capture(
        self,
        capture: PokemonCapture,
    ):
        return await self.data_service.list_learnable_damaging_moves(capture.pokemon_id)

    async def buy_move(
        self,
        *,
        guild_id: int,
        user_id: int,
        capture: PokemonCapture,
        move_key: str,
        currency: str = "coins",
    ) -> PokemonShopItem:
        normalized_move = self.normalize_key(move_key)
        if capture.user_id != user_id:
            raise PokemonShopError("Esse Pokemon nao pertence a voce.")
        if await self.repository.has_move(guild_id, user_id, capture.id, normalized_move):
            raise PokemonShopError("Voce ja comprou essa TM.")

        learnable_moves = await self.list_learnable_moves_for_capture(capture)
        selected_move = next(
            (move for move in learnable_moves if self.normalize_key(move.name) == normalized_move),
            None,
        )
        if selected_move is None:
            raise PokemonShopError("Esse Pokemon nao pode aprender esse ataque nos jogos.")

        price = self.price_for_move(selected_move.power or 0)
        shop_move = PokemonShopItem(
            normalized_move,
            selected_move.name,
            f"{selected_move.type_name} | {selected_move.damage_class} | poder {selected_move.power or 0}",
            price,
            "move",
        )

        await self._spend_price(
            guild_id=guild_id,
            user_id=user_id,
            coin_price=shop_move.price,
            currency=currency,
            description=f"Compra de TM Pokemon para {capture.pokemon_name}: {shop_move.name}.",
            insufficient_message="Saldo insuficiente para comprar essa TM.",
        )

        await self.repository.unlock_move(
            guild_id=guild_id,
            user_id=user_id,
            capture_id=capture.id,
            move_name=shop_move.key,
        )
        return shop_move

    async def list_inventory(self, guild_id: int, user_id: int) -> tuple[list[PokemonUserItem], list[PokemonUserMove]]:
        return (
            await self.repository.list_user_items(guild_id, user_id),
            await self.repository.list_user_moves(guild_id, user_id),
        )

    @staticmethod
    def normalize_key(value: str) -> str:
        return value.strip().lower().replace(" ", "-")

    @staticmethod
    def price_for_move(power: int) -> int:
        if power >= 100:
            return 6500
        if power >= 90:
            return 5000
        if power >= 75:
            return 3500
        if power >= 60:
            return 2500
        return 1500

    async def _spend_price(
        self,
        *,
        guild_id: int,
        user_id: int,
        coin_price: int,
        currency: str,
        description: str,
        insufficient_message: str,
    ) -> None:
        if currency == "pokedollar":
            try:
                await self.pokemon_repository.spend_pokedollars(
                    user_id=user_id,
                    amount=PokemonEconomyService.pokedollar_shop_price(coin_price),
                    source="pokemon_shop",
                    description=description,
                )
            except ValueError as exc:
                raise PokemonShopError(insufficient_message.replace("Saldo", "Pokecoin")) from exc
            return

        try:
            await self.economy_service.spend_user_balance(
                guild_id=guild_id,
                user_id=user_id,
                amount=coin_price,
                source="pokemon_shop",
                description=description,
            )
        except ValueError as exc:
            raise PokemonShopError(insufficient_message) from exc
