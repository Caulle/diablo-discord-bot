from __future__ import annotations

import asyncio
import logging
import random

import aiohttp

from bot.models.pokemon_species import PokemonSpecies


class PokedexService:
    POKEMON_LIST_URL = "https://pokeapi.co/api/v2/pokemon?limit=2000"
    SHINY_OFFICIAL_ARTWORK_URL = (
        "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/"
        "other/official-artwork/shiny/{pokemon_id}.png"
    )
    REQUEST_ATTEMPTS = 3
    RARITY_WEIGHTS = {
        "common": 100,
        "uncommon": 55,
        "rare": 20,
        "ultra_rare": 6,
        "legendary": 2,
        "mythical": 1,
    }
    RANDOM_CANDIDATE_POOL_SIZE = 12

    def __init__(self) -> None:
        self._pokemon_names: list[str] | None = None
        self._pokemon_cache: dict[str, PokemonSpecies] = {}
        self._session: aiohttp.ClientSession | None = None
        self._timeout = aiohttp.ClientTimeout(total=20, connect=5, sock_connect=5, sock_read=12)
        self.logger = logging.getLogger(self.__class__.__name__)

    async def get_random_pokemon(self) -> PokemonSpecies:
        pokemon_names = await self._load_pokemon_names()
        candidate_names = random.sample(
            pokemon_names,
            k=min(self.RANDOM_CANDIDATE_POOL_SIZE, len(pokemon_names)),
        )
        candidates = await asyncio.gather(
            *(self.get_pokemon(pokemon_name) for pokemon_name in candidate_names),
            return_exceptions=True,
        )
        available_candidates = [
            candidate for candidate in candidates if isinstance(candidate, PokemonSpecies)
        ]
        if not available_candidates:
            return await self.get_pokemon(random.choice(pokemon_names))

        weights = [
            self.RARITY_WEIGHTS.get(candidate.rarity, self.RARITY_WEIGHTS["common"])
            for candidate in available_candidates
        ]
        return random.choices(available_candidates, weights=weights, k=1)[0]

    async def get_pokemon(self, pokemon_name: str) -> PokemonSpecies:
        normalized_name = pokemon_name.strip().lower()
        if normalized_name in self._pokemon_cache:
            return self._pokemon_cache[normalized_name]

        data = await self._get_json(f"https://pokeapi.co/api/v2/pokemon/{normalized_name}")
        species_data = await self._get_json(data["species"]["url"])
        image_url = (
            data.get("sprites", {})
            .get("other", {})
            .get("official-artwork", {})
            .get("front_default")
            or data.get("sprites", {}).get("front_default")
        )
        if not image_url:
            raise RuntimeError(f"Pokemon {normalized_name} does not have a usable image.")

        pokemon = PokemonSpecies(
            id=data["id"],
            name=data["name"].replace("-", " ").title(),
            image_url=image_url,
            rarity=self._classify_rarity(species_data),
            capture_rate=species_data.get("capture_rate"),
            is_legendary=bool(species_data.get("is_legendary", False)),
            is_mythical=bool(species_data.get("is_mythical", False)),
        )
        self._pokemon_cache[normalized_name] = pokemon
        return pokemon

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    async def _load_pokemon_names(self) -> list[str]:
        if self._pokemon_names is not None:
            return self._pokemon_names

        data = await self._get_json(self.POKEMON_LIST_URL)
        self._pokemon_names = [entry["name"] for entry in data.get("results", [])]
        if not self._pokemon_names:
            raise RuntimeError("No Pokemon entries were returned by the API.")
        return self._pokemon_names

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
                    await asyncio.sleep(0.5 * attempt)
                    continue
                break

        raise RuntimeError(f"Failed to fetch Pokemon data from PokeAPI after {self.REQUEST_ATTEMPTS} attempts.") from last_error

    @staticmethod
    def _classify_rarity(species_data: dict) -> str:
        if species_data.get("is_mythical"):
            return "mythical"
        if species_data.get("is_legendary"):
            return "legendary"

        capture_rate = species_data.get("capture_rate")
        if not isinstance(capture_rate, int):
            return "common"
        if capture_rate <= 30:
            return "ultra_rare"
        if capture_rate <= 90:
            return "rare"
        if capture_rate <= 150:
            return "uncommon"
        return "common"

    @staticmethod
    def format_rarity_label(rarity: str) -> str:
        labels = {
            "common": "Comum",
            "uncommon": "Incomum",
            "rare": "Raro",
            "ultra_rare": "Ultra raro",
            "legendary": "Lendario",
            "mythical": "Mitico",
        }
        return labels.get(rarity, "Comum")

    @classmethod
    def shiny_image_url_for_id(cls, pokemon_id: int) -> str:
        return cls.SHINY_OFFICIAL_ARTWORK_URL.format(pokemon_id=pokemon_id)

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300)
            self._session = aiohttp.ClientSession(timeout=self._timeout, connector=connector)
        return self._session
