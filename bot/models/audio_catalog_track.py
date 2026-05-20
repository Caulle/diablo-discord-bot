from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AudioCatalogTrack:
    title: str
    artist_name: str | None
    stream_url: str
    webpage_url: str
    duration_seconds: int | None
    source_name: str
