from __future__ import annotations

import logging

from discord.ext import commands, tasks

from bot.repositories.pokemon_repository import PokemonRepository
from bot.services.pokemon.pokedex_service import PokedexService
from bot.services.pokemon.spawn_service import PokemonSpawnService


class PokemonSpawnEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self.spawn_service = PokemonSpawnService(
            bot=bot,
            repository=PokemonRepository(bot.database),
            pokedex_service=PokedexService(),
        )
        bot.pokemon_spawn_service = self.spawn_service
        if bot.settings.enable_pokemon_spawns:
            self.spawn_loop.start()
        else:
            self.logger.warning("Pokemon spawn loop disabled by configuration")

    def cog_unload(self) -> None:
        if self.spawn_loop.is_running():
            self.spawn_loop.cancel()
        self.bot.loop.create_task(self.spawn_service.close())

    @tasks.loop(minutes=1)
    async def spawn_loop(self) -> None:
        try:
            await self.spawn_service.maybe_spawn_for_all_guilds()
        except Exception:
            self.logger.exception("Pokemon spawn loop failed")

    @spawn_loop.before_loop
    async def before_spawn_loop(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PokemonSpawnEvents(bot))
