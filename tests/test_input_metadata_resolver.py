from __future__ import annotations

import unittest

from bot.services.music.input_metadata_resolver import InputMetadataResolver


class InputMetadataResolverTests(unittest.TestCase):
    def test_parses_spotify_html_metadata(self) -> None:
        page_html = """
        <html>
            <head>
                <meta property="og:title" content="Lua Cheia" />
                <meta property="og:description" content="Marina Sena · Coisas Naturais · Song · 2025" />
                <meta name="music:musician_description" content="Marina Sena" />
                <meta name="music:duration" content="197" />
            </head>
        </html>
        """

        metadata = InputMetadataResolver._parse_spotify_html(
            "https://open.spotify.com/track/6II8HGRVkvVUy0uIM4X5Qq",
            page_html,
        )

        self.assertIsNotNone(metadata)
        assert metadata is not None
        self.assertEqual("spotify", metadata.source_kind)
        self.assertEqual("Lua Cheia", metadata.track_title)
        self.assertEqual("Marina Sena", metadata.artist_name)
        self.assertEqual("Marina Sena Lua Cheia", metadata.search_query)
        self.assertEqual(197, metadata.duration_seconds)

    def test_extracts_artist_from_description_when_specific_tag_is_missing(self) -> None:
        artist_name = InputMetadataResolver._extract_artist_from_description(
            "Marina Sena · Coisas Naturais · Song · 2025"
        )

        self.assertEqual("Marina Sena", artist_name)

    def test_extracts_track_urls_from_spotify_playlist_html(self) -> None:
        page_html = """
        <html>
            <head>
                <meta property="og:title" content="blablabla" />
                <meta name="music:song" content="https://open.spotify.com/track/aaa" />
                <meta name="music:song" content="https://open.spotify.com/track/bbb" />
                <meta name="music:song" content="https://open.spotify.com/track/aaa" />
            </head>
        </html>
        """

        track_urls = InputMetadataResolver._extract_spotify_playlist_track_urls(page_html)

        self.assertEqual(
            [
                "https://open.spotify.com/track/aaa",
                "https://open.spotify.com/track/bbb",
            ],
            track_urls,
        )


if __name__ == "__main__":
    unittest.main()
