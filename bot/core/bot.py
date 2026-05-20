from __future__ import annotations

import asyncio
import contextlib
import logging

import discord
from discord import app_commands
from discord.ext import commands
import wavelink

from bot.config.settings import Settings
from bot.database.connection import Database
from bot.database.schema import initialize_schema
from bot.repositories.guild_settings_repository import GuildSettingsRepository
from bot.services.music.playback_service import MusicBackendUnavailableError, MusicPlaybackService, MusicPlayer
from bot.services.music.source_resolver import SourceResolver
from bot.utils.command_channels import CommandChannelRestricted, assert_command_channel_allowed
from bot.utils.extensions import discover_extensions
from bot.utils.messages import error_embed


async def resolve_prefix(bot: "ModularBot", message: discord.Message) -> list[str]:
    prefix = bot.settings.command_prefix
    if message.guild is not None:
        guild_settings = await bot.guild_settings_repository.get_guild_settings(message.guild.id)
        if guild_settings is not None:
            prefix = guild_settings.prefix
    return commands.when_mentioned_or(prefix)(bot, message)


class RestrictedCommandTree(app_commands.CommandTree):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id is None:
            return True

        try:
            await assert_command_channel_allowed(
                bot=self.client,
                guild_id=interaction.guild_id,
                channel_id=interaction.channel_id,
                user=interaction.user,
            )
        except CommandChannelRestricted as exc:
            if not interaction.response.is_done():
                await interaction.response.send_message(
                    embed=error_embed(
                        f"Use comandos em <#{exc.channel_id}>. Administradores podem usar comandos em qualquer canal."
                    ),
                    ephemeral=True,
                )
            return False

        return True


class ModularBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.guild_messages = True
        intents.message_content = settings.enable_message_content_intent
        intents.members = settings.enable_members_intent
        intents.presences = settings.enable_presence_intent
        intents.reactions = True
        intents.typing = True
        intents.invites = True
        intents.integrations = True
        intents.webhooks = True
        intents.voice_states = True
        if hasattr(intents, "moderation"):
            intents.moderation = True
        if hasattr(intents, "bans"):
            intents.bans = True
        if hasattr(intents, "emojis_and_stickers"):
            intents.emojis_and_stickers = True
        if hasattr(intents, "expressions"):
            intents.expressions = True
        if hasattr(intents, "auto_moderation"):
            intents.auto_moderation = True
        if hasattr(intents, "auto_moderation_configuration"):
            intents.auto_moderation_configuration = True
        if hasattr(intents, "auto_moderation_execution"):
            intents.auto_moderation_execution = True
        if hasattr(intents, "guild_polls"):
            intents.guild_polls = True

        super().__init__(
            command_prefix=resolve_prefix,
            intents=intents,
            help_command=None,
            tree_cls=RestrictedCommandTree,
        )

        self.settings = settings
        self.logger = logging.getLogger(self.__class__.__name__)
        self.database = Database(settings.database_url)
        self.guild_settings_repository = GuildSettingsRepository(self.database)
        self.music_source_resolver = SourceResolver(
            search_prefix=settings.lavalink_search_prefix,
            cookies_path=settings.ytdlp_cookies_path,
        )
        self.music_playback_service = MusicPlaybackService(
            bot=self,
            default_volume=settings.lavalink_default_volume,
            inactive_timeout=settings.lavalink_inactive_timeout,
        )
        self.music_backend_ready = False
        self._music_backend_lock = asyncio.Lock()
        self._music_idle_shutdown_task: asyncio.Task | None = None
        self.add_check(self._command_channel_check)

    async def _command_channel_check(self, ctx: commands.Context) -> bool:
        await assert_command_channel_allowed(
            bot=self,
            guild_id=ctx.guild.id if ctx.guild is not None else None,
            channel_id=ctx.channel.id if ctx.channel is not None else None,
            user=ctx.author,
        )
        return True

    async def setup_hook(self) -> None:
        await self.database.connect()
        await initialize_schema(self.database)
        if self.settings.music_backend_mode == "on_demand":
            self.logger.info("Music backend is configured for on-demand startup")
            await self._run_music_backend_helper("stop", timeout=30, raise_on_error=False)
        else:
            await self._connect_music_backend()
        await self._load_extensions()
        if self.settings.sync_app_commands:
            synced_commands = await self.tree.sync()
            self.logger.info("Synced %s application command(s)", len(synced_commands))

    async def ensure_guild_settings(self, guild_id: int):
        return await self.guild_settings_repository.ensure_guild(
            guild_id,
            self.settings.command_prefix,
        )

    async def _load_extensions(self) -> None:
        extensions = discover_extensions("bot.commands") + discover_extensions("bot.events")

        for extension in sorted(extensions):
            try:
                await self.load_extension(extension)
                self.logger.info("Loaded extension %s", extension)
            except Exception:
                self.logger.exception("Failed to load extension %s", extension)
                raise

    async def ensure_music_backend_ready(self) -> None:
        if self.music_backend_ready:
            self.cancel_music_backend_idle_shutdown()
            return

        async with self._music_backend_lock:
            if self.music_backend_ready:
                self.cancel_music_backend_idle_shutdown()
                return

            if self.settings.music_backend_mode == "on_demand":
                await self._run_music_backend_helper("start", timeout=self.settings.music_backend_start_timeout)

            deadline = asyncio.get_running_loop().time() + self.settings.music_backend_start_timeout
            while asyncio.get_running_loop().time() < deadline:
                if await self._connect_music_backend(log_errors=False):
                    self.cancel_music_backend_idle_shutdown()
                    return
                await asyncio.sleep(2)

            raise MusicBackendUnavailableError(
                "O backend de musica nao iniciou a tempo. Tente novamente em instantes."
            )

    def cancel_music_backend_idle_shutdown(self) -> None:
        if self._music_idle_shutdown_task is not None and not self._music_idle_shutdown_task.done():
            self._music_idle_shutdown_task.cancel()
        self._music_idle_shutdown_task = None

    def schedule_music_backend_idle_shutdown(self, delay_seconds: int | None = None) -> None:
        if self.settings.music_backend_mode != "on_demand":
            return

        self.cancel_music_backend_idle_shutdown()
        delay = self.settings.music_backend_idle_shutdown_seconds if delay_seconds is None else max(0, delay_seconds)
        self._music_idle_shutdown_task = asyncio.create_task(self._shutdown_music_backend_after_idle(delay))

    async def shutdown_music_backend_if_idle(self) -> None:
        if self.settings.music_backend_mode != "on_demand":
            return

        async with self._music_backend_lock:
            if self._has_active_music_players():
                return

            for guild in self.guilds:
                voice_client = guild.voice_client
                if isinstance(voice_client, MusicPlayer):
                    with contextlib.suppress(Exception):
                        await voice_client.disconnect(force=True)

            with contextlib.suppress(Exception):
                await wavelink.Pool.close()
            self.music_backend_ready = False
            await self._run_music_backend_helper("stop", timeout=30, raise_on_error=False)
            self.logger.info("Music backend stopped after idle period")

    async def _shutdown_music_backend_after_idle(self, delay_seconds: int) -> None:
        try:
            await asyncio.sleep(delay_seconds)
            await self.shutdown_music_backend_if_idle()
        except asyncio.CancelledError:
            return

    def _has_active_music_players(self) -> bool:
        for guild in self.guilds:
            voice_client = guild.voice_client
            if not isinstance(voice_client, MusicPlayer):
                continue
            if (
                voice_client.current is not None
                or voice_client.playing
                or voice_client.paused
                or len(voice_client.queue) > 0
            ):
                return True
        return False

    async def _run_music_backend_helper(
        self,
        action: str,
        *,
        timeout: int,
        raise_on_error: bool = True,
    ) -> None:
        helper = self.settings.music_backend_helper
        try:
            process = await asyncio.create_subprocess_exec(
                "sudo",
                "-n",
                helper,
                action,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except Exception as exc:
            if raise_on_error:
                raise MusicBackendUnavailableError(
                    "Nao consegui acionar o backend de musica sob demanda."
                ) from exc
            self.logger.warning("Music backend helper failed during %s", action, exc_info=True)
            return

        if process.returncode != 0:
            message = (stderr or stdout).decode(errors="ignore").strip()
            if raise_on_error:
                raise MusicBackendUnavailableError(
                    f"Nao consegui acionar o backend de musica sob demanda. {message}".strip()
                )
            self.logger.warning("Music backend helper returned %s during %s: %s", process.returncode, action, message)

    async def _connect_music_backend(self, *, log_errors: bool = True) -> bool:
        if not self.settings.lavalink_uri or not self.settings.lavalink_password:
            self.logger.warning(
                "Lavalink is not configured. Music commands will stay unavailable until LAVALINK_URI and "
                "LAVALINK_PASSWORD are defined."
            )
            self.music_backend_ready = False
            return False

        with contextlib.suppress(Exception):
            await wavelink.Pool.close()

        node = wavelink.Node(
            identifier=self.settings.lavalink_identifier,
            uri=self.settings.lavalink_uri,
            password=self.settings.lavalink_password,
        )

        try:
            await wavelink.Pool.connect(nodes=[node], client=self)
        except Exception:
            self.music_backend_ready = False
            if log_errors:
                self.logger.exception("Failed to connect to Lavalink node %s", self.settings.lavalink_identifier)
            else:
                self.logger.debug("Lavalink node %s is not ready yet", self.settings.lavalink_identifier, exc_info=True)
            return False

        self.music_backend_ready = True
        self.logger.info("Connected to Lavalink node %s", self.settings.lavalink_identifier)
        return True

    async def close(self) -> None:
        self.cancel_music_backend_idle_shutdown()
        try:
            await wavelink.Pool.close()
        except Exception:
            self.logger.debug("Wavelink pool was not active during shutdown", exc_info=True)
        await super().close()
        await self.database.close()
