from __future__ import annotations

import unittest

from bot.utils.game_tokens import GameTokenError, create_game_token, verify_game_token


class GameTokenTests(unittest.TestCase):
    def test_creates_and_verifies_token(self) -> None:
        token = create_game_token(
            secret="secret",
            guild_id=123,
            user_id=456,
            ttl_seconds=60,
            now=1_000,
            nonce="nonce-1",
        )

        payload = verify_game_token(token=token, secret="secret", now=1_010)

        self.assertEqual(payload.guild_id, 123)
        self.assertEqual(payload.user_id, 456)
        self.assertEqual(payload.nonce, "nonce-1")

    def test_rejects_tampered_token(self) -> None:
        token = create_game_token(secret="secret", guild_id=123, user_id=456, now=1_000)
        body, signature = token.split(".", 1)

        with self.assertRaises(GameTokenError):
            verify_game_token(token=f"{body}x.{signature}", secret="secret", now=1_010)

    def test_rejects_expired_token(self) -> None:
        token = create_game_token(secret="secret", guild_id=123, user_id=456, ttl_seconds=60, now=1_000)

        with self.assertRaises(GameTokenError):
            verify_game_token(token=token, secret="secret", now=1_061)


if __name__ == "__main__":
    unittest.main()
