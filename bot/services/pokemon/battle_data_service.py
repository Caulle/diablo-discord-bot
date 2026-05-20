from __future__ import annotations

import asyncio
import logging

import aiohttp

from bot.models.pokemon_battle import (
    PokemonBattleItem,
    PokemonBattleMove,
    PokemonBattlePokemon,
)
from bot.models.pokemon_capture import PokemonCapture


class PokemonBattleDataService:
    REQUEST_ATTEMPTS = 3
    DEFAULT_LEVEL = 50
    MAX_MOVE_DETAILS_PER_POKEMON = 12
    MAX_SHOP_MOVE_DETAILS_PER_POKEMON = 120

    def __init__(self) -> None:
        self.logger = logging.getLogger(self.__class__.__name__)
        self._session: aiohttp.ClientSession | None = None
        self._timeout = aiohttp.ClientTimeout(total=25, connect=5, sock_connect=5, sock_read=15)
        self._pokemon_cache: dict[int, dict] = {}
        self._move_cache: dict[str, PokemonBattleMove] = {}
        self._item_cache: dict[str, PokemonBattleItem] = {}

    async def build_team(
        self,
        captures: list[PokemonCapture],
        *,
        field_size: int,
        unlocked_moves_by_capture: dict[int, set[str]] | None = None,
        max_team_size: int = 4,
    ) -> tuple[list[PokemonBattlePokemon], list[PokemonBattlePokemon]]:
        team_size = min(max_team_size, len(captures))
        selected_captures = captures[:team_size]
        unlocked_moves = unlocked_moves_by_capture or {}
        pokemon = await asyncio.gather(
            *(
                self.build_pokemon(
                    capture,
                    level=self.DEFAULT_LEVEL,
                    unlocked_move_names=unlocked_moves.get(capture.id, set()),
                )
                for capture in selected_captures
            )
        )
        return list(pokemon[:field_size]), list(pokemon[field_size:])

    async def build_pokemon(
        self,
        capture: PokemonCapture,
        *,
        level: int = DEFAULT_LEVEL,
        unlocked_move_names: set[str] | None = None,
    ) -> PokemonBattlePokemon:
        data = await self.get_pokemon_data(capture.pokemon_id)
        stats = self._extract_stats(data, level)
        moves = await self._select_moves(data, level, unlocked_move_names or set())
        max_hp = stats["hp"]
        return PokemonBattlePokemon(
            capture_id=capture.id,
            pokemon_id=data["id"],
            name=capture.pokemon_name,
            level=level,
            types=tuple(slot["type"]["name"] for slot in data.get("types", [])),
            max_hp=max_hp,
            current_hp=max_hp,
            attack=stats["attack"],
            defense=stats["defense"],
            special_attack=stats["special-attack"],
            special_defense=stats["special-defense"],
            speed=stats["speed"],
            moves=moves,
        )

    async def get_pokemon_data(self, pokemon_id: int) -> dict:
        if pokemon_id not in self._pokemon_cache:
            self._pokemon_cache[pokemon_id] = await self._get_json(f"https://pokeapi.co/api/v2/pokemon/{pokemon_id}")
        return self._pokemon_cache[pokemon_id]

    async def get_move(self, move_name_or_id: str | int) -> PokemonBattleMove:
        key = str(move_name_or_id).strip().lower()
        if key in self._move_cache:
            return self._move_cache[key]

        data = await self._get_json(f"https://pokeapi.co/api/v2/move/{key}")
        effect = self._first_english_effect(data.get("effect_entries", []))
        move = PokemonBattleMove(
            id=data["id"],
            name=data["name"].replace("-", " ").title(),
            type_name=data["type"]["name"],
            damage_class=data["damage_class"]["name"],
            power=data.get("power"),
            accuracy=data.get("accuracy"),
            priority=data.get("priority") or 0,
            pp=data.get("pp"),
            target=data["target"]["name"],
            effect=effect,
        )
        self._move_cache[key] = move
        self._move_cache[str(move.id)] = move
        return move

    async def get_item(self, item_name_or_id: str | int) -> PokemonBattleItem:
        key = str(item_name_or_id).strip().lower()
        if key in self._item_cache:
            return self._item_cache[key]

        data = await self._get_json(f"https://pokeapi.co/api/v2/item/{key}")
        item = PokemonBattleItem(
            id=data["id"],
            name=data["name"].replace("-", " ").title(),
            category=data["category"]["name"],
            cost=data.get("cost"),
            fling_power=data.get("fling_power"),
            effect=self._first_english_effect(data.get("effect_entries", [])),
        )
        self._item_cache[key] = item
        self._item_cache[str(item.id)] = item
        return item

    async def list_learnable_damaging_moves(
        self,
        pokemon_id: int,
        *,
        limit: int | None = None,
    ) -> list[PokemonBattleMove]:
        data = await self.get_pokemon_data(pokemon_id)
        candidate_names = self._candidate_move_names(data, level=100)
        selected_moves: list[PokemonBattleMove] = []
        detail_limit = limit or self.MAX_SHOP_MOVE_DETAILS_PER_POKEMON

        async def load_move(move_name: str) -> PokemonBattleMove | None:
            try:
                move = await self.get_move(move_name)
            except RuntimeError:
                self.logger.debug("Failed to load shop move %s", move_name, exc_info=True)
                return None
            if move.damage_class not in {"physical", "special"} or not move.power:
                return None
            return move

        move_results = await asyncio.gather(
            *(load_move(move_name) for move_name in candidate_names[:detail_limit])
        )
        seen_move_ids: set[int] = set()
        for move in move_results:
            if move is None or move.id in seen_move_ids:
                continue
            seen_move_ids.add(move.id)
            selected_moves.append(move)

        return sorted(
            selected_moves,
            key=lambda move: (
                move.type_name not in {slot["type"]["name"] for slot in data.get("types", [])},
                -(move.power or 0),
                move.name,
            ),
        )

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    async def _select_moves(
        self,
        pokemon_data: dict,
        level: int,
        unlocked_move_names: set[str],
    ) -> list[PokemonBattleMove]:
        natural_candidate_names = self._candidate_move_names(pokemon_data, level)
        learnable_names = {entry["move"]["name"] for entry in pokemon_data.get("moves", [])}
        unlocked_candidates = [
            move_name
            for move_name in unlocked_move_names
            if move_name in learnable_names
        ]
        candidate_names = unlocked_candidates + [
            move_name
            for move_name in natural_candidate_names
            if move_name not in unlocked_candidates
        ]
        selected_moves: list[PokemonBattleMove] = []

        for move_name in candidate_names[: self.MAX_MOVE_DETAILS_PER_POKEMON]:
            try:
                move = await self.get_move(move_name)
            except RuntimeError:
                self.logger.debug("Failed to load move %s", move_name, exc_info=True)
                continue
            if move.damage_class not in {"physical", "special"} or not move.power:
                continue
            selected_moves.append(move)
            if len(selected_moves) >= 4:
                break

        if not selected_moves:
            selected_moves.append(await self.get_move("tackle"))
        return selected_moves

    def _candidate_move_names(self, pokemon_data: dict, level: int) -> list[str]:
        learned: list[tuple[int, str]] = []
        fallback: list[str] = []
        for move_entry in pokemon_data.get("moves", []):
            move_name = move_entry["move"]["name"]
            fallback.append(move_name)
            level_details = [
                detail
                for detail in move_entry.get("version_group_details", [])
                if detail.get("move_learn_method", {}).get("name") == "level-up"
                and int(detail.get("level_learned_at") or 0) <= level
            ]
            if not level_details:
                continue
            learned_level = max(int(detail.get("level_learned_at") or 0) for detail in level_details)
            learned.append((learned_level, move_name))

        ordered = [name for _, name in sorted(learned, key=lambda entry: entry[0], reverse=True)]
        ordered.extend(name for name in fallback if name not in ordered)
        return ordered

    @staticmethod
    def _extract_stats(data: dict, level: int) -> dict[str, int]:
        base_stats = {entry["stat"]["name"]: entry["base_stat"] for entry in data.get("stats", [])}
        stats: dict[str, int] = {}
        for stat_name, base_stat in base_stats.items():
            if stat_name == "hp":
                stats[stat_name] = int(((2 * base_stat + 31) * level) / 100) + level + 10
            else:
                stats[stat_name] = int(((2 * base_stat + 31) * level) / 100) + 5
        return stats

    @staticmethod
    def _first_english_effect(effect_entries: list[dict]) -> str | None:
        for entry in effect_entries:
            if entry.get("language", {}).get("name") == "en":
                return entry.get("short_effect") or entry.get("effect")
        return None

    async def _get_json(self, url: str) -> dict:
        session = await self._get_session()
        last_error: Exception | None = None
        for attempt in range(1, self.REQUEST_ATTEMPTS + 1):
            try:
                async with session.get(url) as response:
                    response.raise_for_status()
                    return await response.json()
            except (TimeoutError, aiohttp.ClientError) as exc:
                last_error = exc
                if attempt < self.REQUEST_ATTEMPTS:
                    await asyncio.sleep(0.4 * attempt)
                    continue
        raise RuntimeError(f"Failed to fetch battle data from PokeAPI: {url}") from last_error

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector(limit=20, ttl_dns_cache=300)
            self._session = aiohttp.ClientSession(timeout=self._timeout, connector=connector)
        return self._session
