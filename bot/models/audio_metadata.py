from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AudioMetadata:
    original_query: str
    source_kind: str
    search_query: str
    track_title: str
    artist_name: str | None
    source_url: str | None = None
    duration_seconds: int | None = None
    direct_stream_url: str | None = None
