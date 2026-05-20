from __future__ import annotations

from types import SimpleNamespace
import unittest

from bot.commands.music.playback import MusicCommands
from bot.commands.music.queue_controls import build_manageable_options, has_queue_management_permission
from bot.models.guild_settings import GuildSettings


class MusicPermissionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.settings = GuildSettings(
            guild_id=1,
            prefix="d_",
            command_channel_id=None,
            log_channel_id=None,
            auto_role_id=None,
            dj_role_id=99,
            created_at="2026-04-23",
        )

    async def test_common_user_cannot_manage_queue(self) -> None:
        member = _build_member(member_id=10, role_ids=[5])
        bot = _build_bot(self.settings, _build_tracks())
        guild = SimpleNamespace(id=1)

        options = await build_manageable_options(bot, guild, member)

        self.assertEqual([], options)

    async def test_dj_can_manage_all_queue_tracks(self) -> None:
        member = _build_member(member_id=10, role_ids=[99])
        bot = _build_bot(self.settings, _build_tracks())
        guild = SimpleNamespace(id=1)

        options = await build_manageable_options(bot, guild, member)

        self.assertEqual(2, len(options))
        self.assertEqual([0, 1], [option.queue_index for option in options])

    def test_has_queue_management_permission_accepts_admin_or_dj(self) -> None:
        admin_member = _build_member(member_id=1, role_ids=[], administrator=True)
        dj_member = _build_member(member_id=2, role_ids=[99])
        common_member = _build_member(member_id=3, role_ids=[5])

        self.assertTrue(has_queue_management_permission(admin_member, self.settings))
        self.assertTrue(has_queue_management_permission(dj_member, self.settings))
        self.assertFalse(has_queue_management_permission(common_member, self.settings))

    def test_required_vote_count_ignores_bot_and_rounds_up_half(self) -> None:
        channel = SimpleNamespace(
            members=[
                SimpleNamespace(bot=False),
                SimpleNamespace(bot=False),
                SimpleNamespace(bot=False),
                SimpleNamespace(bot=True),
            ]
        )

        self.assertEqual(2, MusicCommands._required_vote_count(channel))


def _build_bot(settings: GuildSettings, tracks: list[SimpleNamespace]) -> SimpleNamespace:
    return SimpleNamespace(
        guild_settings_repository=SimpleNamespace(
            get_guild_settings=_async_return(settings),
        ),
        music_playback_service=SimpleNamespace(
            get_queue_snapshot=lambda guild_id: (None, tracks),
        ),
    )


def _build_tracks() -> list[SimpleNamespace]:
    return [
        SimpleNamespace(display_title="A", requested_by_id=1, requested_by_name="Um"),
        SimpleNamespace(display_title="B", requested_by_id=2, requested_by_name="Dois"),
    ]


def _build_member(*, member_id: int, role_ids: list[int], administrator: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        id=member_id,
        roles=[SimpleNamespace(id=role_id) for role_id in role_ids],
        guild_permissions=SimpleNamespace(administrator=administrator),
    )


def _async_return(value):
    async def _inner(*args, **kwargs):
        del args, kwargs
        return value

    return _inner


if __name__ == "__main__":
    unittest.main()
