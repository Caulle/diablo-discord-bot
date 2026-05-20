from __future__ import annotations

import logging

from discord.ext import commands
import wavelink

from bot.services.music.playback_service import MusicPlayer


class MusicPlaybackEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)

    @commands.Cog.listener()
    async def on_wavelink_node_ready(self, payload: wavelink.NodeReadyEventPayload) -> None:
        self.logger.info(
            "Lavalink node %s ready (resumed=%s)",
            payload.node.identifier,
            payload.resumed,
        )
        self.bot.music_backend_ready = True

    @commands.Cog.listener()
    async def on_wavelink_track_start(self, payload: wavelink.TrackStartEventPayload) -> None:
        player = payload.player
        if not isinstance(player, MusicPlayer):
            return

        await self.bot.music_playback_service.notify_now_playing(player, payload.original or payload.track)

    @commands.Cog.listener()
    async def on_wavelink_track_end(self, payload: wavelink.TrackEndEventPayload) -> None:
        player = payload.player
        if not isinstance(player, MusicPlayer):
            return

        reason = payload.reason.lower()
        if reason != "finished":
            self.logger.info(
                "Track ended without automatic queue advance in guild %s (reason=%s)",
                player.guild.id if player.guild else "unknown",
                payload.reason,
            )
            return

        player.consecutive_track_failures = 0
        try:
            await self.bot.music_playback_service.play_next_in_queue(player)
        except Exception:
            self.logger.exception("Failed to continue queue for guild %s", player.guild.id if player.guild else "unknown")

    @commands.Cog.listener()
    async def on_wavelink_track_exception(self, payload: wavelink.TrackExceptionEventPayload) -> None:
        player = payload.player
        self.logger.error(
            "Lavalink raised a track exception in guild %s: %s",
            player.guild.id if player and player.guild else "unknown",
            payload.exception,
        )

        if isinstance(player, MusicPlayer):
            try:
                fallback_track = await self.bot.music_playback_service.play_next_fallback(player)
                if fallback_track is not None:
                    self.logger.info(
                        "Retried playback with fallback track '%s' in guild %s",
                        fallback_track.display_title,
                        player.guild.id if player.guild else "unknown",
                    )
                    return

                player.consecutive_track_failures += 1
                exception_text = str(payload.exception).lower()
                if self._is_youtube_login_block(exception_text):
                    await self.bot.music_playback_service.halt_queue_after_playback_error(
                        player,
                        (
                            "O YouTube/YouTube Music bloqueou a reproducao dessa faixa pedindo login. "
                            "Parei a fila para nao pular todas as musicas automaticamente."
                        ),
                    )
                    return

                if player.consecutive_track_failures >= player.max_consecutive_track_failures:
                    await self.bot.music_playback_service.halt_queue_after_playback_error(
                        player,
                        (
                            "Varias faixas falharam em sequencia. "
                            "Parei a fila para evitar pular a playlist inteira automaticamente."
                        ),
                    )
                    return

                await self.bot.music_playback_service.play_next_in_queue(player)
            except Exception:
                self.logger.exception(
                    "Failed to skip errored track and continue queue for guild %s",
                    player.guild.id if player.guild else "unknown",
                )

    @staticmethod
    def _is_youtube_login_block(exception_text: str) -> bool:
        return "requires login" in exception_text or "sign in" in exception_text


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MusicPlaybackEvents(bot))
