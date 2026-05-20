from __future__ import annotations

import asyncio
import html
from pathlib import Path
import re
import urllib.request
from urllib.parse import quote_plus, urlparse

import aiohttp
import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

from bot.models.audio_metadata import AudioMetadata


class InputMetadataResolverError(Exception):
    """Raised when metadata cannot be extracted from the user input."""


class InputMetadataResolver:
    def __init__(self, *, cookies_path: str | None = None) -> None:
        self._ydl_options = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "skip_download": True,
            "remote_components": ["ejs:github"],
            "extractor_args": {
                "youtube": {
                    "player_client": ["mweb", "default"],
                },
            },
        }
        if cookies_path and Path(cookies_path).is_file():
            self._ydl_options["cookiefile"] = cookies_path

    async def resolve(self, query: str) -> AudioMetadata:
        normalized_query = query.strip()
        if not normalized_query:
            raise InputMetadataResolverError("Informe um link, texto ou anexe um audio para tocar.")

        if self._looks_like_direct_audio(normalized_query):
            title = Path(urlparse(normalized_query).path).stem or "Audio direto"
            return AudioMetadata(
                original_query=normalized_query,
                source_kind="direct_audio",
                search_query=title,
                track_title=title,
                artist_name=None,
                source_url=normalized_query,
                direct_stream_url=normalized_query,
            )

        if not self._looks_like_url(normalized_query):
            artist_name, track_title = self._split_artist_and_title(normalized_query)
            return AudioMetadata(
                original_query=normalized_query,
                source_kind="text",
                search_query=self._build_search_query(artist_name, track_title),
                track_title=track_title,
                artist_name=artist_name,
            )

        parsed = urlparse(normalized_query)
        domain = parsed.netloc.lower()

        if domain in {"open.spotify.com", "spotify.link"}:
            return await self._resolve_spotify_url(normalized_query)

        if "deezer.com" in domain:
            return await self._resolve_deezer_url(normalized_query)

        if domain in {"www.youtube.com", "youtube.com", "youtu.be", "m.youtube.com"}:
            return await self._resolve_from_oembed(
                normalized_query,
                endpoint="https://www.youtube.com/oembed",
                source_kind="youtube",
            )

        if domain in {"soundcloud.com", "www.soundcloud.com", "on.soundcloud.com"}:
            return await self._resolve_from_oembed(
                normalized_query,
                endpoint="https://soundcloud.com/oembed",
                source_kind="soundcloud",
            )

        return await self._resolve_with_ytdlp(normalized_query)

    async def _resolve_deezer_url(self, url: str) -> AudioMetadata:
        parsed = urlparse(url)
        match = re.search(r"/track/(\d+)", parsed.path)
        if match is None:
            return await self._resolve_with_ytdlp(url)

        track_id = match.group(1)
        api_url = f"https://api.deezer.com/track/{track_id}"

        async with aiohttp.ClientSession() as session:
            async with session.get(api_url) as response:
                if response.status != 200:
                    raise InputMetadataResolverError("Nao consegui ler os metadados desse link de deezer.")
                data = await response.json()

        if data.get("error"):
            raise InputMetadataResolverError("Esse link de deezer nao retornou metadados utilizaveis.")

        title = str(data.get("title") or "").strip()
        artist = data.get("artist") or {}
        artist_name = str(artist.get("name") or "").strip() or None
        duration_seconds = data.get("duration")
        if not title:
            raise InputMetadataResolverError("Esse link de deezer nao retornou metadados utilizaveis.")

        return AudioMetadata(
            original_query=url,
            source_kind="deezer",
            search_query=self._build_search_query(artist_name, title),
            track_title=title,
            artist_name=artist_name,
            source_url=url,
            duration_seconds=duration_seconds,
        )

    async def _resolve_spotify_url(self, url: str) -> AudioMetadata:
        try:
            page_html = await asyncio.to_thread(self._fetch_spotify_page_html, url)
        except OSError:
            page_html = None

        if page_html:
            metadata = self._parse_spotify_html(url, page_html)
            if metadata is not None:
                return metadata

        return await self._resolve_from_oembed(
            url,
            endpoint="https://open.spotify.com/oembed",
            source_kind="spotify",
        )

    async def resolve_spotify_playlist(self, url: str) -> tuple[str | None, list[str]]:
        try:
            page_html = await asyncio.to_thread(self._fetch_spotify_page_html, url)
        except OSError as exc:
            raise InputMetadataResolverError("Nao consegui ler os metadados dessa playlist do spotify.") from exc

        if not page_html:
            raise InputMetadataResolverError("Nao consegui ler os metadados dessa playlist do spotify.")

        playlist_title = (
            self._extract_meta_content(page_html, "og:title")
            or self._extract_meta_content(page_html, "twitter:title")
            or self._extract_title_tag(page_html)
        )
        track_urls = self._extract_spotify_playlist_track_urls(page_html)
        if not track_urls:
            raise InputMetadataResolverError("Nao encontrei faixas utilizaveis nessa playlist do spotify.")

        return playlist_title, track_urls

    async def _resolve_from_oembed(self, url: str, *, endpoint: str, source_kind: str) -> AudioMetadata:
        oembed_url = f"{endpoint}?format=json&url={quote_plus(url)}"
        async with aiohttp.ClientSession() as session:
            async with session.get(oembed_url) as response:
                if response.status != 200:
                    raise InputMetadataResolverError(f"Nao consegui ler os metadados desse link de {source_kind}.")
                data = await response.json()

        title = str(data.get("title") or "").strip()
        author_name = str(data.get("author_name") or "").strip() or None
        if not title:
            raise InputMetadataResolverError(f"Esse link de {source_kind} nao retornou metadados utilizaveis.")

        guessed_artist, guessed_title = self._split_artist_and_title(title)
        artist_name = author_name or guessed_artist
        track_title = guessed_title

        return AudioMetadata(
            original_query=url,
            source_kind=source_kind,
            search_query=self._build_search_query(artist_name, track_title),
            track_title=track_title,
            artist_name=artist_name,
            source_url=url,
        )

    async def _resolve_with_ytdlp(self, url: str) -> AudioMetadata:
        try:
            info = await asyncio.to_thread(self._extract_info, url)
        except (DownloadError, ExtractorError) as exc:
            raise InputMetadataResolverError("Nao consegui extrair metadados desse link.") from exc

        if info is None:
            raise InputMetadataResolverError("Nao consegui extrair metadados desse link.")

        title = str(info.get("title") or "").strip()
        artist_name = str(info.get("artist") or info.get("uploader") or info.get("channel") or "").strip() or None
        if not title:
            raise InputMetadataResolverError("Esse link nao retornou metadados suficientes para buscar a faixa.")

        guessed_artist, guessed_title = self._split_artist_and_title(title)
        if artist_name is None:
            artist_name = guessed_artist

        return AudioMetadata(
            original_query=url,
            source_kind="url",
            search_query=self._build_search_query(artist_name, guessed_title),
            track_title=guessed_title,
            artist_name=artist_name,
            source_url=url,
            duration_seconds=info.get("duration"),
        )

    def _extract_info(self, url: str) -> dict | None:
        with yt_dlp.YoutubeDL(self._ydl_options) as ydl:
            return ydl.extract_info(url, download=False)

    @staticmethod
    def _fetch_spotify_page_html(url: str) -> str | None:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
            },
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read().decode("utf-8", errors="replace")

    @classmethod
    def _parse_spotify_html(cls, url: str, page_html: str) -> AudioMetadata | None:
        title = cls._extract_meta_content(page_html, "og:title") or cls._extract_meta_content(page_html, "twitter:title")
        if not title:
            return None

        artist_name = (
            cls._extract_meta_content(page_html, "music:musician_description")
            or cls._extract_artist_from_description(
                cls._extract_meta_content(page_html, "og:description")
                or cls._extract_meta_content(page_html, "twitter:description")
                or cls._extract_meta_content(page_html, "description")
            )
        )
        duration_seconds = cls._parse_int(cls._extract_meta_content(page_html, "music:duration"))

        return AudioMetadata(
            original_query=url,
            source_kind="spotify",
            search_query=cls._build_search_query(artist_name, title),
            track_title=title,
            artist_name=artist_name,
            source_url=url,
            duration_seconds=duration_seconds,
        )

    @staticmethod
    def _extract_spotify_playlist_track_urls(page_html: str) -> list[str]:
        matches = re.findall(r'<meta name="music:song" content="([^"]+)"', page_html, flags=re.IGNORECASE)
        deduplicated: list[str] = []
        seen_urls: set[str] = set()
        for value in matches:
            normalized = html.unescape(value).strip()
            if not normalized or normalized in seen_urls:
                continue
            seen_urls.add(normalized)
            deduplicated.append(normalized)
        return deduplicated

    @staticmethod
    def _extract_title_tag(page_html: str) -> str | None:
        match = re.search(r"<title>(.*?)</title>", page_html, flags=re.IGNORECASE | re.DOTALL)
        if match is None:
            return None
        value = html.unescape(match.group(1)).strip()
        if not value:
            return None
        return re.sub(r"\s*\|\s*Spotify\s*$", "", value, flags=re.IGNORECASE).strip() or None

    @staticmethod
    def _extract_meta_content(page_html: str, meta_name: str) -> str | None:
        pattern = re.compile(
            rf'<meta[^>]+(?:property|name)=["\']{re.escape(meta_name)}["\'][^>]+content=["\']([^"\']+)["\']',
            re.IGNORECASE,
        )
        match = pattern.search(page_html)
        if match is None:
            return None
        return html.unescape(match.group(1)).strip() or None

    @staticmethod
    def _extract_artist_from_description(description: str | None) -> str | None:
        if not description:
            return None
        normalized = html.unescape(description)
        normalized = normalized.replace("·", "|").replace("•", "|").replace("?", "|")
        pieces = [piece.strip() for piece in normalized.split("|") if piece.strip()]
        if not pieces:
            return None

        ignored_tokens = {"song", "album", "single", "spotify", "listen to"}
        for piece in pieces:
            lowered = piece.lower()
            if lowered in ignored_tokens:
                continue
            if re.fullmatch(r"\d{4}", piece):
                continue
            return piece
        return None

    @staticmethod
    def _parse_int(value: str | None) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _split_artist_and_title(value: str) -> tuple[str | None, str]:
        normalized = value.strip()
        for separator in (" - ", " – ", " — "):
            if separator in normalized:
                artist_name, track_title = normalized.split(separator, 1)
                artist_name = artist_name.strip() or None
                track_title = track_title.strip() or normalized
                return artist_name, track_title
        return None, normalized

    @staticmethod
    def _build_search_query(artist_name: str | None, track_title: str) -> str:
        if artist_name:
            return f"{artist_name} {track_title}".strip()
        return track_title.strip()

    @staticmethod
    def _looks_like_url(value: str) -> bool:
        parsed = urlparse(value)
        return bool(parsed.scheme and parsed.netloc)

    @staticmethod
    def _looks_like_direct_audio(value: str) -> bool:
        path = urlparse(value).path.lower()
        return path.endswith((".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".flac", ".webm"))
