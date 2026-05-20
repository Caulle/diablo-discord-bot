from __future__ import annotations

import asyncio
from difflib import SequenceMatcher
import logging
from pathlib import Path
import re
from typing import Protocol

import aiohttp
import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

from bot.models.audio_catalog_track import AudioCatalogTrack
from bot.models.audio_metadata import AudioMetadata


class AudioCatalogRepository(Protocol):
    source_name: str

    async def search(self, metadata: AudioMetadata) -> AudioCatalogTrack | None:
        ...


class AudiusAudioRepository:
    def __init__(self, *, api_key: str | None = None) -> None:
        self.source_name = "Audius"
        self.api_key = api_key
        self.base_url = "https://api.audius.co/v1"

    async def search(self, metadata: AudioMetadata) -> AudioCatalogTrack | None:
        params = {
            "query": metadata.search_query,
            "limit": 10,
            "sort_method": "relevant",
        }

        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        async with aiohttp.ClientSession(headers=headers) as session:
            async with session.get(f"{self.base_url}/tracks/search", params=params) as response:
                if response.status != 200:
                    return None
                data = await response.json()

            items = data.get("data") or []
            ranked = self._rank_tracks(metadata, items)
            for item in ranked:
                track_id = item.get("id")
                if not track_id:
                    continue

                stream_params = {"no_redirect": "true"}
                if self.api_key:
                    stream_params["api_key"] = self.api_key

                async with session.get(
                    f"{self.base_url}/tracks/{track_id}/stream",
                    params=stream_params,
                ) as stream_response:
                    if stream_response.status != 200:
                        continue
                    stream_data = await stream_response.json()

                stream_url = stream_data.get("data")
                if not stream_url:
                    continue

                artist_name = ((item.get("user") or {}).get("name") or "").strip() or None
                title = str(item.get("title") or "").strip()
                permalink = str(item.get("permalink") or "").strip()
                if permalink.startswith("/"):
                    webpage_url = f"https://audius.co{permalink}"
                else:
                    webpage_url = permalink
                if not webpage_url:
                    webpage_url = f"https://audius.co/tracks/{track_id}"

                if not _is_candidate_acceptable(metadata, title):
                    continue

                return AudioCatalogTrack(
                    title=title or metadata.track_title,
                    artist_name=artist_name,
                    stream_url=stream_url,
                    webpage_url=webpage_url,
                    duration_seconds=item.get("duration"),
                    source_name=self.source_name,
                )

        return None

    @staticmethod
    def _rank_tracks(metadata: AudioMetadata, items: list[dict]) -> list[dict]:
        return sorted(items, key=lambda item: _match_score(metadata, item.get("title"), (item.get("user") or {}).get("name")), reverse=True)


class JamendoAudioRepository:
    def __init__(self, *, client_id: str | None = None) -> None:
        self.source_name = "Jamendo"
        self.client_id = client_id
        self.base_url = "https://api.jamendo.com/v3.0/tracks/"

    async def search(self, metadata: AudioMetadata) -> AudioCatalogTrack | None:
        if not self.client_id:
            return None

        params = {
            "client_id": self.client_id,
            "format": "json",
            "limit": 10,
            "search": metadata.search_query,
            "audioformat": "mp32",
            "order": "relevance",
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(self.base_url, params=params) as response:
                if response.status != 200:
                    return None
                data = await response.json()

        items = data.get("results") or []
        ranked = sorted(
            items,
            key=lambda item: _match_score(metadata, item.get("name"), item.get("artist_name")),
            reverse=True,
        )

        for item in ranked:
            stream_url = str(item.get("audio") or "").strip()
            if not stream_url:
                continue

            title = str(item.get("name") or metadata.track_title).strip()
            if not _is_candidate_acceptable(metadata, title):
                continue

            return AudioCatalogTrack(
                title=title,
                artist_name=str(item.get("artist_name") or "").strip() or None,
                stream_url=stream_url,
                webpage_url=str(item.get("shareurl") or item.get("shorturl") or "").strip() or stream_url,
                duration_seconds=item.get("duration"),
                source_name=self.source_name,
            )

        return None


class DeezerAudioRepository:
    def __init__(self) -> None:
        self.source_name = "Deezer Preview"
        self.base_url = "https://api.deezer.com/search/track"

    async def search(self, metadata: AudioMetadata) -> AudioCatalogTrack | None:
        params = {
            "q": metadata.search_query,
            "limit": 10,
            "order": "RATING_DESC",
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(self.base_url, params=params) as response:
                if response.status != 200:
                    return None
                data = await response.json()

        items = data.get("data") or []
        ranked = sorted(
            items,
            key=lambda item: _match_score(metadata, item.get("title"), (item.get("artist") or {}).get("name")),
            reverse=True,
        )

        for item in ranked:
            stream_url = str(item.get("preview") or "").strip()
            if not stream_url:
                continue

            title = str(item.get("title") or metadata.track_title).strip()
            if not _is_candidate_acceptable(metadata, title):
                continue

            artist_name = str((item.get("artist") or {}).get("name") or "").strip() or None
            webpage_url = str(item.get("link") or "").strip() or stream_url

            return AudioCatalogTrack(
                title=title,
                artist_name=artist_name,
                stream_url=stream_url,
                webpage_url=webpage_url,
                duration_seconds=item.get("duration"),
                source_name=self.source_name,
            )

        return None


class SoundCloudAudioRepository:
    def __init__(self) -> None:
        self.source_name = "SoundCloud"
        self._search_options = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "skip_download": True,
        }
        self._track_options = {
            "quiet": True,
            "no_warnings": True,
            "format": "bestaudio/best",
        }

    async def search(self, metadata: AudioMetadata) -> AudioCatalogTrack | None:
        candidates = await asyncio.to_thread(self._search_candidates, metadata.search_query)
        ranked = sorted(
            candidates,
            key=lambda item: _match_score(metadata, item.get("title"), item.get("uploader")),
            reverse=True,
        )

        for candidate in ranked:
            candidate_url = candidate.get("webpage_url") or candidate.get("url")
            if not candidate_url:
                continue

            info = await asyncio.to_thread(self._extract_track, candidate_url)
            if not info:
                continue

            stream_url = str(info.get("url") or "").strip()
            if not stream_url:
                continue

            if "/preview/" in stream_url:
                continue

            title = str(info.get("title") or metadata.track_title).strip()
            if not _is_candidate_acceptable(metadata, title):
                continue

            return AudioCatalogTrack(
                title=title,
                artist_name=str(info.get("uploader") or info.get("artist") or "").strip() or None,
                stream_url=stream_url,
                webpage_url=str(info.get("webpage_url") or candidate_url).strip(),
                duration_seconds=info.get("duration"),
                source_name=self.source_name,
            )

        return None

    def _search_candidates(self, query: str) -> list[dict]:
        try:
            with yt_dlp.YoutubeDL(self._search_options) as ydl:
                info = ydl.extract_info(f"scsearch10:{query}", download=False)
        except (DownloadError, ExtractorError):
            return []

        entries = (info or {}).get("entries") or []
        return [entry for entry in entries if entry]

    def _extract_track(self, url: str) -> dict | None:
        try:
            with yt_dlp.YoutubeDL(self._track_options) as ydl:
                return ydl.extract_info(url, download=False)
        except (DownloadError, ExtractorError):
            return None


class YtdlpAudioRepository:
    def __init__(self, *, cookies_path: str | None = None) -> None:
        self.source_name = "YTDLP"
        self._track_options = {
            "quiet": True,
            "no_warnings": True,
            "format": "bestaudio/best",
            "noplaylist": True,
            "remote_components": ["ejs:github"],
            "extractor_args": {
                "youtube": {
                    "player_client": ["mweb", "default"],
                },
            },
        }
        self._search_options = {
            **self._track_options,
            "extract_flat": "in_playlist",
            "skip_download": True,
        }
        if cookies_path and Path(cookies_path).is_file():
            self._track_options["cookiefile"] = cookies_path
            self._search_options["cookiefile"] = cookies_path

    async def search(self, metadata: AudioMetadata) -> AudioCatalogTrack | None:
        candidate_urls = []
        if metadata.source_url:
            candidate_urls.append(metadata.source_url)

        search_candidates = await asyncio.to_thread(self._search_candidates, metadata.search_query)
        for candidate in search_candidates:
            candidate_url = candidate.get("webpage_url") or candidate.get("url")
            if candidate_url:
                candidate_urls.append(candidate_url)

        seen_urls: set[str] = set()
        for candidate_url in candidate_urls:
            if candidate_url in seen_urls:
                continue
            seen_urls.add(candidate_url)

            info = await asyncio.to_thread(self._extract_track, candidate_url)
            if not info:
                continue

            stream_url = str(info.get("url") or "").strip()
            if not stream_url:
                continue

            title = str(info.get("title") or metadata.track_title).strip()
            if not _is_candidate_acceptable(metadata, title):
                continue

            return AudioCatalogTrack(
                title=title,
                artist_name=str(info.get("artist") or info.get("uploader") or info.get("channel") or "").strip() or None,
                stream_url=stream_url,
                webpage_url=str(info.get("webpage_url") or candidate_url).strip(),
                duration_seconds=info.get("duration"),
                source_name=self.source_name,
            )

        return None

    def _search_candidates(self, query: str) -> list[dict]:
        entries: list[dict] = []
        for search_query in (f"ytsearch5:{query}",):
            try:
                with yt_dlp.YoutubeDL(self._search_options) as ydl:
                    info = ydl.extract_info(search_query, download=False)
            except Exception:
                continue
            entries.extend(entry for entry in ((info or {}).get("entries") or []) if entry)
        return entries

    def _extract_track(self, url: str) -> dict | None:
        try:
            with yt_dlp.YoutubeDL(self._track_options) as ydl:
                return ydl.extract_info(url, download=False)
        except (DownloadError, ExtractorError):
            return None


class AudioCatalogResolver:
    def __init__(self, repositories: list[AudioCatalogRepository]) -> None:
        self.repositories = repositories
        self.logger = logging.getLogger(self.__class__.__name__)

    async def resolve(self, metadata: AudioMetadata) -> AudioCatalogTrack | None:
        for repository in self.repositories:
            self.logger.info(
                "Trying audio source %s for query '%s'",
                repository.source_name,
                metadata.search_query,
            )
            track = await repository.search(metadata)
            if track is not None:
                self.logger.info(
                    "Audio source %s resolved query '%s' to '%s'",
                    repository.source_name,
                    metadata.search_query,
                    track.title,
                )
                return track
            self.logger.info(
                "Audio source %s did not resolve query '%s'",
                repository.source_name,
                metadata.search_query,
            )
        return None


def _match_score(metadata: AudioMetadata, title: str | None, artist_name: str | None) -> float:
    normalized_title = (title or "").strip().lower()
    normalized_artist = (artist_name or "").strip().lower()
    expected_title = metadata.track_title.strip().lower()
    expected_artist = (metadata.artist_name or "").strip().lower()
    expected_query = metadata.search_query.strip().lower()

    title_score = SequenceMatcher(None, expected_title or expected_query, normalized_title).ratio()
    query_score = SequenceMatcher(None, expected_query, f"{normalized_artist} {normalized_title}".strip()).ratio()
    exact_title_bonus = 0.0
    variant_penalty = _variant_penalty(expected_query, normalized_title)

    if _normalize_for_exact_match(expected_title) == _normalize_for_exact_match(normalized_title):
        exact_title_bonus += 0.35

    if expected_artist and normalized_artist:
        artist_score = SequenceMatcher(None, expected_artist, normalized_artist).ratio()
        if _normalize_for_exact_match(expected_artist) == _normalize_for_exact_match(normalized_artist):
            exact_title_bonus += 0.15
        return ((title_score * 0.55) + (artist_score * 0.3) + (query_score * 0.15) + exact_title_bonus) - variant_penalty

    return ((title_score * 0.7) + (query_score * 0.3) + exact_title_bonus) - variant_penalty


def _normalize_for_exact_match(value: str) -> str:
    value = value.lower()
    value = re.sub(r"\((.*?)\)|\[(.*?)\]", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def _variant_penalty(expected_query: str, candidate_title: str) -> float:
    undesired_groups = (
        ("remix", "rmx", "mix"),
        ("flip",),
        ("edit",),
        ("nightcore",),
        ("live",),
        ("cover",),
        ("sped up", "speed up"),
        ("slowed", "slow"),
        ("mashup", "bootleg", "vip"),
        ("instrumental",),
    )

    penalty = 0.0
    for keywords in undesired_groups:
        if any(keyword in candidate_title for keyword in keywords) and not any(keyword in expected_query for keyword in keywords):
            penalty += 0.28

    return penalty


def _is_candidate_acceptable(metadata: AudioMetadata, candidate_title: str) -> bool:
    return _variant_penalty(metadata.search_query.strip().lower(), candidate_title.strip().lower()) < 0.28
