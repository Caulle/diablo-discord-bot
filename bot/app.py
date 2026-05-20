from __future__ import annotations

import asyncio
import logging

import discord

from bot.config.logging import setup_logging
from bot.config.settings import Settings, get_settings
from bot.core.bot import ModularBot


async def run() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)

    logger = logging.getLogger(__name__)
    logger.info("Starting bot application")

    bot = ModularBot(settings=settings)

    try:
        await bot.start(settings.discord_token)
    except discord.LoginFailure:
        logger.error(
            "Discord rejected the bot token. Check DISCORD_TOKEN in the .env file and regenerate it if needed."
        )
    except KeyboardInterrupt:
        logger.info("Shutdown requested by keyboard interrupt")
    finally:
        await bot.close()
        logger.info("Bot application stopped")


def main() -> None:
    asyncio.run(run())
