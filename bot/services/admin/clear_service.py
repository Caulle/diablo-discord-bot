from __future__ import annotations

import logging

import discord


class InvalidClearAmountError(Exception):
    pass


class InvalidClearChannelError(Exception):
    pass


class MissingClearPermissionsError(Exception):
    pass


class ClearService:
    MIN_AMOUNT = 1
    MAX_AMOUNT = 1000

    def __init__(self) -> None:
        self.logger = logging.getLogger(self.__class__.__name__)

    async def clear_messages(
        self,
        *,
        guild: discord.Guild,
        actor: discord.Member,
        channel: discord.abc.GuildChannel,
        amount: int,
        exclude_message_id: int | None = None,
        own_only: bool = False,
        target_user_id: int | None = None,
    ) -> int:
        self._validate_amount(amount)
        self._validate_channel(channel)
        self._validate_bot_permissions(guild, channel)

        effective_target_user_id = actor.id if own_only else target_user_id
        self.logger.info(
            (
                "Clearing %s message(s) in channel %s (%s) in guild %s requested by %s (%s) "
                "own_only=%s target_user_id=%s"
            ),
            amount,
            getattr(channel, "name", "unknown"),
            channel.id,
            guild.id,
            actor,
            actor.id,
            own_only,
            effective_target_user_id,
        )

        scan_limit = self._resolve_scan_limit(
            amount,
            exclude_message_id=exclude_message_id,
            filtered_by_user=effective_target_user_id is not None,
        )
        matched_count = 0

        def should_delete(message: discord.Message) -> bool:
            nonlocal matched_count
            if exclude_message_id is not None and message.id == exclude_message_id:
                return False
            if effective_target_user_id is not None and message.author.id != effective_target_user_id:
                return False
            if matched_count >= amount:
                return False
            matched_count += 1
            return True

        deleted = await channel.purge(
            limit=scan_limit,
            check=should_delete,
            bulk=True,
            reason=f"Clear command requested by {actor} ({actor.id})",
        )
        return len(deleted)

    def _resolve_scan_limit(self, amount: int, *, exclude_message_id: int | None, filtered_by_user: bool) -> int:
        extra_for_command = 1 if exclude_message_id is not None else 0
        if not filtered_by_user:
            return amount + extra_for_command

        # User messages can be sparse, so scan a wider recent window while keeping the operation bounded.
        return min(self.MAX_AMOUNT + extra_for_command, max(amount + extra_for_command, amount * 10))

    def _validate_amount(self, amount: int) -> None:
        if amount < self.MIN_AMOUNT or amount > self.MAX_AMOUNT:
            raise InvalidClearAmountError(
                f"Informe uma quantidade entre {self.MIN_AMOUNT} e {self.MAX_AMOUNT} mensagens."
            )

    @staticmethod
    def _validate_channel(channel: discord.abc.GuildChannel) -> None:
        if not isinstance(channel, (discord.TextChannel, discord.Thread, discord.VoiceChannel)):
            raise InvalidClearChannelError("Este comando so pode limpar chats de texto, topicos ou chats de voz.")
        if not hasattr(channel, "purge"):
            raise InvalidClearChannelError("Nao consegui limpar mensagens neste tipo de canal.")

    @staticmethod
    def _validate_bot_permissions(
        guild: discord.Guild,
        channel: discord.abc.GuildChannel,
    ) -> None:
        bot_member = guild.me
        if bot_member is None:
            raise MissingClearPermissionsError("Nao consegui identificar as permissoes do bot neste servidor.")

        permissions = channel.permissions_for(bot_member)
        missing_permissions: list[str] = []
        if not permissions.manage_messages:
            missing_permissions.append("Gerenciar Mensagens")
        if not permissions.read_message_history:
            missing_permissions.append("Ler Historico de Mensagens")
        if not permissions.view_channel:
            missing_permissions.append("Ver Canal")

        if missing_permissions:
            joined_permissions = ", ".join(missing_permissions)
            raise MissingClearPermissionsError(f"Preciso das permissoes: {joined_permissions}.")
