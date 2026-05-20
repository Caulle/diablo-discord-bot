from __future__ import annotations

from dataclasses import dataclass
import os
from urllib.parse import urlparse

import wavelink

from bot.models.audio_metadata import AudioMetadata
from bot.services.music.audio_catalog_resolver import _is_candidate_acceptable, _match_score
from bot.services.music.input_metadata_resolver import InputMetadataResolver, InputMetadataResolverError


class UnsupportedAudioSourceError(Exception):
    """Raised when the provided input cannot be resolved into a playable source."""


@dataclass(frozen=True, slots=True)
class ResolvedAudioLoad:
    tracks: list[wavelink.Playable]
    fallback_tracks: list[wavelink.Playable]
    playlist_name: str | None
    source_kind: str
    original_query: str


class SourceResolver:
    def __init__(
        self,
        *,
        search_prefix: str = "ytsearch",
        cookies_path: str | None = None,
        spotify_direct_enabled: bool | None = None,
    ) -> None:
        self.search_prefix = search_prefix.strip().rstrip(":") or "ytsearch"
        self.metadata_resolver = InputMetadataResolver(cookies_path=cookies_path)
        if spotify_direct_enabled is None:
            spotify_direct_enabled = bool(
                (os.getenv("SPOTIFY_CLIENT_ID") or "").strip()
                and (os.getenv("SPOTIFY_CLIENT_SECRET") or "").strip()
            )
        self.spotify_direct_enabled = spotify_direct_enabled

    async def resolve(
        self,
        *,
        query: str,
        requested_by_id: int,
        requested_by_name: str,
    ) -> ResolvedAudioLoad:
        source_kind = self._detect_source_kind(query)
        if self._is_spotify_playlist_url(query):
            playlist_result = await self._resolve_spotify_playlist(
                query=query,
                requested_by_id=requested_by_id,
                requested_by_name=requested_by_name,
            )
            if playlist_result is not None:
                return playlist_result

        if self._should_try_primary_source(source_kind):
            primary_result = await self._fetch_tracks(
                query=self._build_lavalink_query(query, source_kind),
                source_kind=source_kind,
                original_query=query,
                requested_by_id=requested_by_id,
                requested_by_name=requested_by_name,
            )
            if primary_result is not None:
                return primary_result

        try:
            metadata = await self.metadata_resolver.resolve(query)
        except InputMetadataResolverError as exc:
            raise UnsupportedAudioSourceError(str(exc)) from exc

        if metadata.direct_stream_url:
            metadata_result = await self._fetch_tracks(
                query=metadata.direct_stream_url,
                source_kind=metadata.source_kind,
                original_query=metadata.original_query,
                requested_by_id=requested_by_id,
                requested_by_name=requested_by_name,
                metadata=metadata,
            )
            if metadata_result is not None:
                return metadata_result

        fallback_prefixes = self._build_search_prefixes(metadata.source_kind)
        resolved_candidates: list[wavelink.Playable] = []
        for prefix in fallback_prefixes:
            metadata_result = await self._fetch_tracks(
                query=self._build_lavalink_query(metadata.search_query, "text", prefix=prefix),
                source_kind=metadata.source_kind,
                original_query=metadata.original_query,
                requested_by_id=requested_by_id,
                requested_by_name=requested_by_name,
                metadata=metadata,
            )
            if metadata_result is not None:
                resolved_candidates.extend(metadata_result.tracks)

        deduplicated_candidates = self._deduplicate_tracks(resolved_candidates)
        if deduplicated_candidates:
            return ResolvedAudioLoad(
                tracks=deduplicated_candidates[:1],
                fallback_tracks=deduplicated_candidates[1:],
                playlist_name=None,
                source_kind=metadata.source_kind,
                original_query=metadata.original_query,
            )

        raise UnsupportedAudioSourceError(
            "Nao encontrei nenhuma faixa completa disponivel para o link ou texto informado."
        )

    async def _resolve_spotify_playlist(
        self,
        *,
        query: str,
        requested_by_id: int,
        requested_by_name: str,
    ) -> ResolvedAudioLoad | None:
        try:
            playlist_name, track_urls = await self.metadata_resolver.resolve_spotify_playlist(query)
        except InputMetadataResolverError:
            return None

        resolved_tracks: list[wavelink.Playable] = []
        for track_url in track_urls:
            try:
                track_result = await self.resolve(
                    query=track_url,
                    requested_by_id=requested_by_id,
                    requested_by_name=requested_by_name,
                )
            except UnsupportedAudioSourceError:
                continue
            if track_result.tracks:
                resolved_tracks.extend(track_result.tracks[:1])

        deduplicated_tracks = self._deduplicate_tracks(resolved_tracks)
        if not deduplicated_tracks:
            return None

        return ResolvedAudioLoad(
            tracks=deduplicated_tracks,
            fallback_tracks=[],
            playlist_name=playlist_name,
            source_kind="spotify",
            original_query=query,
        )

    async def _fetch_tracks(
        self,
        *,
        query: str,
        source_kind: str,
        original_query: str,
        requested_by_id: int,
        requested_by_name: str,
        metadata: AudioMetadata | None = None,
    ) -> ResolvedAudioLoad | None:
        try:
            search_result = await wavelink.Pool.fetch_tracks(query)
        except Exception:
            return None

        tracks = self._extract_tracks(search_result, metadata)
        if not tracks:
            return None

        for track in tracks:
            track.extras = {
                "requester_id": requested_by_id,
                "requester_name": requested_by_name,
                "original_query": original_query,
                "source_kind": source_kind,
                "announce_on_start": True,
            }

        playlist_name = search_result.name if isinstance(search_result, wavelink.Playlist) else None
        return ResolvedAudioLoad(
            tracks=tracks,
            fallback_tracks=[],
            playlist_name=playlist_name,
            source_kind=source_kind,
            original_query=query,
        )

    def _build_lavalink_query(self, query: str, source_kind: str, *, prefix: str | None = None) -> str:
        if source_kind != "text":
            return query

        normalized_query = " ".join(query.split()).replace('"', "")
        target_prefix = (prefix or self.search_prefix).strip().rstrip(":") or self.search_prefix
        return f'{target_prefix}:"{normalized_query}"'

    @staticmethod
    def _extract_tracks(
        search_result: wavelink.Search,
        metadata: AudioMetadata | None = None,
    ) -> list[wavelink.Playable]:
        if isinstance(search_result, wavelink.Playlist):
            return [track for track in search_result.tracks if not track.is_preview]

        candidates = [track for track in search_result if not track.is_preview]
        if not candidates:
            return []
        if metadata is None:
            return [candidates[0]]

        ranked = sorted(
            candidates,
            key=lambda track: _match_score(metadata, getattr(track, "title", None), getattr(track, "author", None)),
            reverse=True,
        )
        for track in ranked:
            if _is_candidate_acceptable(metadata, getattr(track, "title", "")):
                return [track]
        return [ranked[0]]

    @staticmethod
    def _build_search_prefixes(source_kind: str) -> list[str]:
        if source_kind in {"spotify", "deezer", "url"}:
            return ["ytmsearch", "scsearch", "ytsearch"]
        if source_kind == "text":
            return ["ytmsearch", "scsearch", "ytsearch"]
        return ["ytsearch"]

    @staticmethod
    def _deduplicate_tracks(tracks: list[wavelink.Playable]) -> list[wavelink.Playable]:
        deduplicated: list[wavelink.Playable] = []
        seen_keys: set[tuple[str, str, str]] = set()
        for track in tracks:
            key = (
                (getattr(track, "identifier", None) or "").strip().lower(),
                (getattr(track, "author", None) or "").strip().lower(),
                (getattr(track, "title", None) or "").strip().lower(),
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            deduplicated.append(track)
        return deduplicated

    @staticmethod
    def _detect_source_kind(query: str) -> str:
        parsed = urlparse(query.strip())
        if not parsed.scheme or not parsed.netloc:
            return "text"

        hostname = (parsed.hostname or "").lower()
        if "spotify" in hostname:
            return "spotify"
        if "deezer" in hostname:
            return "deezer"
        if "youtube" in hostname or "youtu.be" in hostname:
            return "youtube"
        if "soundcloud" in hostname:
            return "soundcloud"
        return "url"

    def _should_try_primary_source(self, source_kind: str) -> bool:
        if source_kind == "spotify":
            return self.spotify_direct_enabled
        return True

    @staticmethod
    def _is_spotify_playlist_url(query: str) -> bool:
        parsed = urlparse(query.strip())
        hostname = (parsed.hostname or "").lower()
        return "spotify" in hostname and "/playlist/" in parsed.path.lower()
