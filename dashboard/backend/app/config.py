from functools import lru_cache
from pathlib import Path
from base64 import urlsafe_b64decode

from dotenv import dotenv_values
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Discord Bot Dashboard API"
    environment: str = "development"
    frontend_origin: str = Field(default="http://localhost:5173")
    frontend_auth_success_url: str = Field(default="http://localhost:5173")
    session_secret: str = Field(default="change-me-before-production")
    session_cookie_name: str = Field(default="bot_dashboard_session")
    discord_client_id: str = Field(default="")
    discord_client_secret: str = Field(default="")
    discord_redirect_uri: str = Field(default="http://localhost:8000/auth/discord/callback")
    discord_api_base_url: str = Field(default="https://discord.com/api")
    discord_oauth_scope: str = Field(default="identify guilds")
    discord_bot_token: SecretStr = Field(default=SecretStr(""))
    bot_database_url: str = Field(default="sqlite:///data/bot.sqlite3")
    dashboard_session_store_path: str = Field(default="data/dashboard_sessions.sqlite3")
    bot_service_name: str = Field(default="diablo-bot")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def model_post_init(self, __context: object) -> None:
        root_env = Path(__file__).resolve().parents[3] / ".env"
        bot_env = dotenv_values(root_env)

        if not self.discord_bot_token.get_secret_value():
            bot_token = bot_env.get("DISCORD_TOKEN")
            if bot_token:
                self.discord_bot_token = SecretStr(bot_token)

        if not self.discord_client_id:
            client_id = _client_id_from_bot_token(self.discord_bot_token.get_secret_value())
            if client_id:
                self.discord_client_id = client_id

        if bot_database_url := bot_env.get("DATABASE_URL"):
            self.bot_database_url = bot_database_url


def _client_id_from_bot_token(token: str) -> str | None:
    if not token:
        return None

    token_head = token.split(".", 1)[0]
    padding = "=" * (-len(token_head) % 4)

    try:
        return urlsafe_b64decode(f"{token_head}{padding}").decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
