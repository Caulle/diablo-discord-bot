from __future__ import annotations

from datetime import UTC, datetime, timedelta
import unittest

from bot.services.security.anti_raid_service import AntiRaidService


class AntiRaidServiceTests(unittest.TestCase):
    def test_detects_message_spam(self) -> None:
        service = AntiRaidService()
        actions = []

        for index in range(service.MESSAGE_LIMIT):
            actions = service.inspect_message(
                guild_id=1,
                user_id=2,
                content=f"mensagem {index}",
                mention_count=0,
                mention_everyone=False,
                attachment_count=0,
                now=100 + index * 0.5,
            )

        self.assertTrue(any(action.rule == "message_spam" for action in actions))

    def test_detects_duplicate_spam(self) -> None:
        service = AntiRaidService()
        actions = []

        for index in range(service.DUPLICATE_LIMIT):
            actions = service.inspect_message(
                guild_id=1,
                user_id=2,
                content="compra isso agora",
                mention_count=0,
                mention_everyone=False,
                attachment_count=0,
                now=200 + index,
            )

        self.assertTrue(any(action.rule == "duplicate_spam" for action in actions))

    def test_detects_mass_mentions(self) -> None:
        service = AntiRaidService()

        actions = service.inspect_message(
            guild_id=1,
            user_id=2,
            content="olha isso",
            mention_count=service.MASS_MENTION_LIMIT,
            mention_everyone=False,
            attachment_count=0,
            now=300,
        )

        self.assertTrue(any(action.rule == "mass_mention" for action in actions))

    def test_detects_young_account_join_raid(self) -> None:
        service = AntiRaidService()
        action = None
        now = datetime.now(tz=UTC).timestamp()
        young_account_created_at = datetime.now(tz=UTC) - timedelta(hours=2)

        for index in range(service.YOUNG_JOIN_LIMIT):
            action = service.inspect_member_join(
                guild_id=1,
                user_id=100 + index,
                account_created_at=young_account_created_at,
                now=now + index,
            )

        self.assertIsNotNone(action)
        self.assertEqual("young_account_join_raid", action.rule)


if __name__ == "__main__":
    unittest.main()
