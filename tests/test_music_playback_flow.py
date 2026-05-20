from __future__ import annotations

from types import SimpleNamespace
import unittest

import bot.events.music_playback as music_events
from bot.events.music_playback import MusicPlaybackEvents
from bot.services.music.playback_service import MusicPlaybackService


class MusicPlaybackFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_skip_starts_only_one_next_track(self) -> None:
        player = _FakePlayer()
        next_track = SimpleNamespace(display_title="Next")
        service = MusicPlaybackService(bot=SimpleNamespace())
        service._get_player = lambda guild: player  # type: ignore[method-assign]

        async def play_next_in_queue(received_player):
            self.assertIs(received_player, player)
            player.play_next_calls += 1
            return next_track

        service.play_next_in_queue = play_next_in_queue  # type: ignore[method-assign]

        result = await service.skip(SimpleNamespace())

        self.assertIs(result, next_track)
        self.assertEqual(1, player.skip_calls)
        self.assertEqual(1, player.play_next_calls)

    async def test_track_end_only_advances_queue_when_finished(self) -> None:
        bot = SimpleNamespace(music_playback_service=_FakePlaybackService())
        cog = MusicPlaybackEvents(bot)
        player = _FakePlayer()
        original_music_player = music_events.MusicPlayer
        music_events.MusicPlayer = _FakePlayer  # type: ignore[assignment]

        try:
            await cog.on_wavelink_track_end(SimpleNamespace(player=player, reason="stopped"))
            await cog.on_wavelink_track_end(SimpleNamespace(player=player, reason="loadFailed"))
            await cog.on_wavelink_track_end(SimpleNamespace(player=player, reason="replaced"))
            self.assertEqual(0, bot.music_playback_service.play_next_calls)

            await cog.on_wavelink_track_end(SimpleNamespace(player=player, reason="finished"))
            self.assertEqual(1, bot.music_playback_service.play_next_calls)
        finally:
            music_events.MusicPlayer = original_music_player  # type: ignore[assignment]


class _FakePlayer:
    def __init__(self) -> None:
        self.current = object()
        self.skip_calls = 0
        self.play_next_calls = 0
        self.guild = SimpleNamespace(id=123)

    async def skip(self, *, force: bool = True) -> object:
        self.skip_calls += 1
        return self.current


class _FakePlaybackService:
    def __init__(self) -> None:
        self.play_next_calls = 0

    async def play_next_in_queue(self, player: _FakePlayer) -> None:
        self.play_next_calls += 1


if __name__ == "__main__":
    unittest.main()
