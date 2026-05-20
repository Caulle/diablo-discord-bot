from __future__ import annotations

import unittest

from bot.models.audio_metadata import AudioMetadata
from bot.services.music.source_resolver import SourceResolver


class _StubTrack:
    def __init__(self, title: str, *, is_preview: bool = False, identifier: str | None = None, author: str | None = None) -> None:
        self.title = title
        self.is_preview = is_preview
        self.identifier = identifier or title
        self.author = author or ""


class SourceSelectionTests(unittest.TestCase):
    def test_non_playlist_search_uses_only_first_full_track(self) -> None:
        resolver = SourceResolver()
        search_result = [
            _StubTrack("primeira"),
            _StubTrack("segunda"),
            _StubTrack("terceira"),
        ]

        selected = resolver._extract_tracks(search_result)

        self.assertEqual(1, len(selected))
        self.assertEqual("primeira", selected[0].title)

    def test_non_playlist_search_skips_preview_before_selecting_first_full_track(self) -> None:
        resolver = SourceResolver()
        search_result = [
            _StubTrack("preview", is_preview=True),
            _StubTrack("primeira-valida"),
            _StubTrack("segunda-valida"),
        ]

        selected = resolver._extract_tracks(search_result)

        self.assertEqual(1, len(selected))
        self.assertEqual("primeira-valida", selected[0].title)

    def test_prefers_non_variant_candidate_when_metadata_is_available(self) -> None:
        resolver = SourceResolver()
        metadata = AudioMetadata(
            original_query="https://open.spotify.com/track/abc",
            source_kind="spotify",
            search_query="Marina Sena Lua Cheia",
            track_title="Lua Cheia",
            artist_name="Marina Sena",
        )
        search_result = [
            _StubTrack("Marina Sena - Lua Cheia (Visualizer)"),
            _StubTrack("Lua Cheia"),
            _StubTrack("Lua Cheia (slowed)"),
        ]
        search_result[0].author = "Marina Sena"
        search_result[1].author = "Marina Sena"
        search_result[2].author = "Marina Sena"

        selected = resolver._extract_tracks(search_result, metadata)

        self.assertEqual(1, len(selected))
        self.assertEqual("Lua Cheia", selected[0].title)

    def test_uses_soundcloud_first_for_spotify_and_deezer_metadata_queries(self) -> None:
        resolver = SourceResolver()

        self.assertEqual(["ytmsearch", "scsearch", "ytsearch"], resolver._build_search_prefixes("spotify"))
        self.assertEqual(["ytmsearch", "scsearch", "ytsearch"], resolver._build_search_prefixes("deezer"))

    def test_deduplicates_same_track_candidates_from_multiple_sources(self) -> None:
        resolver = SourceResolver()
        tracks = [
            _StubTrack("Lua Cheia", identifier="abc", author="Marina Sena"),
            _StubTrack("Lua Cheia", identifier="abc", author="Marina Sena"),
            _StubTrack("Lua Cheia (Visualizer)", identifier="def", author="Marina Sena"),
        ]

        selected = resolver._deduplicate_tracks(tracks)

        self.assertEqual(2, len(selected))
        self.assertEqual("abc", selected[0].identifier)
        self.assertEqual("def", selected[1].identifier)


if __name__ == "__main__":
    unittest.main()
