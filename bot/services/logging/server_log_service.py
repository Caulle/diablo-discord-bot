from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
import logging

import discord
from discord.ext import commands


@dataclass(slots=True)
class PendingServerLog:
    guild_id: int
    channel_id: int
    embed: discord.Embed


class ServerLogService:
    MAX_FIELD_LENGTH = 1024
    MAX_QUEUE_SIZE = 300
    SEND_INTERVAL_SECONDS = 0.85

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self._queue: asyncio.Queue[PendingServerLog] = asyncio.Queue(maxsize=self.MAX_QUEUE_SIZE)
        self._worker_task = asyncio.create_task(self._process_queue(), name="server-log-worker")
        self._dropped_logs = 0

    async def send_log(
        self,
        *,
        guild: discord.Guild,
        title: str,
        description: str,
        color: discord.Color,
        fields: list[tuple[str, str, bool]] | None = None,
        log_key: str | None = None,
    ) -> None:
        log_key = log_key or self.log_key_from_title(title)
        if not await self.is_log_enabled(guild.id, log_key):
            return

        settings = await self.bot.guild_settings_repository.get_guild_settings(guild.id)
        if settings is None or settings.log_channel_id is None:
            return

        channel = guild.get_channel(settings.log_channel_id)
        if not isinstance(channel, discord.TextChannel):
            return

        permissions = channel.permissions_for(guild.me)
        if not permissions.view_channel or not permissions.send_messages or not permissions.embed_links:
            return

        embed = discord.Embed(
            title=title,
            description=description,
            color=color,
            timestamp=datetime.now(tz=UTC),
        )
        for name, value, inline in fields or []:
            embed.add_field(
                name=name,
                value=self.truncate(value, self.MAX_FIELD_LENGTH),
                inline=inline,
            )

        pending = PendingServerLog(guild_id=guild.id, channel_id=channel.id, embed=embed)
        try:
            self._queue.put_nowait(pending)
        except asyncio.QueueFull:
            self._dropped_logs += 1
            if self._dropped_logs == 1 or self._dropped_logs % 25 == 0:
                self.logger.warning(
                    "Server log queue is full; dropped %s log message(s). Consider disabling noisy log events.",
                    self._dropped_logs,
                )

    async def is_log_enabled(self, guild_id: int, log_key: str) -> bool:
        row = await self.bot.guild_settings_repository.database.fetchone(
            """
            SELECT enabled
            FROM guild_log_event_settings
            WHERE guild_id = ? AND event_key = ?
            """,
            (guild_id, log_key),
        )
        if row is None:
            return True
        return bool(row["enabled"])

    async def _process_queue(self) -> None:
        while True:
            pending = await self._queue.get()
            try:
                await self._send_pending_log(pending)
                await asyncio.sleep(self.SEND_INTERVAL_SECONDS)
            except asyncio.CancelledError:
                raise
            except discord.HTTPException as exc:
                self.logger.warning("Failed to send server log embed: %s", exc)
            except Exception:
                self.logger.exception("Unexpected failure while sending server log embed")
            finally:
                self._queue.task_done()

    async def _send_pending_log(self, pending: PendingServerLog) -> None:
        guild = self.bot.get_guild(pending.guild_id)
        if guild is None:
            return

        channel = guild.get_channel(pending.channel_id)
        if not isinstance(channel, discord.TextChannel):
            return

        permissions = channel.permissions_for(guild.me)
        if not permissions.view_channel or not permissions.send_messages or not permissions.embed_links:
            return

        await channel.send(embed=pending.embed)

    def close(self) -> None:
        self._worker_task.cancel()

    @staticmethod
    def log_key_from_title(title: str) -> str:
        title_prefix_map = {
            "Membros - Entrada": "member_join",
            "Membros - Saida": "member_leave",
            "Membros - Atualizacao": "member_update",
            "Usuario - Atualizacao global": "user_update",
            "Presenca - Atualizada": "user_update",
            "Mensagens - Enviada": "message_create",
            "Mensagens - Apagada sem cache": "message_delete_uncached",
            "Mensagens - Apagadas em massa": "message_bulk_delete",
            "Mensagens - Apagada": "message_delete",
            "Mensagens - Editada": "message_edit",
            "Mensagens - Digitando": "typing",
            "Reacoes - Todas removidas": "reaction_clear",
            "Reacoes - Emoji removido": "reaction_clear_emoji",
            "Reacoes - Usuario adicionou reacao": "reaction_add",
            "Reacoes - Usuario removeu reacao": "reaction_remove",
            "Voz - Estado atualizado": "voice_channel",
            "Servidor - Atualizado": "guild_update",
            "Comandos - Administrativo executado": "admin_command_prefix",
            "Comandos - Slash administrativo executado": "admin_command_slash",
            "Canais - Criado": "channel_create",
            "Canais - Apagado": "channel_delete",
            "Canais - Atualizado": "channel_update",
            "Canais - Pins atualizados": "channel_pins",
            "Threads - Criada": "thread_create",
            "Threads - Atualizada": "thread_update",
            "Threads - Apagada": "thread_delete",
            "Cargos - Criado": "role_create",
            "Cargos - Atualizado": "role_update",
            "Cargos - Apagado": "role_delete",
            "Moderacao - Usuario banido": "moderation_ban",
            "Moderacao - Usuario desbanido": "moderation_unban",
            "Convites - Criado": "invite_create",
            "Convites - Apagado": "invite_delete",
            "Webhooks - Atualizados": "webhooks_update",
            "Expressoes - Emojis atualizados": "emoji_update",
            "Expressoes - Figurinhas atualizadas": "sticker_update",
            "Evento agendado - Criado": "scheduled_event_create",
            "Evento agendado - Atualizado": "scheduled_event_update",
            "Evento agendado - Apagado": "scheduled_event_delete",
            "Evento agendado - Usuario": "scheduled_event_user_add",
            "Seguranca - Acao automatica": "security_action",
            "Seguranca - Possivel raid de entrada": "security_action",
        }
        for prefix, key in title_prefix_map.items():
            if title.startswith(prefix):
                return key
        if title.startswith("Gateway - "):
            return "gateway_generic"
        return "gateway_generic"

    @staticmethod
    def user_label(user: discord.abc.User) -> str:
        return f"{user.mention} (`{user.id}`)"

    @staticmethod
    def channel_label(channel: discord.abc.GuildChannel | discord.Thread | None) -> str:
        if channel is None:
            return "`canal desconhecido`"
        mention = getattr(channel, "mention", None)
        return f"{mention or channel.name} (`{channel.id}`)"

    @staticmethod
    def truncate(value: str | None, limit: int = 900) -> str:
        if value is None:
            return "`conteudo indisponivel`"
        clean_value = value.strip() or "`vazio`"
        if len(clean_value) <= limit:
            return clean_value
        return clean_value[: limit - 3] + "..."
