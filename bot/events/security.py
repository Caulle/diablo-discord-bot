from __future__ import annotations

from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
import logging

import discord
from discord.ext import commands

from bot.services.logging.server_log_service import ServerLogService
from bot.services.security.anti_raid_service import AntiRaidService, SecurityAction
from bot.utils.command_channels import is_administrator


class SecurityEvents(commands.Cog):
    RECENT_MESSAGE_SECONDS = 25
    ACTION_COOLDOWN_SECONDS = 60

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.logger = logging.getLogger(self.__class__.__name__)
        self.security_service = AntiRaidService()
        self.log_service = ServerLogService(bot)
        self._recent_messages: dict[tuple[int, int], deque[tuple[float, discord.Message]]] = defaultdict(deque)
        self._action_cooldowns: dict[tuple[int, int, str], float] = {}

    def cog_unload(self) -> None:
        self.log_service.close()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        if not isinstance(message.author, discord.Member):
            return
        if is_administrator(message.author):
            return

        now = datetime.now(tz=UTC).timestamp()
        self._track_message(message, now)

        actions = self.security_service.inspect_message(
            guild_id=message.guild.id,
            user_id=message.author.id,
            content=message.content or "",
            mention_count=self._count_mentions(message),
            mention_everyone=message.mention_everyone,
            attachment_count=len(message.attachments),
            now=now,
        )
        action = self.security_service.strongest_action(actions)
        if action is None:
            return

        if action.delete_recent_messages:
            await self._delete_recent_messages(message.guild, message.author.id)

        if self._is_action_on_cooldown(message.guild.id, message.author.id, action.rule, now):
            return

        timeout_applied = await self._timeout_member(
            member=message.author,
            action=action,
            reason=f"Protecao automatica: {action.rule}",
        )
        await self._log_security_action(
            guild=message.guild,
            title="Seguranca - Acao automatica",
            description=f"{ServerLogService.user_label(message.author)} em {message.channel.mention}",
            action=action,
            timeout_applied=timeout_applied,
            fields=[
                ("Regra", f"`{action.rule}`", True),
                ("Severidade", action.severity, True),
                ("Mensagem", f"[Abrir mensagem]({message.jump_url})", False),
                ("Motivo", action.reason, False),
            ],
        )
        self._mark_action_cooldown(message.guild.id, message.author.id, action.rule, now)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot:
            return

        now = datetime.now(tz=UTC).timestamp()
        action = self.security_service.inspect_member_join(
            guild_id=member.guild.id,
            user_id=member.id,
            account_created_at=member.created_at,
            now=now,
        )
        if action is None:
            return

        timeout_applied = await self._timeout_member(
            member=member,
            action=action,
            reason=f"Protecao automatica contra raid: {action.rule}",
        )
        await self._log_security_action(
            guild=member.guild,
            title="Seguranca - Possivel raid de entrada",
            description=ServerLogService.user_label(member),
            action=action,
            timeout_applied=timeout_applied,
            fields=[
                ("Regra", f"`{action.rule}`", True),
                ("Severidade", action.severity, True),
                ("Conta criada", f"<t:{int(member.created_at.timestamp())}:R>", True),
                ("Motivo", action.reason, False),
            ],
        )

    def _track_message(self, message: discord.Message, now: float) -> None:
        if message.guild is None:
            return
        key = (message.guild.id, message.author.id)
        recent_messages = self._recent_messages[key]
        recent_messages.append((now, message))
        cutoff = now - self.RECENT_MESSAGE_SECONDS
        while recent_messages and recent_messages[0][0] < cutoff:
            recent_messages.popleft()

    async def _delete_recent_messages(self, guild: discord.Guild, user_id: int) -> int:
        key = (guild.id, user_id)
        recent_messages = list(self._recent_messages.get(key, ()))
        deleted_count = 0

        for _, message in recent_messages[-20:]:
            if message.guild is None:
                continue
            channel = message.channel
            permissions = channel.permissions_for(guild.me) if guild.me is not None else None
            if permissions is None or not permissions.manage_messages:
                continue
            try:
                await message.delete(reason="Protecao automatica contra spam/raid.")
                deleted_count += 1
            except (discord.Forbidden, discord.NotFound):
                continue
            except discord.HTTPException as exc:
                self.logger.warning("Failed to delete suspicious message %s: %s", message.id, exc)

        return deleted_count

    async def _timeout_member(
        self,
        *,
        member: discord.Member,
        action: SecurityAction,
        reason: str,
    ) -> bool:
        guild = member.guild
        bot_member = guild.me
        if bot_member is None:
            return False
        if is_administrator(member):
            return False
        if not bot_member.guild_permissions.moderate_members:
            return False
        if bot_member.top_role <= member.top_role:
            return False

        timeout_until = datetime.now(tz=UTC) + timedelta(seconds=action.timeout_seconds)
        try:
            await member.timeout(timeout_until, reason=reason)
            return True
        except discord.Forbidden:
            return False
        except discord.HTTPException as exc:
            self.logger.warning("Failed to timeout suspicious member %s: %s", member.id, exc)
            return False

    async def _log_security_action(
        self,
        *,
        guild: discord.Guild,
        title: str,
        description: str,
        action: SecurityAction,
        timeout_applied: bool,
        fields: list[tuple[str, str, bool]],
    ) -> None:
        fields.append(
            (
                "Acao aplicada",
                (
                    f"Timeout por {action.timeout_seconds // 60} minuto(s)."
                    if timeout_applied
                    else "Somente alerta/log. Verifique permissao `Moderar membros` e hierarquia do cargo do bot."
                ),
                False,
            )
        )
        await self.log_service.send_log(
            guild=guild,
            title=title,
            description=description,
            color=discord.Color.red(),
            fields=fields,
            log_key="security_action",
        )

    def _is_action_on_cooldown(self, guild_id: int, user_id: int, rule: str, now: float) -> bool:
        key = (guild_id, user_id, rule)
        return self._action_cooldowns.get(key, 0) > now

    def _mark_action_cooldown(self, guild_id: int, user_id: int, rule: str, now: float) -> None:
        self._action_cooldowns[(guild_id, user_id, rule)] = now + self.ACTION_COOLDOWN_SECONDS

    @staticmethod
    def _count_mentions(message: discord.Message) -> int:
        mentioned_ids = {user.id for user in message.mentions}
        mentioned_role_ids = {role.id for role in message.role_mentions}
        return len(mentioned_ids) + len(mentioned_role_ids)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SecurityEvents(bot))
