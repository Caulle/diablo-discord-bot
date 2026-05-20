from __future__ import annotations

import unittest

from bot.services.music.source_resolver import SourceResolver


class SourceResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resolver = SourceResolver(search_prefix="ytsearch")

    def test_detects_spotify_link(self) -> None:
        result = self.resolver._detect_source_kind("https://open.spotify.com/track/123")
        self.assertEqual("spotify", result)

    def test_detects_deezer_link(self) -> None:
        result = self.resolver._detect_source_kind("https://www.deezer.com/track/123")
        self.assertEqual("deezer", result)

    def test_detects_text_query(self) -> None:
        result = self.resolver._detect_source_kind("lucidbeatz - let u go")
        self.assertEqual("text", result)

    def test_builds_exact_text_search_query(self) -> None:
        result = self.resolver._build_lavalink_query("lucidbeatz - let u go", "text")
        self.assertEqual('ytsearch:"lucidbeatz - let u go"', result)

    def test_leaves_url_untouched(self) -> None:
        query = "https://open.spotify.com/track/123"
        result = self.resolver._build_lavalink_query(query, "spotify")
        self.assertEqual(query, result)

    def test_skips_spotify_primary_load_when_direct_mode_is_disabled(self) -> None:
        resolver = SourceResolver(search_prefix="ytsearch", spotify_direct_enabled=False)

        self.assertFalse(resolver._should_try_primary_source("spotify"))
        self.assertTrue(resolver._should_try_primary_source("youtube"))

    def test_detects_spotify_playlist_url(self) -> None:
        resolver = SourceResolver(search_prefix="ytsearch")

        self.assertTrue(
            resolver._is_spotify_playlist_url("https://open.spotify.com/playlist/0laFUpGzwavurNjNR3Kpdb?si=49cdf94bf9e242d9")
        )
        self.assertFalse(
            resolver._is_spotify_playlist_url("https://open.spotify.com/track/6II8HGRVkvVUy0uIM4X5Qq?si=2d20efa3eb8e48cb")
        )


if __name__ == "__main__":
    unittest.main()
