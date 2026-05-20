from __future__ import annotations

import unittest

from bot.models.audio_catalog_track import AudioCatalogTrack
from bot.models.audio_metadata import AudioMetadata
from bot.services.music.audio_catalog_resolver import AudioCatalogResolver, _is_candidate_acceptable, _match_score


class _StubRepository:
    def __init__(self, name: str, track: AudioCatalogTrack | None) -> None:
        self.source_name = name
        self.track = track
        self.calls = 0

    async def search(self, metadata: AudioMetadata) -> AudioCatalogTrack | None:
        self.calls += 1
        return self.track


class AudioCatalogResolverTests(unittest.IsolatedAsyncioTestCase):
    async def test_tries_next_repository_when_previous_has_no_match(self) -> None:
        metadata = AudioMetadata(
            original_query="let u go",
            source_kind="text",
            search_query="lucidbeatz let u go",
            track_title="let u go",
            artist_name="lucidbeatz",
        )
        expected_track = AudioCatalogTrack(
            title="Let U Go",
            artist_name="lucidbeatz",
            stream_url="https://example.com/audio.mp3",
            webpage_url="https://example.com/page",
            duration_seconds=120,
            source_name="Repo B",
        )
        repo_a = _StubRepository("Repo A", None)
        repo_b = _StubRepository("Repo B", expected_track)
        repo_c = _StubRepository("Repo C", None)

        resolver = AudioCatalogResolver([repo_a, repo_b, repo_c])
        resolved = await resolver.resolve(metadata)

        self.assertEqual(expected_track, resolved)
        self.assertEqual(1, repo_a.calls)
        self.assertEqual(1, repo_b.calls)
        self.assertEqual(0, repo_c.calls)

    async def test_returns_none_when_no_repository_resolves(self) -> None:
        metadata = AudioMetadata(
            original_query="missing song",
            source_kind="text",
            search_query="missing song",
            track_title="missing song",
            artist_name=None,
        )
        repo_a = _StubRepository("Repo A", None)
        repo_b = _StubRepository("Repo B", None)

        resolver = AudioCatalogResolver([repo_a, repo_b])
        resolved = await resolver.resolve(metadata)

        self.assertIsNone(resolved)
        self.assertEqual(1, repo_a.calls)
        self.assertEqual(1, repo_b.calls)

    def test_prefers_original_track_over_remix_when_query_does_not_ask_for_variant(self) -> None:
        metadata = AudioMetadata(
            original_query="lucidbeatz - let u go",
            source_kind="text",
            search_query="lucidbeatz let u go",
            track_title="let u go",
            artist_name="lucidbeatz",
        )

        original_score = _match_score(metadata, "Let U Go", "lucidbeatz")
        remix_score = _match_score(metadata, "let u go (skrt flip)", "Skrt")

        self.assertGreater(original_score, remix_score)

    def test_allows_variant_when_user_explicitly_requests_it(self) -> None:
        metadata = AudioMetadata(
            original_query="lucidbeatz - let u go remix",
            source_kind="text",
            search_query="lucidbeatz let u go remix",
            track_title="let u go remix",
            artist_name="lucidbeatz",
        )

        remix_score = _match_score(metadata, "let u go remix", "lucidbeatz")
        original_score = _match_score(metadata, "Let U Go", "lucidbeatz")

        self.assertGreater(remix_score, original_score)

    def test_rejects_variant_candidate_when_query_does_not_request_it(self) -> None:
        metadata = AudioMetadata(
            original_query="lucidbeatz - let u go",
            source_kind="text",
            search_query="lucidbeatz let u go",
            track_title="let u go",
            artist_name="lucidbeatz",
        )

        self.assertFalse(_is_candidate_acceptable(metadata, "let u go (skrt flip)"))
        self.assertTrue(_is_candidate_acceptable(metadata, "Let U Go"))
