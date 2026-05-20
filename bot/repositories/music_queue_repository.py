from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from bot.models.music_track import MusicTrack


@dataclass(slots=True)
class GuildQueueState:
    current_track: MusicTrack | None = None
    notify_channel_id: int | None = None
    queue: deque[MusicTrack] = field(default_factory=deque)


class MusicQueueRepository:
    def __init__(self) -> None:
        self._states: dict[int, GuildQueueState] = {}

    def get_state(self, guild_id: int) -> GuildQueueState:
        if guild_id not in self._states:
            self._states[guild_id] = GuildQueueState()
        return self._states[guild_id]

    def enqueue(self, guild_id: int, track: MusicTrack) -> int:
        state = self.get_state(guild_id)
        state.queue.append(track)
        return len(state.queue)

    def dequeue(self, guild_id: int) -> MusicTrack | None:
        state = self.get_state(guild_id)
        if not state.queue:
            return None
        return state.queue.popleft()

    def set_current_track(self, guild_id: int, track: MusicTrack | None) -> None:
        self.get_state(guild_id).current_track = track

    def set_notify_channel(self, guild_id: int, channel_id: int | None) -> None:
        self.get_state(guild_id).notify_channel_id = channel_id

    def get_notify_channel(self, guild_id: int) -> int | None:
        return self.get_state(guild_id).notify_channel_id

    def list_tracks(self, guild_id: int) -> list[MusicTrack]:
        return list(self.get_state(guild_id).queue)

    def get_current_track(self, guild_id: int) -> MusicTrack | None:
        return self.get_state(guild_id).current_track

    def clear(self, guild_id: int) -> None:
        state = self.get_state(guild_id)
        state.queue.clear()
        state.current_track = None
        state.notify_channel_id = None
