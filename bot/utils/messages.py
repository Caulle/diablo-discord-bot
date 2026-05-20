from __future__ import annotations

import discord


def success_embed(message: str) -> discord.Embed:
    return discord.Embed(description=message, color=discord.Color.green())


def error_embed(message: str) -> discord.Embed:
    return discord.Embed(description=message, color=discord.Color.red())
