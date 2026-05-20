from __future__ import annotations

from dataclasses import dataclass

import wavelink


@dataclass(frozen=True, slots=True)
class MusicTrack:
    title: str
    artist_name: str | None
    webpage_url: str | None
    requested_by_id: int
    requested_by_name: str
    duration_seconds: int | None
    original_query: str
    source_kind: str
    source_name: str | None
    is_preview: bool | None

    @property
    def display_title(self) -> str:
        if self.artist_name:
            return f"{self.artist_name} - {self.title}"
        return self.title

    @classmethod
    def from_playable(cls, playable: wavelink.Playable) -> "MusicTrack":
        extras = dict(playable.extras) if playable.extras else {}
        return cls(
            title=playable.title,
            artist_name=playable.author or None,
            webpage_url=playable.uri,
            requested_by_id=int(extras.get("requester_id", 0)),
            requested_by_name=str(extras.get("requester_name", "Desconhecido")),
            duration_seconds=(playable.length // 1000) if playable.length else None,
            original_query=str(extras.get("original_query", playable.title)),
            source_kind=str(extras.get("source_kind", "unknown")),
            source_name=str(playable.source) if playable.source is not None else None,
            is_preview=playable.is_preview,
        )
