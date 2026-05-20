from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import logging
import random

import discord

from bot.models.pokemon_species import PokemonSpecies
from bot.repositories.pokemon_repository import PokemonRepository
from bot.services.pokemon.pokedex_service import PokedexService


class PokemonSpawnService:
    DEFAULT_CHECK_INTERVAL_SECONDS = 300
    DEFAULT_BASE_SPAWN_CHANCE = 10
    DEFAULT_SPAWN_CHANCE_INCREMENT = 5
    DEFAULT_MIN_SECONDS_BETWEEN_AUTO_SPAWNS = 900
    DEFAULT_CAPTURE_WINDOW_SECONDS = 180
    CAPTURE_EMOJI = "🎯"

    def __init__(
        self,
        *,
        bot: discord.Client,
        repository: PokemonRepository,
        pokedex_service: PokedexService,
    ) -> None:
        self.bot = bot
        self.repository = repository
        self.pokedex_service = pokedex_service
        self.logger = logging.getLogger(self.__class__.__name__)
        self._spawn_tasks: dict[int, asyncio.Task] = {}
        self._capture_locks: dict[int, asyncio.Lock] = {}

    async def maybe_spawn_for_guild(self, guild_id: int) -> bool:
        settings = await self.repository.get_guild_settings(guild_id)
        if settings is None or settings.spawn_channel_id is None:
            self.logger.debug("Skipping pokemon spawn for guild %s because no pokechat is configured", guild_id)
            return False

        now = self._now_timestamp()
        if (
            settings.last_spawn_checked_at is not None
            and now - settings.last_spawn_checked_at < settings.check_interval_seconds
        ):
            self.logger.debug("Skipping pokemon spawn for guild %s because check interval has not elapsed", guild_id)
            return False

        await self.repository.mark_spawn_checked(settings.guild_id, now)

        active_spawn = await self.repository.get_active_spawn(settings.guild_id)
        if active_spawn is not None:
            if active_spawn.expires_at > now:
                self.logger.debug("Skipping pokemon spawn for guild %s because a spawn is already active", guild_id)
                return False
            await self.repository.clear_active_spawn(settings.guild_id)

        if (
            settings.last_spawned_at is not None
            and now - settings.last_spawned_at < settings.min_seconds_between_spawns
        ):
            self.logger.debug("Skipping pokemon spawn for guild %s because minimum spawn interval has not elapsed", guild_id)
            return False

        chance = self.calculate_spawn_chance(
            settings.missed_spawn_cycles,
            base_chance=settings.base_spawn_chance,
            increment=settings.spawn_chance_increment,
        )
        roll = random.randint(1, 100)
        if roll > chance:
            await self.repository.increment_missed_spawn_cycles(settings.guild_id)
            self.logger.info(
                "Pokemon spawn skipped in guild %s | roll=%s chance=%s missed_cycles incremented",
                guild_id,
                roll,
                chance,
            )
            return False

        guild = self.bot.get_guild(settings.guild_id)
        if guild is None:
            self.logger.warning("Skipping pokemon spawn because guild %s is not in bot cache", settings.guild_id)
            return False

        channel = guild.get_channel(settings.spawn_channel_id)
        if not isinstance(channel, discord.TextChannel):
            self.logger.warning(
                "Skipping pokemon spawn because configured pokechat %s is not a valid text channel in guild %s",
                settings.spawn_channel_id,
                settings.guild_id,
            )
            return False

        await self.spawn_in_channel(
            guild=guild,
            channel=channel,
            capture_window_seconds=settings.capture_window_seconds,
        )
        return True

    async def maybe_spawn_for_all_guilds(self) -> None:
        settings_list = await self.repository.list_spawn_enabled_guilds()
        self.logger.info("Running pokemon spawn check for %s guild(s)", len(settings_list))
        for settings in settings_list:
            try:
                await self.maybe_spawn_for_guild(settings.guild_id)
            except Exception:
                self.logger.exception("Pokemon spawn check failed for guild %s", settings.guild_id)

    async def close(self) -> None:
        for task in self._spawn_tasks.values():
            if not task.done():
                task.cancel()
        await self.pokedex_service.close()

    async def spawn_in_channel(
        self,
        *,
        guild: discord.Guild,
        channel: discord.TextChannel,
        capture_window_seconds: int | None = None,
    ) -> None:
        capture_window = capture_window_seconds or self.DEFAULT_CAPTURE_WINDOW_SECONDS
        pokemon = await self.pokedex_service.get_random_pokemon()
        now = self._now_timestamp()
        embed = discord.Embed(
            title="Um Pokemon apareceu!",
            description=(
                f"**{pokemon.name}** apareceu no chat.\n"
                f"Raridade: **{self.pokedex_service.format_rarity_label(pokemon.rarity)}**\n"
                f"Clique no botao **Capturar** nos proximos {capture_window} segundos para tentar capturar."
            ),
            color=discord.Color.gold(),
        )
        embed.set_image(url=pokemon.image_url)
        embed.set_footer(text="A captura e exclusiva para a primeira pessoa que apertar o botao.")

        view = PokemonCaptureView(self, guild.id, pokemon)
        message = await channel.send(embed=embed, view=view)
        self.logger.info(
            "Spawned pokemon %s (%s, rarity=%s, capture_rate=%s) in guild %s channel %s",
            pokemon.name,
            pokemon.id,
            pokemon.rarity,
            pokemon.capture_rate,
            guild.id,
            channel.id,
        )

        expires_at = now + capture_window
        await self.repository.create_active_spawn(
            guild_id=guild.id,
            channel_id=channel.id,
            message_id=message.id,
            pokemon=pokemon,
            expires_at=expires_at,
        )
        await self.repository.reset_spawn_cycle(guild.id, now)
        view.message_id = message.id

        existing_task = self._spawn_tasks.get(guild.id)
        if existing_task is not None and not existing_task.done():
            existing_task.cancel()

        self._spawn_tasks[guild.id] = asyncio.create_task(
            self._handle_capture_window(guild, message, pokemon, capture_window)
        )

    async def capture_from_interaction(
        self,
        interaction: discord.Interaction,
        *,
        guild_id: int,
        message_id: int | None,
        pokemon: PokemonSpecies,
    ) -> None:
        if interaction.guild is None or interaction.guild.id != guild_id:
            await interaction.response.send_message("Esse spawn nao pertence a este servidor.", ephemeral=True)
            return
        if message_id is None:
            await interaction.response.send_message("Esse spawn ainda esta inicializando. Tente novamente.", ephemeral=True)
            return

        active_spawn = await self.repository.get_active_spawn(guild_id)
        if (
            active_spawn is None
            or active_spawn.message_id != message_id
            or active_spawn.pokemon_id != pokemon.id
            or active_spawn.expires_at <= self._now_timestamp()
        ):
            await interaction.response.send_message("Esse Pokemon ja fugiu ou ja foi capturado.", ephemeral=True)
            return

        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Nao consegui identificar o canal do spawn.", ephemeral=True)
            return

        message = interaction.message
        if message is None:
            await interaction.response.send_message("Nao consegui identificar a mensagem do spawn.", ephemeral=True)
            return

        captured = await self._capture_spawn(
            guild=interaction.guild,
            channel=interaction.channel,
            message=message,
            pokemon=pokemon,
            user=interaction.user,
        )
        if captured:
            await interaction.response.send_message("Captura registrada!", ephemeral=True)
            return
        await interaction.response.send_message("Alguem foi mais rapido nessa captura.", ephemeral=True)

    async def _handle_capture_window(
        self,
        guild: discord.Guild,
        message: discord.Message,
        pokemon: PokemonSpecies,
        capture_window_seconds: int,
    ) -> None:
        try:
            await asyncio.sleep(capture_window_seconds)
            active_spawn = await self.repository.get_active_spawn(guild.id)
            if active_spawn is None or active_spawn.message_id != message.id:
                return
            await self.repository.clear_active_spawn(guild.id)
            self.logger.info("Pokemon %s in guild %s expired without capture", pokemon.name, guild.id)
            timeout_embed = discord.Embed(
                title="O Pokemon fugiu!",
                description=f"{pokemon.name} desapareceu antes que alguem conseguisse capturar.",
                color=discord.Color.red(),
            )
            timeout_embed.set_image(url=pokemon.image_url)
            await message.edit(embed=timeout_embed, view=None)
            return
        except Exception:
            self.logger.exception("Failed while handling pokemon capture window in guild %s", guild.id)
            await self.repository.clear_active_spawn(guild.id)
            return

    async def _capture_spawn(
        self,
        *,
        guild: discord.Guild,
        channel: discord.TextChannel,
        message: discord.Message,
        pokemon: PokemonSpecies,
        user: discord.abc.User,
    ) -> bool:
        lock = self._capture_locks.setdefault(guild.id, asyncio.Lock())
        async with lock:
            active_spawn = await self.repository.get_active_spawn(guild.id)
            if active_spawn is None or active_spawn.message_id != message.id:
                return False
            if active_spawn.expires_at <= self._now_timestamp():
                await self.repository.clear_active_spawn(guild.id)
                return False

            capture_time = self._now_timestamp()
            await self.repository.record_capture(guild.id, user.id, pokemon, capture_time)
            await self.repository.clear_active_spawn(guild.id)

            task = self._spawn_tasks.get(guild.id)
            if task is not None and not task.done() and task is not asyncio.current_task():
                task.cancel()

            self.logger.info(
                "Pokemon %s (%s) captured by user %s in guild %s",
                pokemon.name,
                pokemon.id,
                user.id,
                guild.id,
            )

            success_embed = discord.Embed(
                title="Pokemon capturado!",
                description=f"{user.mention} capturou **{pokemon.name}** com sucesso.",
                color=discord.Color.green(),
            )
            success_embed.set_image(url=pokemon.image_url)
            await message.edit(embed=success_embed, view=None)
            await channel.send(f"{user.mention} capturou **{pokemon.name}**!")
            return True

    @classmethod
    def calculate_spawn_chance(
        cls,
        missed_spawn_cycles: int,
        *,
        base_chance: int | None = None,
        increment: int | None = None,
    ) -> int:
        configured_base = cls.DEFAULT_BASE_SPAWN_CHANCE if base_chance is None else base_chance
        configured_increment = cls.DEFAULT_SPAWN_CHANCE_INCREMENT if increment is None else increment
        return min(100, configured_base + (missed_spawn_cycles * configured_increment))

    @staticmethod
    def _now_timestamp() -> int:
        return int(datetime.now(tz=UTC).timestamp())


class PokemonCaptureView(discord.ui.View):
    def __init__(self, service: PokemonSpawnService, guild_id: int, pokemon: PokemonSpecies) -> None:
        super().__init__(timeout=None)
        self.service = service
        self.guild_id = guild_id
        self.pokemon = pokemon
        self.message_id: int | None = None

    @discord.ui.button(label="Capturar", emoji=PokemonSpawnService.CAPTURE_EMOJI, style=discord.ButtonStyle.success)
    async def capture(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.service.capture_from_interaction(
            interaction,
            guild_id=self.guild_id,
            message_id=self.message_id,
            pokemon=self.pokemon,
        )
