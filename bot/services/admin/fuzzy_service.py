from __future__ import annotations

from dataclasses import dataclass
import logging
import random

import discord


class FuzzyPermissionError(Exception):
    pass


class FuzzyChannelError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class FuzzyMoveResult:
    moved_count: int
    skipped_count: int
    target_channels: list[discord.VoiceChannel]


class FuzzyService:
    def __init__(self) -> None:
        self.logger = logging.getLogger(self.__class__.__name__)

    async def scatter_voice_members(
        self,
        *,
        guild: discord.Guild,
        actor: discord.Member,
        source_channel: discord.VoiceChannel,
    ) -> FuzzyMoveResult:
        self._validate_bot_permissions(guild)

        members_to_move = [member for member in source_channel.members if not member.bot]
        if not members_to_move:
            raise FuzzyChannelError("Nao encontrei usuarios humanos conectados nesse canal de voz.")

        if not self._get_available_target_channels(guild, source_channel):
            raise FuzzyChannelError(
                "Nao encontrei outros canais de voz disponiveis para espalhar os usuarios."
            )

        moved_count = 0
        skipped_count = 0
        used_target_channels: list[discord.VoiceChannel] = []
        for member in members_to_move:
            target_channels = self._get_available_target_channels(guild, source_channel)
            if not target_channels:
                skipped_count += 1
                continue

            target_channel = random.choice(target_channels)
            try:
                await member.move_to(
                    target_channel,
                    reason=f"Fuzzy command requested by {actor} ({actor.id})",
                )
                moved_count += 1
                if target_channel not in used_target_channels:
                    used_target_channels.append(target_channel)
            except discord.HTTPException as exc:
                skipped_count += 1
                self.logger.warning(
                    "Failed to fuzzy-move member %s from %s to %s: %s",
                    member.id,
                    source_channel.id,
                    target_channel.id,
                    exc,
                )

        return FuzzyMoveResult(
            moved_count=moved_count,
            skipped_count=skipped_count,
            target_channels=used_target_channels,
        )

    @staticmethod
    def _validate_bot_permissions(guild: discord.Guild) -> None:
        bot_member = guild.me
        if bot_member is None:
            raise FuzzyPermissionError("Nao consegui identificar minhas permissoes neste servidor.")
        if not bot_member.guild_permissions.move_members:
            raise FuzzyPermissionError("Eu preciso da permissao `Mover membros` para usar este comando.")

    @staticmethod
    def _get_available_target_channels(
        guild: discord.Guild,
        source_channel: discord.VoiceChannel,
    ) -> list[discord.VoiceChannel]:
        bot_member = guild.me
        if bot_member is None:
            return []

        channels: list[discord.VoiceChannel] = []
        for channel in guild.voice_channels:
            if channel.id == source_channel.id:
                continue
            permissions = channel.permissions_for(bot_member)
            if not permissions.view_channel or not permissions.connect:
                continue
            if channel.user_limit and len(channel.members) >= channel.user_limit:
                continue
            channels.append(channel)
        return channels
