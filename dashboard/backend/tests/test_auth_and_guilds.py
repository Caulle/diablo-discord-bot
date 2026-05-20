import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services.discord import (
    ADMINISTRATOR,
    MANAGE_GUILD,
    list_manageable_guilds,
    user_can_manage_guild,
)
from app.services.session_tokens import (
    consume_oauth_state,
    delete_access_token,
    get_access_token,
    get_login_ticket,
    get_token_user,
    store_access_token,
    store_login_ticket,
    store_oauth_state,
)


class DashboardApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_health_check(self) -> None:
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_bot_status_reports_online_when_service_is_active(self) -> None:
        with patch("app.routes.bot_status.subprocess.run", return_value=Mock(returncode=0)):
            response = self.client.get("/bot/status")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "online"})

    def test_bot_status_reports_offline_when_service_is_inactive(self) -> None:
        with patch("app.routes.bot_status.subprocess.run", return_value=Mock(returncode=3)):
            response = self.client.get("/bot/status")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "offline"})

    def test_auth_me_defaults_to_anonymous(self) -> None:
        response = self.client.get("/auth/me")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"authenticated": False, "user": None, "dashboard_session_key": None},
        )

    def test_auth_config_includes_bot_invite_url(self) -> None:
        response = self.client.get("/auth/config")

        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertIn("discord_bot_invite_url", payload)
        if payload["discord_client_id_configured"]:
            self.assertIn("scope=bot+applications.commands", payload["discord_bot_invite_url"])

    def test_guilds_require_authentication(self) -> None:
        list_response = self.client.get("/guilds")
        detail_response = self.client.get("/guilds/123")

        self.assertEqual(list_response.status_code, 401)
        self.assertEqual(detail_response.status_code, 401)

    def test_login_redirects_with_error_when_oauth_is_incomplete(self) -> None:
        original_secret = get_settings().discord_client_secret
        get_settings().discord_client_secret = ""

        try:
            response = self.client.get("/auth/discord/login", follow_redirects=False)
        finally:
            get_settings().discord_client_secret = original_secret

        self.assertEqual(response.status_code, 307)
        self.assertIn("auth_error=missing_oauth_config", response.headers["location"])

    def test_callback_redirects_discord_errors_to_frontend(self) -> None:
        response = self.client.get(
            "/auth/discord/callback?error=access_denied&error_description=Denied",
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 307)
        self.assertIn("auth_error=access_denied", response.headers["location"])


class PermissionTests(unittest.TestCase):
    def test_manage_guild_permission_is_allowed(self) -> None:
        self.assertTrue(user_can_manage_guild(str(MANAGE_GUILD)))

    def test_administrator_permission_is_allowed(self) -> None:
        self.assertTrue(user_can_manage_guild(str(ADMINISTRATOR)))

    def test_owner_is_allowed_without_permission_bits(self) -> None:
        self.assertTrue(user_can_manage_guild("0", owner=True))

    def test_missing_permission_is_denied(self) -> None:
        self.assertFalse(user_can_manage_guild("0"))

    def test_invalid_permission_payload_is_denied(self) -> None:
        self.assertFalse(user_can_manage_guild("not-a-number"))


class SessionTokenTests(unittest.TestCase):
    def test_token_store_round_trip_and_delete(self) -> None:
        token_key = store_access_token("discord-token", {"id": "1", "username": "user"})

        self.assertEqual(get_access_token(token_key), "discord-token")
        self.assertEqual(get_token_user(token_key), {"id": "1", "username": "user"})

        delete_access_token(token_key)

        self.assertIsNone(get_access_token(token_key))
        self.assertIsNone(get_token_user(token_key))

    def test_oauth_state_store_consumes_once(self) -> None:
        store_oauth_state("state")

        self.assertTrue(consume_oauth_state("state"))
        self.assertFalse(consume_oauth_state("state"))

    def test_login_ticket_can_be_reused_during_short_handoff(self) -> None:
        ticket = store_login_ticket({"id": "1", "username": "user"}, "access-token")

        expected = ({"id": "1", "username": "user"}, "access-token")
        self.assertEqual(get_login_ticket(ticket), expected)
        self.assertEqual(get_login_ticket(ticket), expected)


class GuildFilterTests(unittest.IsolatedAsyncioTestCase):
    async def test_list_manageable_guilds_filters_and_sorts(self) -> None:
        user_guilds = [
            {"id": "1", "name": "Zeta", "permissions": str(MANAGE_GUILD), "owner": False},
            {"id": "2", "name": "Alpha", "permissions": "0", "owner": True},
            {"id": "3", "name": "Denied", "permissions": "0", "owner": False},
            {"id": "4", "name": "No Bot", "permissions": str(ADMINISTRATOR), "owner": False},
        ]

        with (
            patch("app.services.discord.fetch_user_guilds", new=AsyncMock(return_value=user_guilds)),
            patch("app.services.discord.fetch_bot_guild_ids", new=AsyncMock(return_value={"1", "2"})),
        ):
            result = await list_manageable_guilds("access-token")

        self.assertTrue(result.bot_lookup_configured)
        self.assertEqual(result.total_user_manageable, 3)
        self.assertEqual([guild.name for guild in result.guilds], ["Alpha", "Zeta"])


if __name__ == "__main__":
    unittest.main()
