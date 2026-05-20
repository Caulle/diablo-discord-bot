from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable

import discord
import wavelink

from bot.models.music_track import MusicTrack


class MusicPlaybackError(Exception):
    """Base playback error."""


class MusicBackendUnavailableError(MusicPlaybackError):
    """Raised when the Lavalink backend is unavailable or not configured."""


class UserVoiceChannelRequiredError(MusicPlaybackError):
    """Raised when the user is not connected to a voice channel."""


class BotBusyInAnotherChannelError(MusicPlaybackError):
    """Raised when the bot is already active in another voice channel."""


class BotNotConnectedError(MusicPlaybackError):
    """Raised when the bot is not connected to voice in the guild."""


class NothingPlayingError(MusicPlaybackError):
    """Raised when no active track exists."""


@dataclass(frozen=True, slots=True)
class PlaybackResult:
    status: str
    first_track: MusicTrack
    added_count: int
    playlist_name: str | None = None


class MusicPlayer(wavelink.Player):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.notify_channel_id: int | None = None
        self.pending_fallback_tracks: list[wavelink.Playable] = []
        self.consecutive_track_failures: int = 0
        self.max_consecutive_track_failures: int = 3


class MusicPlaybackService:
    def __init__(
        self,
        *,
        bot: discord.Client,
        default_volume: int = 100,
        inactive_timeout: int = 300,
    ) -> None:
        self.bot = bot
        self.default_volume = max(0, min(default_volume, 1000))
        self.inactive_timeout = inactive_timeout if inactive_timeout > 0 else 300
        self.logger = logging.getLogger(self.__class__.__name__)

    def backend_ready(self) -> bool:
        return bool(getattr(self.bot, "music_backend_ready", False))

    async def ensure_backend_ready(self) -> None:
        if self.backend_ready():
            return

        ensure_backend = getattr(self.bot, "ensure_music_backend_ready", None)
        if ensure_backend is None:
            self._ensure_backend_ready()
            return

        await ensure_backend()
        self._ensure_backend_ready()

    async def join(
        self,
        *,
        guild: discord.Guild,
        user_voice_channel: discord.VoiceChannel | discord.StageChannel | None,
        requested_channel: discord.VoiceChannel | discord.StageChannel | None = None,
    ) -> MusicPlayer:
        target_channel = requested_channel or user_voice_channel
        if target_channel is None:
            raise UserVoiceChannelRequiredError("Voce precisa estar em um canal de voz ou informar um canal.")
        await self.ensure_backend_ready()
        player = await self._connect_or_move(guild, target_channel)
        if not self._has_active_playback(player):
            schedule_idle_shutdown = getattr(self.bot, "schedule_music_backend_idle_shutdown", None)
            if schedule_idle_shutdown is not None:
                schedule_idle_shutdown()
        return player

    async def leave(self, guild: discord.Guild) -> None:
        player = self._get_player(guild)
        if player is None:
            raise BotNotConnectedError("O bot nao esta conectado em nenhum canal de voz.")

        player.queue.clear()
        player.notify_channel_id = None
        await player.disconnect()
        shutdown_if_idle = getattr(self.bot, "shutdown_music_backend_if_idle", None)
        if shutdown_if_idle is not None:
            await shutdown_if_idle()

    async def stop(self, guild: discord.Guild) -> None:
        player = self._get_player(guild)
        if player is None:
            raise BotNotConnectedError("O bot nao esta conectado em nenhum canal de voz.")

        player.queue.clear()
        if player.current is not None or player.playing or player.paused:
            await player.skip(force=True)
        await player.disconnect()
        shutdown_if_idle = getattr(self.bot, "shutdown_music_backend_if_idle", None)
        if shutdown_if_idle is not None:
            await shutdown_if_idle()

    async def pause(self, guild: discord.Guild) -> None:
        player = self._get_player(guild)
        if player is None:
            raise BotNotConnectedError("O bot nao esta conectado em nenhum canal de voz.")
        if player.current is None or player.paused:
            raise NothingPlayingError("Nao ha nenhuma faixa tocando agora.")
        await player.pause(True)

    async def resume(self, guild: discord.Guild) -> None:
        player = self._get_player(guild)
        if player is None:
            raise BotNotConnectedError("O bot nao esta conectado em nenhum canal de voz.")
        if not player.paused:
            raise NothingPlayingError("Nao ha nenhuma faixa pausada agora.")
        await player.pause(False)

    async def skip(self, guild: discord.Guild) -> MusicTrack | None:
        player = self._get_player(guild)
        if player is None:
            raise BotNotConnectedError("O bot nao esta conectado em nenhum canal de voz.")
        if player.current is None:
            raise NothingPlayingError("Nao ha nenhuma faixa tocando agora.")

        await player.skip(force=True)
        return await self.play_next_in_queue(player)

    async def play_or_queue(
        self,
        *,
        guild: discord.Guild,
        requester: discord.Member,
        text_channel: discord.abc.MessageableChannel,
        tracks: Iterable[wavelink.Playable],
        fallback_tracks: Iterable[wavelink.Playable] | None = None,
        playlist_name: str | None = None,
    ) -> PlaybackResult:
        await self.ensure_backend_ready()
        if requester.voice is None or requester.voice.channel is None:
            raise UserVoiceChannelRequiredError("Voce precisa estar em um canal de voz para usar o play.")

        tracks_to_add = list(tracks)
        if not tracks_to_add:
            raise NothingPlayingError("Nenhuma faixa valida foi resolvida para reproducao.")

        player = await self._connect_or_move(guild, requester.voice.channel)
        if isinstance(text_channel, (discord.TextChannel, discord.Thread)):
            player.notify_channel_id = text_channel.id
        player.consecutive_track_failures = 0
        cancel_idle_shutdown = getattr(self.bot, "cancel_music_backend_idle_shutdown", None)
        if cancel_idle_shutdown is not None:
            cancel_idle_shutdown()

        if self._has_active_playback(player):
            await player.queue.put_wait(tracks_to_add)
            return PlaybackResult(
                status="queued",
                first_track=MusicTrack.from_playable(tracks_to_add[0]),
                added_count=len(tracks_to_add),
                playlist_name=playlist_name,
            )

        first_track = tracks_to_add[0]
        first_track.extras = {**dict(first_track.extras), "announce_on_start": False}
        player.pending_fallback_tracks = list(fallback_tracks or [])

        if len(tracks_to_add) > 1:
            await player.queue.put_wait(tracks_to_add[1:])

        await player.play(first_track, volume=self.default_volume)
        return PlaybackResult(
            status="playing",
            first_track=MusicTrack.from_playable(first_track),
            added_count=len(tracks_to_add),
            playlist_name=playlist_name,
        )

    def get_queue_snapshot(self, guild_id: int) -> tuple[MusicTrack | None, list[MusicTrack]]:
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return None, []

        player = self._get_player(guild)
        if player is None:
            return None, []

        current_track = MusicTrack.from_playable(player.current) if player.current is not None else None
        queued_tracks = [MusicTrack.from_playable(track) for track in player.queue]
        return current_track, queued_tracks

    async def remove_queued_tracks(self, guild: discord.Guild, indexes: list[int]) -> list[MusicTrack]:
        player = self._get_player(guild)
        if player is None:
            raise BotNotConnectedError("O bot nao esta conectado em nenhum canal de voz.")

        if not indexes:
            return []

        queue_tracks = list(player.queue)
        valid_indexes = sorted({index for index in indexes if 0 <= index < len(queue_tracks)})
        if not valid_indexes:
            return []

        removed_tracks: list[MusicTrack] = []
        remaining_tracks: list[wavelink.Playable] = []
        indexes_to_remove = set(valid_indexes)

        for index, playable in enumerate(queue_tracks):
            if index in indexes_to_remove:
                removed_tracks.append(MusicTrack.from_playable(playable))
                continue
            remaining_tracks.append(playable)

        player.queue.clear()
        if remaining_tracks:
            await player.queue.put_wait(remaining_tracks)

        return removed_tracks

    async def move_queued_track(self, guild: discord.Guild, source_index: int, target_index: int = 0) -> MusicTrack:
        player = self._get_player(guild)
        if player is None:
            raise BotNotConnectedError("O bot nao esta conectado em nenhum canal de voz.")

        if source_index < 0 or source_index >= len(player.queue):
            raise NothingPlayingError("Nao encontrei essa faixa na fila.")

        queue_tracks = list(player.queue)
        target_index = max(0, min(target_index, len(queue_tracks) - 1))
        playable = queue_tracks.pop(source_index)
        queue_tracks.insert(target_index, playable)
        player.queue.clear()
        await player.queue.put_wait(queue_tracks)
        return MusicTrack.from_playable(playable)

    async def play_next_in_queue(self, player: MusicPlayer) -> MusicTrack | None:
        try:
            next_track = player.queue.get()
        except wavelink.QueueEmpty:
            player.pending_fallback_tracks = []
            player.consecutive_track_failures = 0
            schedule_idle_shutdown = getattr(self.bot, "schedule_music_backend_idle_shutdown", None)
            if schedule_idle_shutdown is not None:
                schedule_idle_shutdown()
            return None

        player.pending_fallback_tracks = []
        await player.play(next_track, volume=self.default_volume)
        return MusicTrack.from_playable(next_track)

    async def play_next_fallback(self, player: MusicPlayer) -> MusicTrack | None:
        if not player.pending_fallback_tracks:
            return None

        next_track = player.pending_fallback_tracks.pop(0)
        next_track.extras = {**dict(next_track.extras), "announce_on_start": True}
        await player.play(next_track, volume=self.default_volume)
        return MusicTrack.from_playable(next_track)

    async def notify_now_playing(self, player: MusicPlayer, track: wavelink.Playable) -> None:
        if not getattr(track.extras, "announce_on_start", True):
            return

        channel_id = player.notify_channel_id
        if channel_id is None or player.guild is None:
            return

        channel = player.guild.get_channel(channel_id) or self.bot.get_channel(channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return

        music_track = MusicTrack.from_playable(track)
        await channel.send(f"▶️ Tocando agora: **{music_track.display_title}**")
        track.extras = {**dict(track.extras), "announce_on_start": False}

    async def halt_queue_after_playback_error(self, player: MusicPlayer, message: str) -> None:
        player.queue.clear()
        player.pending_fallback_tracks = []
        player.consecutive_track_failures = 0
        schedule_idle_shutdown = getattr(self.bot, "schedule_music_backend_idle_shutdown", None)
        if schedule_idle_shutdown is not None:
            schedule_idle_shutdown()

        channel_id = player.notify_channel_id
        if channel_id is None or player.guild is None:
            return

        channel = player.guild.get_channel(channel_id) or self.bot.get_channel(channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return

        await channel.send(message)

    def _ensure_backend_ready(self) -> None:
        if not self.backend_ready():
            raise MusicBackendUnavailableError(
                "O backend de musica via Lavalink nao esta disponivel. Verifique a configuracao do no externo."
            )

    def _get_player(self, guild: discord.Guild) -> MusicPlayer | None:
        voice_client = guild.voice_client
        if isinstance(voice_client, MusicPlayer):
            return voice_client
        return None

    async def _connect_or_move(
        self,
        guild: discord.Guild,
        target_channel: discord.VoiceChannel | discord.StageChannel,
    ) -> MusicPlayer:
        player = self._get_player(guild)
        if player is None:
            player = await target_channel.connect(cls=MusicPlayer, self_deaf=True)
            player.inactive_timeout = self.inactive_timeout
            await player.set_volume(self.default_volume)
            return player

        if player.channel and player.channel.id == target_channel.id:
            return player

        if self._has_active_playback(player):
            raise BotBusyInAnotherChannelError(
                "O bot ja esta reproduzindo audio em outro canal deste servidor."
            )

        await player.move_to(target_channel, self_deaf=True)
        return player

    @staticmethod
    def _has_active_playback(player: MusicPlayer) -> bool:
        return player.current is not None or player.playing or player.paused or len(player.queue) > 0
