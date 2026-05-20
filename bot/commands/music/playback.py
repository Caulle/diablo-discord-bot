from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil
from typing import Optional

import discord
from discord.ext import commands

from bot.commands.music.queue_controls import QueueManageView, has_queue_management_permission
from bot.models.music_track import MusicTrack
from bot.services.music.playback_service import (
    PlaybackResult,
    BotBusyInAnotherChannelError,
    BotNotConnectedError,
    MusicBackendUnavailableError,
    MusicPlaybackService,
    NothingPlayingError,
    UserVoiceChannelRequiredError,
)
from bot.services.music.source_resolver import ResolvedAudioLoad, SourceResolver, UnsupportedAudioSourceError
from bot.utils.messages import error_embed


@dataclass(slots=True)
class VoteState:
    channel_id: int
    track_key: str
    required_votes: int
    voter_ids: set[int] = field(default_factory=set)


class MusicCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.resolver: SourceResolver = bot.music_source_resolver
        self.playback_service: MusicPlaybackService = bot.music_playback_service
        self.control_votes: dict[tuple[int, str], VoteState] = {}

    @commands.hybrid_command(name="join", description="Conecta o bot ao seu canal de voz ou ao canal informado.")
    @commands.guild_only()
    async def join(
        self,
        ctx: commands.Context,
        channel: Optional[discord.VoiceChannel] = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o autor do comando."))
            return

        try:
            player = await self.playback_service.join(
                guild=ctx.guild,
                user_voice_channel=ctx.author.voice.channel if ctx.author.voice else None,
                requested_channel=channel,
            )
        except (MusicBackendUnavailableError, UserVoiceChannelRequiredError, BotBusyInAnotherChannelError) as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        await ctx.reply(f"Conectado em {player.channel.mention}")

    @commands.hybrid_command(name="leave", description="Desconecta o bot do canal de voz atual.")
    @commands.guild_only()
    async def leave(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o autor do comando."))
            return

        current_track, _ = self.playback_service.get_queue_snapshot(ctx.guild.id)
        if current_track is not None:
            if not await self._can_control_current_track(ctx.guild, ctx.author, current_track):
                await self._start_control_vote(
                    ctx=ctx,
                    action="leave",
                    current_track=current_track,
                    success_message="Votacao concluida. Encerrei a reproducao e desconectei o bot.",
                    execute_action=self.playback_service.leave,
                )
                return

        try:
            await self.playback_service.leave(ctx.guild)
        except BotNotConnectedError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        self._clear_control_votes(ctx.guild.id)
        await ctx.reply("Sai do canal de voz e limpei a fila.")

    @commands.hybrid_command(name="play", aliases=["p"], description="Toca um audio no canal de voz do usuario.")
    @commands.guild_only()
    async def play(
        self,
        ctx: commands.Context,
        query: Optional[str] = None,
        attachment: Optional[discord.Attachment] = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o autor do comando."))
            return

        if ctx.author.voice is None or ctx.author.voice.channel is None:
            await ctx.reply(embed=error_embed("Voce precisa estar em um canal de voz para usar o play."))
            return

        resolved_query = self._get_audio_input(ctx, query, attachment)
        if resolved_query is None:
            await ctx.reply(embed=error_embed("Informe um link, uma busca ou anexe um audio ao comando."))
            return

        if ctx.interaction is not None and not ctx.interaction.response.is_done():
            await ctx.defer()

        try:
            await self.playback_service.ensure_backend_ready()
        except MusicBackendUnavailableError as exc:
            await self._send_error(ctx, str(exc))
            return

        if self.resolver._is_spotify_playlist_url(resolved_query):
            await self._play_spotify_playlist(ctx, ctx.author, resolved_query)
            return

        try:
            load_result = await self.resolver.resolve(
                query=resolved_query,
                requested_by_id=ctx.author.id,
                requested_by_name=ctx.author.display_name,
            )
            playback_result = await self.playback_service.play_or_queue(
                guild=ctx.guild,
                requester=ctx.author,
                text_channel=ctx.channel,
                tracks=load_result.tracks,
                fallback_tracks=load_result.fallback_tracks,
                playlist_name=load_result.playlist_name,
            )
        except (
            MusicBackendUnavailableError,
            UnsupportedAudioSourceError,
            UserVoiceChannelRequiredError,
            BotBusyInAnotherChannelError,
            NothingPlayingError,
        ) as exc:
            await self._send_error(ctx, str(exc))
            return

        await self._send_message(ctx, self._build_playback_message(playback_result, load_result))

    async def _play_spotify_playlist(
        self,
        ctx: commands.Context,
        requester: discord.Member,
        playlist_url: str,
    ) -> None:
        try:
            playlist_name, track_urls = await self.resolver.metadata_resolver.resolve_spotify_playlist(playlist_url)
        except Exception:
            await self._send_error(ctx, "Nao consegui ler essa playlist do Spotify.")
            return

        resolved_count = 0
        first_result: PlaybackResult | None = None
        failed_tracks: list[str] = []

        for track_url in track_urls:
            track_label = track_url
            try:
                metadata = await self.resolver.metadata_resolver.resolve(track_url)
                track_label = self._format_track_label(metadata.artist_name, metadata.track_title)
            except Exception:
                pass

            try:
                load_result = await self.resolver.resolve(
                    query=track_url,
                    requested_by_id=requester.id,
                    requested_by_name=requester.display_name,
                )
                playback_result = await self.playback_service.play_or_queue(
                    guild=ctx.guild,
                    requester=requester,
                    text_channel=ctx.channel,
                    tracks=load_result.tracks[:1],
                    fallback_tracks=load_result.fallback_tracks,
                    playlist_name=playlist_name,
                )
            except UnsupportedAudioSourceError:
                failed_tracks.append(track_label)
                continue
            except (
                MusicBackendUnavailableError,
                UserVoiceChannelRequiredError,
                BotBusyInAnotherChannelError,
                NothingPlayingError,
            ) as exc:
                await self._send_error(ctx, str(exc))
                return

            resolved_count += 1
            if first_result is None:
                first_result = playback_result

        if first_result is None:
            message = "Nao encontrei nenhuma faixa utilizavel nessa playlist do Spotify."
            if failed_tracks:
                message += "\n\nFalharam:\n" + "\n".join(f"- {item}" for item in failed_tracks[:10])
            await self._send_error(ctx, message)
            return

        await self._send_message(
            ctx,
            self._build_playlist_progress_message(
                first_result=first_result,
                playlist_name=playlist_name,
                resolved_count=resolved_count,
                requested_count=len(track_urls),
                failed_tracks=failed_tracks,
            ),
        )

    @commands.hybrid_command(name="queue", description="Mostra a fila atual de reproducao.")
    @commands.guild_only()
    async def queue(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        current_track, queued_tracks = self.playback_service.get_queue_snapshot(ctx.guild.id)
        if current_track is None and not queued_tracks:
            await ctx.reply("A fila de reproducao esta vazia.")
            return

        embed = discord.Embed(
            title="Fila de reproducao",
            color=discord.Color.blurple(),
        )
        if current_track is not None:
            embed.add_field(
                name="Tocando agora",
                value=f"**{current_track.display_title}**\nSolicitado por {current_track.requested_by_name}",
                inline=False,
            )

        if queued_tracks:
            lines = []
            for index, track in enumerate(queued_tracks[:10], start=1):
                lines.append(f"`{index}.` {track.display_title} - {track.requested_by_name}")
            embed.add_field(name="Proximas faixas", value="\n".join(lines), inline=False)

            if len(queued_tracks) > 10:
                embed.set_footer(text=f"E mais {len(queued_tracks) - 10} faixa(s) na fila")

        view = None
        if queued_tracks and isinstance(ctx.author, discord.Member):
            settings = await self.bot.guild_settings_repository.get_guild_settings(ctx.guild.id)
            if has_queue_management_permission(ctx.author, settings):
                view = QueueManageView(bot=self.bot, guild_id=ctx.guild.id)
        await ctx.reply(embed=embed, view=view)

    @commands.hybrid_command(name="skip", description="Pula a faixa atual.")
    @commands.guild_only()
    async def skip(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o autor do comando."))
            return

        current_track, _ = self.playback_service.get_queue_snapshot(ctx.guild.id)
        if current_track is None:
            await ctx.reply(embed=error_embed("Nao ha nenhuma faixa tocando agora."))
            return

        if not await self._can_control_current_track(ctx.guild, ctx.author, current_track):
            await self._start_control_vote(
                ctx=ctx,
                action="skip",
                current_track=current_track,
                success_message_prefix="Votacao concluida. Faixa pulada.",
                execute_action=self.playback_service.skip,
            )
            return

        try:
            next_track = await self.playback_service.skip(ctx.guild)
        except (BotNotConnectedError, NothingPlayingError) as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        self._clear_control_votes(ctx.guild.id, "skip")
        if next_track is None:
            await ctx.reply("Faixa pulada. A fila acabou.")
            return

        await ctx.reply(f"Faixa pulada. Proxima: **{next_track.display_title}**")

    @commands.hybrid_command(name="pause", description="Pausa a faixa atual.")
    @commands.guild_only()
    async def pause(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            await self.playback_service.pause(ctx.guild)
        except (BotNotConnectedError, NothingPlayingError) as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        await ctx.reply("Reproducao pausada.")

    @commands.hybrid_command(name="resume", description="Retoma a faixa pausada.")
    @commands.guild_only()
    async def resume(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            await self.playback_service.resume(ctx.guild)
        except (BotNotConnectedError, NothingPlayingError) as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        await ctx.reply("Reproducao retomada.")

    @commands.hybrid_command(name="stop", description="Para a reproducao e limpa a fila.")
    @commands.guild_only()
    async def stop(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            await self.playback_service.stop(ctx.guild)
        except BotNotConnectedError as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        await ctx.reply("Reproducao parada e fila limpa.")

    @staticmethod
    def _get_audio_input(
        ctx: commands.Context,
        query: str | None,
        attachment: discord.Attachment | None,
    ) -> str | None:
        if attachment is not None:
            return attachment.url

        if query:
            return query

        if ctx.message.attachments:
            return ctx.message.attachments[0].url

        return None

    async def _send_message(self, ctx: commands.Context, message: str) -> None:
        if ctx.interaction is not None:
            await ctx.interaction.followup.send(message)
            return
        await ctx.reply(message)

    async def _send_error(self, ctx: commands.Context, message: str) -> None:
        if ctx.interaction is not None:
            await ctx.interaction.followup.send(embed=error_embed(message), ephemeral=True)
            return
        await ctx.reply(embed=error_embed(message))

    @staticmethod
    def _build_playback_message(result: PlaybackResult, load_result: ResolvedAudioLoad) -> str:
        if result.status == "playing":
            if result.playlist_name and result.added_count > 1:
                return (
                    f"▶️ Tocando agora: **{result.first_track.display_title}**\n"
                    f"📚 Playlist carregada: **{result.playlist_name}** com {result.added_count} faixa(s)."
                )
            return f"▶️ Tocando agora: **{result.first_track.display_title}**"

        if result.playlist_name and result.added_count > 1:
            return (
                f"📥 Playlist adicionada a fila: **{result.playlist_name}** "
                f"com {result.added_count} faixa(s)."
            )

        return f"📥 Adicionado a fila: **{result.first_track.display_title}**"

    @staticmethod
    def _build_playlist_progress_message(
        *,
        first_result: PlaybackResult,
        playlist_name: str | None,
        resolved_count: int,
        requested_count: int,
        failed_tracks: list[str],
    ) -> str:
        lines: list[str] = []
        if first_result.status == "playing":
            lines.append(f"▶️ Tocando agora: **{first_result.first_track.display_title}**")
        else:
            lines.append(f"📥 Adicionado a fila: **{first_result.first_track.display_title}**")

        lines.append(
            f"📚 Playlist carregada: **{playlist_name or 'Playlist do Spotify'}** "
            f"com {resolved_count}/{requested_count} faixa(s) resolvida(s)."
        )

        if failed_tracks:
            lines.append(f"⚠️ Falharam {len(failed_tracks)} faixa(s):")
            lines.extend(f"- {item}" for item in failed_tracks[:10])
            if len(failed_tracks) > 10:
                lines.append(f"- ... e mais {len(failed_tracks) - 10} faixa(s)")

        return "\n".join(lines)

    @staticmethod
    def _format_track_label(artist_name: str | None, track_title: str) -> str:
        if artist_name:
            return f"{artist_name} - {track_title}"
        return track_title

    async def _can_control_current_track(
        self,
        guild: discord.Guild,
        member: discord.Member,
        current_track: MusicTrack,
    ) -> bool:
        if current_track.requested_by_id == member.id:
            return True

        settings = await self.bot.guild_settings_repository.get_guild_settings(guild.id)
        return has_queue_management_permission(member, settings)

    async def _start_control_vote(
        self,
        *,
        ctx: commands.Context,
        action: str,
        current_track: MusicTrack,
        execute_action,
        success_message: str | None = None,
        success_message_prefix: str | None = None,
    ) -> None:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o servidor ou usuario."))
            return

        voice_channel = self._get_bot_voice_channel(ctx.guild)
        if voice_channel is None:
            await ctx.reply(embed=error_embed("O bot nao esta conectado em nenhum canal de voz."))
            return

        if ctx.author.voice is None or ctx.author.voice.channel is None or ctx.author.voice.channel.id != voice_channel.id:
            await ctx.reply(
                embed=error_embed("Voce precisa estar no mesmo canal de voz do bot para votar neste comando.")
            )
            return

        required_votes = self._required_vote_count(voice_channel)
        key = (ctx.guild.id, action)
        track_key = self._build_track_key(current_track)
        vote_state = self.control_votes.get(key)
        if (
            vote_state is None
            or vote_state.channel_id != voice_channel.id
            or vote_state.track_key != track_key
            or vote_state.required_votes != required_votes
        ):
            vote_state = VoteState(
                channel_id=voice_channel.id,
                track_key=track_key,
                required_votes=required_votes,
            )
            self.control_votes[key] = vote_state

        vote_state.voter_ids.add(ctx.author.id)
        current_votes = len(vote_state.voter_ids)
        if current_votes < vote_state.required_votes:
            action_label = "pular a faixa atual" if action == "skip" else "encerrar a reproducao e desconectar o bot"
            await ctx.reply(
                f"🗳️ {ctx.author.mention} iniciou uma votacao para {action_label}. "
                f"Votos: **{current_votes}/{vote_state.required_votes}**."
            )
            return

        self.control_votes.pop(key, None)

        try:
            action_result = await execute_action(ctx.guild)
        except (BotNotConnectedError, NothingPlayingError) as exc:
            await ctx.reply(embed=error_embed(str(exc)))
            return

        if action == "skip":
            self._clear_control_votes(ctx.guild.id, "skip")
            if action_result is None:
                await ctx.reply(f"{success_message_prefix or 'Votacao concluida. Faixa pulada.'} A fila acabou.")
                return
            await ctx.reply(
                f"{success_message_prefix or 'Votacao concluida. Faixa pulada.'} "
                f"Proxima: **{action_result.display_title}**"
            )
            return

        self._clear_control_votes(ctx.guild.id)
        await ctx.reply(success_message or "Votacao concluida.")

    @staticmethod
    def _get_bot_voice_channel(
        guild: discord.Guild,
    ) -> discord.VoiceChannel | discord.StageChannel | None:
        voice_client = guild.voice_client
        if voice_client is None:
            return None
        channel = getattr(voice_client, "channel", None)
        if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
            return channel
        return None

    @staticmethod
    def _required_vote_count(channel: discord.VoiceChannel | discord.StageChannel) -> int:
        human_count = sum(1 for member in channel.members if not member.bot)
        return max(1, ceil(human_count / 2))

    @staticmethod
    def _build_track_key(track: MusicTrack) -> str:
        return f"{track.webpage_url or track.original_query}|{track.title}|{track.requested_by_id}"

    def _clear_control_votes(self, guild_id: int, action: str | None = None) -> None:
        if action is not None:
            self.control_votes.pop((guild_id, action), None)
            return

        keys_to_remove = [key for key in self.control_votes if key[0] == guild_id]
        for key in keys_to_remove:
            self.control_votes.pop(key, None)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MusicCommands(bot))
