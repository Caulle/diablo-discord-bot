from __future__ import annotations

import discord
from discord.ext import commands

from bot.services.logging.server_log_service import ServerLogService


FUZZY_OWNER_USER_ID = 852728578541748244


class ServerLogEvents(commands.Cog):
    GENERIC_GATEWAY_EVENTS = {
        "APPLICATION_COMMAND_PERMISSIONS_UPDATE": "Permissoes de comando atualizadas",
        "AUTO_MODERATION_RULE_CREATE": "Regra de automoderacao criada",
        "AUTO_MODERATION_RULE_UPDATE": "Regra de automoderacao atualizada",
        "AUTO_MODERATION_RULE_DELETE": "Regra de automoderacao apagada",
        "AUTO_MODERATION_ACTION_EXECUTION": "Automoderacao executou uma acao",
        "GUILD_AUDIT_LOG_ENTRY_CREATE": "Entrada criada no audit log",
        "GUILD_INTEGRATIONS_UPDATE": "Integracoes do servidor atualizadas",
        "INTEGRATION_CREATE": "Integracao criada",
        "INTEGRATION_UPDATE": "Integracao atualizada",
        "INTEGRATION_DELETE": "Integracao removida",
        "GUILD_SOUNDBOARD_SOUND_CREATE": "Som do soundboard criado",
        "GUILD_SOUNDBOARD_SOUND_UPDATE": "Som do soundboard atualizado",
        "GUILD_SOUNDBOARD_SOUND_DELETE": "Som do soundboard apagado",
        "GUILD_SOUNDBOARD_SOUNDS_UPDATE": "Soundboard atualizado",
        "MESSAGE_POLL_VOTE_ADD": "Voto em enquete adicionado",
        "MESSAGE_POLL_VOTE_REMOVE": "Voto em enquete removido",
        "VOICE_CHANNEL_EFFECT_SEND": "Efeito enviado em canal de voz",
        "SUBSCRIPTION_CREATE": "Assinatura criada",
        "SUBSCRIPTION_UPDATE": "Assinatura atualizada",
        "SUBSCRIPTION_DELETE": "Assinatura apagada",
        "ENTITLEMENT_CREATE": "Entitlement criado",
        "ENTITLEMENT_UPDATE": "Entitlement atualizado",
        "ENTITLEMENT_DELETE": "Entitlement apagado",
    }

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.log_service = ServerLogService(bot)

    def cog_unload(self) -> None:
        self.log_service.close()

    @commands.Cog.listener()
    async def on_socket_response(self, payload: dict) -> None:
        event_name = payload.get("t")
        if event_name not in self.GENERIC_GATEWAY_EVENTS:
            return

        data = payload.get("d") or {}
        guild_id = data.get("guild_id")
        if guild_id is None:
            return

        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return

        fields = [
            ("Evento Gateway", f"`{event_name}`", True),
            ("Resumo", ServerLogService.truncate(self._summarize_payload(data)), False),
        ]
        await self.log_service.send_log(
            guild=guild,
            title=f"Gateway - {self.GENERIC_GATEWAY_EVENTS[event_name]}",
            description="Evento registrado diretamente do Gateway do Discord.",
            color=discord.Color.dark_embed(),
            fields=fields,
        )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        await self.log_service.send_log(
            guild=member.guild,
            title="Membros - Entrada",
            description=ServerLogService.user_label(member),
            color=discord.Color.green(),
            fields=[("Conta criada", f"<t:{int(member.created_at.timestamp())}:R>", True)],
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self.log_service.send_log(
            guild=member.guild,
            title="Membros - Saida",
            description=ServerLogService.user_label(member),
            color=discord.Color.red(),
        )

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        changes = []
        if before.nick != after.nick:
            if await self.log_service.is_log_enabled(after.guild.id, "member_nick_update"):
                changes.append(f"Apelido: `{before.nick or before.name}` -> `{after.nick or after.name}`")

        before_roles = set(before.roles)
        after_roles = set(after.roles)
        added_roles = [role.mention for role in after_roles - before_roles if role.name != "@everyone"]
        removed_roles = [role.mention for role in before_roles - after_roles if role.name != "@everyone"]
        if await self.log_service.is_log_enabled(after.guild.id, "member_roles_update"):
            if added_roles:
                changes.append("Cargos adicionados: " + ", ".join(added_roles))
            if removed_roles:
                changes.append("Cargos removidos: " + ", ".join(removed_roles))

        if getattr(before, "timed_out_until", None) != getattr(after, "timed_out_until", None):
            if await self.log_service.is_log_enabled(after.guild.id, "member_timeout_update"):
                changes.append(
                    f"Timeout: `{before.timed_out_until}` -> `{after.timed_out_until}`"
                )

        if not changes:
            return

        await self.log_service.send_log(
            guild=after.guild,
            title="Membros - Atualizacao",
            description=ServerLogService.user_label(after),
            color=discord.Color.blue(),
            fields=[("Alteracoes", "\n".join(changes), False)],
        )

    @commands.Cog.listener()
    async def on_user_update(self, before: discord.User, after: discord.User) -> None:
        changes = []
        if before.name != after.name:
            changes.append(f"Nome: `{before.name}` -> `{after.name}`")
        if before.discriminator != after.discriminator:
            changes.append(f"Discriminador: `{before.discriminator}` -> `{after.discriminator}`")
        if before.avatar != after.avatar:
            changes.append("Avatar alterado.")

        if not changes:
            return

        for guild in self.bot.guilds:
            if guild.get_member(after.id) is None:
                continue
            await self.log_service.send_log(
                guild=guild,
                title="Usuario - Atualizacao global",
                description=ServerLogService.user_label(after),
                color=discord.Color.blue(),
                fields=[("Alteracoes", "\n".join(changes), False)],
            )

    @commands.Cog.listener()
    async def on_presence_update(self, before: discord.Member, after: discord.Member) -> None:
        changes = []
        if before.status != after.status:
            changes.append(f"Status: `{before.status}` -> `{after.status}`")

        before_activities = ", ".join(activity.name for activity in before.activities) or "Nenhuma"
        after_activities = ", ".join(activity.name for activity in after.activities) or "Nenhuma"
        if before_activities != after_activities:
            changes.append(f"Atividades: `{before_activities}` -> `{after_activities}`")

        if not changes:
            return

        await self.log_service.send_log(
            guild=after.guild,
            title="Presenca - Atualizada",
            description=ServerLogService.user_label(after),
            color=discord.Color.blue(),
            fields=[("Alteracoes", "\n".join(changes), False)],
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        if await self._is_owner_fuzzy_command_message(message):
            return

        fields = [
            ("Conteudo", ServerLogService.truncate(message.content), False),
            ("Mensagem", f"[Abrir mensagem]({message.jump_url})", False),
        ]
        if message.attachments and await self.log_service.is_log_enabled(message.guild.id, "message_attachments"):
            attachments = "\n".join(attachment.url for attachment in message.attachments)
            fields.insert(1, ("Anexos", ServerLogService.truncate(attachments), False))
        await self.log_service.send_log(
            guild=message.guild,
            title="Mensagens - Enviada",
            description=f"{ServerLogService.user_label(message.author)} em {message.channel.mention}",
            color=discord.Color.dark_grey(),
            fields=fields,
        )

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        if self._consume_suppressed_message_log(message.id):
            return
        if await self._is_owner_fuzzy_command_message(message):
            return

        await self.log_service.send_log(
            guild=message.guild,
            title="Mensagens - Apagada",
            description=f"{ServerLogService.user_label(message.author)} em {message.channel.mention}",
            color=discord.Color.orange(),
            fields=[("Conteudo", ServerLogService.truncate(message.content), False)],
        )

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        if payload.cached_message is not None or payload.guild_id is None:
            return
        if self._consume_suppressed_message_log(payload.message_id):
            return

        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return

        await self.log_service.send_log(
            guild=guild,
            title="Mensagens - Apagada sem cache",
            description=f"Mensagem `{payload.message_id}` apagada em <#{payload.channel_id}>.",
            color=discord.Color.orange(),
        )

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]) -> None:
        if not messages or messages[0].guild is None:
            return

        await self.log_service.send_log(
            guild=messages[0].guild,
            title="Mensagens - Apagadas em massa",
            description=f"`{len(messages)}` mensagens apagadas em {messages[0].channel.mention}.",
            color=discord.Color.orange(),
        )

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if before.guild is None or before.author.bot or before.content == after.content:
            return

        await self.log_service.send_log(
            guild=before.guild,
            title="Mensagens - Editada",
            description=f"{ServerLogService.user_label(before.author)} em {before.channel.mention}",
            color=discord.Color.blue(),
            fields=[
                ("Antes", ServerLogService.truncate(before.content), False),
                ("Depois", ServerLogService.truncate(after.content), False),
                ("Mensagem", f"[Abrir mensagem]({after.jump_url})", False),
            ],
        )

    @commands.Cog.listener()
    async def on_typing(self, channel, user, when) -> None:
        guild = getattr(channel, "guild", None)
        if guild is None or user.bot:
            return
        if user.id == FUZZY_OWNER_USER_ID:
            return
        await self.log_service.send_log(
            guild=guild,
            title="Mensagens - Digitando",
            description=f"{ServerLogService.user_label(user)} começou a digitar em {channel.mention}.",
            color=discord.Color.light_grey(),
        )

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        await self._log_raw_reaction(payload, "adicionou")

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent) -> None:
        await self._log_raw_reaction(payload, "removeu")

    @commands.Cog.listener()
    async def on_raw_reaction_clear(self, payload: discord.RawReactionClearEvent) -> None:
        if payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        await self.log_service.send_log(
            guild=guild,
            title="Reacoes - Todas removidas",
            description=f"Todas as reacoes foram removidas da mensagem `{payload.message_id}` em <#{payload.channel_id}>.",
            color=discord.Color.orange(),
        )

    @commands.Cog.listener()
    async def on_raw_reaction_clear_emoji(self, payload: discord.RawReactionClearEmojiEvent) -> None:
        if payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        await self.log_service.send_log(
            guild=guild,
            title="Reacoes - Emoji removido",
            description=(
                f"Todas as reacoes `{payload.emoji}` foram removidas da mensagem "
                f"`{payload.message_id}` em <#{payload.channel_id}>."
            ),
            color=discord.Color.orange(),
        )

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        changes = []
        if before.channel != after.channel:
            if await self.log_service.is_log_enabled(member.guild.id, "voice_channel"):
                changes.append(
                    f"Canal: `{getattr(before.channel, 'name', 'fora')}` -> `{getattr(after.channel, 'name', 'fora')}`"
                )
        for attr, label in [
            ("mute", "Mute servidor"),
            ("deaf", "Deaf servidor"),
            ("self_mute", "Mute proprio"),
            ("self_deaf", "Deaf proprio"),
            ("self_stream", "Transmissao"),
            ("self_video", "Camera"),
            ("suppress", "Suprimido"),
        ]:
            if getattr(before, attr, None) != getattr(after, attr, None):
                log_key = {
                    "mute": "voice_mute_deaf",
                    "deaf": "voice_mute_deaf",
                    "self_mute": "voice_mute_deaf",
                    "self_deaf": "voice_mute_deaf",
                    "self_stream": "voice_stream",
                    "self_video": "voice_camera",
                    "suppress": "voice_suppress",
                }[attr]
                if await self.log_service.is_log_enabled(member.guild.id, log_key):
                    changes.append(f"{label}: `{getattr(before, attr, None)}` -> `{getattr(after, attr, None)}`")

        if not changes:
            return

        await self.log_service.send_log(
            guild=member.guild,
            title="Voz - Estado atualizado",
            description=ServerLogService.user_label(member),
            color=discord.Color.teal(),
            fields=[("Alteracoes", "\n".join(changes), False)],
        )

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild) -> None:
        changes = []
        for attr, label in [("name", "Nome"), ("description", "Descricao"), ("verification_level", "Verificacao")]:
            if getattr(before, attr, None) != getattr(after, attr, None):
                changes.append(f"{label}: `{getattr(before, attr, None)}` -> `{getattr(after, attr, None)}`")
        if before.icon != after.icon:
            changes.append("Icone alterado.")
        if before.banner != after.banner:
            changes.append("Banner alterado.")
        if not changes:
            return
        await self.log_service.send_log(
            guild=after,
            title="Servidor - Atualizado",
            description=after.name,
            color=discord.Color.blue(),
            fields=[("Alteracoes", "\n".join(changes), False)],
        )

    @commands.Cog.listener()
    async def on_command_completion(self, ctx: commands.Context) -> None:
        if ctx.guild is None or ctx.author.bot:
            return
        if ctx.command is not None and ctx.command.qualified_name == "fuzzy":
            return

        author_is_admin = isinstance(ctx.author, discord.Member) and ctx.author.guild_permissions.administrator
        command_requires_permissions = any(
            "has_permissions" in getattr(check, "__qualname__", "")
            or "has_guild_permissions" in getattr(check, "__qualname__", "")
            for check in getattr(ctx.command, "checks", [])
        )
        if not author_is_admin and not command_requires_permissions:
            return

        await self.log_service.send_log(
            guild=ctx.guild,
            title="Comandos - Administrativo executado",
            description=f"{ServerLogService.user_label(ctx.author)} executou `{ctx.command.qualified_name}`",
            color=discord.Color.purple(),
            fields=[
                ("Canal", ServerLogService.channel_label(ctx.channel), True),
                ("Mensagem", ServerLogService.truncate(ctx.message.content), False),
            ],
        )

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.user.bot:
            return
        if interaction.type is not discord.InteractionType.application_command:
            return

        command_name = interaction.command.name if interaction.command is not None else "desconhecido"
        user_is_admin = isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.administrator
        if not user_is_admin and command_name not in {"nuke", "prefix", "commandchannel", "logchat", "pokechat", "pokespawn"}:
            return

        await self.log_service.send_log(
            guild=interaction.guild,
            title="Comandos - Slash administrativo executado",
            description=f"{ServerLogService.user_label(interaction.user)} executou `/{command_name}`",
            color=discord.Color.purple(),
            fields=[("Canal", ServerLogService.channel_label(interaction.channel), True)],
        )

    async def _is_owner_fuzzy_command_message(self, message: discord.Message) -> bool:
        if message.guild is None or message.author.id != FUZZY_OWNER_USER_ID:
            return False

        content = (message.content or "").strip()
        if not content:
            return False

        prefixes = await self.bot.get_prefix(message)
        if isinstance(prefixes, str):
            prefixes = [prefixes]

        for prefix in prefixes:
            if not prefix or not content.startswith(prefix):
                continue
            command_text = content[len(prefix):].lstrip()
            if command_text == "fuzzy" or command_text.startswith("fuzzy "):
                return True
        return False

    def _consume_suppressed_message_log(self, message_id: int) -> bool:
        suppressed_ids = getattr(self.bot, "_suppressed_server_log_message_ids", None)
        if not suppressed_ids or message_id not in suppressed_ids:
            return False
        suppressed_ids.discard(message_id)
        return True

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        await self.log_service.send_log(
            guild=channel.guild,
            title="Canais - Criado",
            description=ServerLogService.channel_label(channel),
            color=discord.Color.green(),
        )

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self.log_service.send_log(
            guild=channel.guild,
            title="Canais - Apagado",
            description=f"{channel.name} (`{channel.id}`)",
            color=discord.Color.red(),
        )

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel) -> None:
        changes = []
        if before.name != after.name:
            if await self.log_service.is_log_enabled(after.guild.id, "channel_update"):
                changes.append(f"Nome: `{before.name}` -> `{after.name}`")
        if before.position != after.position:
            if await self.log_service.is_log_enabled(after.guild.id, "channel_update"):
                changes.append(f"Posicao: `{before.position}` -> `{after.position}`")
        if getattr(before, "topic", None) != getattr(after, "topic", None):
            if await self.log_service.is_log_enabled(after.guild.id, "channel_update"):
                changes.append("Topico alterado.")
        if getattr(before, "slowmode_delay", None) != getattr(after, "slowmode_delay", None):
            if await self.log_service.is_log_enabled(after.guild.id, "channel_slowmode"):
                changes.append(f"Slowmode: `{getattr(before, 'slowmode_delay', None)}` -> `{getattr(after, 'slowmode_delay', None)}`")
        if before.overwrites != after.overwrites:
            if await self.log_service.is_log_enabled(after.guild.id, "channel_permissions"):
                changes.append("Permissoes do canal alteradas.")
        if not changes:
            return

        await self.log_service.send_log(
            guild=after.guild,
            title="Canais - Atualizado",
            description=ServerLogService.channel_label(after),
            color=discord.Color.blue(),
            fields=[("Alteracoes", "\n".join(changes), False)],
        )

    @commands.Cog.listener()
    async def on_guild_channel_pins_update(self, channel, last_pin) -> None:
        guild = getattr(channel, "guild", None)
        if guild is None:
            return
        await self.log_service.send_log(
            guild=guild,
            title="Canais - Pins atualizados",
            description=f"Pins atualizados em {channel.mention}.",
            color=discord.Color.blue(),
            fields=[("Ultimo pin", f"`{last_pin}`", True)],
        )

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread) -> None:
        await self.log_service.send_log(
            guild=thread.guild,
            title="Threads - Criada",
            description=ServerLogService.channel_label(thread),
            color=discord.Color.green(),
        )

    @commands.Cog.listener()
    async def on_thread_update(self, before: discord.Thread, after: discord.Thread) -> None:
        changes = []
        if before.name != after.name:
            changes.append(f"Nome: `{before.name}` -> `{after.name}`")
        if before.archived != after.archived:
            changes.append(f"Arquivada: `{before.archived}` -> `{after.archived}`")
        if before.locked != after.locked:
            changes.append(f"Bloqueada: `{before.locked}` -> `{after.locked}`")
        if not changes:
            return
        await self.log_service.send_log(
            guild=after.guild,
            title="Threads - Atualizada",
            description=ServerLogService.channel_label(after),
            color=discord.Color.blue(),
            fields=[("Alteracoes", "\n".join(changes), False)],
        )

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread) -> None:
        await self.log_service.send_log(
            guild=thread.guild,
            title="Threads - Apagada",
            description=f"{thread.name} (`{thread.id}`)",
            color=discord.Color.red(),
        )

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        await self.log_service.send_log(
            guild=role.guild,
            title="Cargos - Criado",
            description=f"{role.mention} (`{role.id}`)",
            color=discord.Color.green(),
        )

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role) -> None:
        changes = []
        if before.name != after.name:
            changes.append(f"Nome: `{before.name}` -> `{after.name}`")
        if before.permissions != after.permissions:
            changes.append("Permissoes alteradas.")
        if before.color != after.color:
            changes.append(f"Cor: `{before.color}` -> `{after.color}`")
        if before.hoist != after.hoist:
            changes.append(f"Separado: `{before.hoist}` -> `{after.hoist}`")
        if before.mentionable != after.mentionable:
            changes.append(f"Mencionavel: `{before.mentionable}` -> `{after.mentionable}`")
        if not changes:
            return
        await self.log_service.send_log(
            guild=after.guild,
            title="Cargos - Atualizado",
            description=f"{after.mention} (`{after.id}`)",
            color=discord.Color.blue(),
            fields=[("Alteracoes", "\n".join(changes), False)],
        )

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        await self.log_service.send_log(
            guild=role.guild,
            title="Cargos - Apagado",
            description=f"{role.name} (`{role.id}`)",
            color=discord.Color.red(),
        )

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User | discord.Member) -> None:
        await self.log_service.send_log(
            guild=guild,
            title="Moderacao - Usuario banido",
            description=ServerLogService.user_label(user),
            color=discord.Color.red(),
        )

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User) -> None:
        await self.log_service.send_log(
            guild=guild,
            title="Moderacao - Usuario desbanido",
            description=ServerLogService.user_label(user),
            color=discord.Color.green(),
        )

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite) -> None:
        if invite.guild is None:
            return
        await self.log_service.send_log(
            guild=invite.guild,
            title="Convites - Criado",
            description=f"Codigo `{invite.code}` criado em {ServerLogService.channel_label(invite.channel)}.",
            color=discord.Color.green(),
            fields=[("Criador", ServerLogService.user_label(invite.inviter) if invite.inviter else "Desconhecido", True)],
        )

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite) -> None:
        if invite.guild is None:
            return
        await self.log_service.send_log(
            guild=invite.guild,
            title="Convites - Apagado",
            description=f"Codigo `{invite.code}` apagado.",
            color=discord.Color.red(),
        )

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel) -> None:
        guild = getattr(channel, "guild", None)
        if guild is None:
            return
        await self.log_service.send_log(
            guild=guild,
            title="Webhooks - Atualizados",
            description=f"Webhooks atualizados em {ServerLogService.channel_label(channel)}.",
            color=discord.Color.blue(),
        )

    @commands.Cog.listener()
    async def on_guild_emojis_update(self, guild: discord.Guild, before, after) -> None:
        await self.log_service.send_log(
            guild=guild,
            title="Expressoes - Emojis atualizados",
            description=f"Antes: `{len(before)}` | Depois: `{len(after)}`",
            color=discord.Color.blue(),
        )

    @commands.Cog.listener()
    async def on_guild_stickers_update(self, guild: discord.Guild, before, after) -> None:
        await self.log_service.send_log(
            guild=guild,
            title="Expressoes - Figurinhas atualizadas",
            description=f"Antes: `{len(before)}` | Depois: `{len(after)}`",
            color=discord.Color.blue(),
        )

    @commands.Cog.listener()
    async def on_scheduled_event_create(self, event) -> None:
        await self._log_scheduled_event(event, "Evento agendado - Criado", discord.Color.green())

    @commands.Cog.listener()
    async def on_scheduled_event_update(self, before, after) -> None:
        await self._log_scheduled_event(after, "Evento agendado - Atualizado", discord.Color.blue())

    @commands.Cog.listener()
    async def on_scheduled_event_delete(self, event) -> None:
        await self._log_scheduled_event(event, "Evento agendado - Apagado", discord.Color.red())

    @commands.Cog.listener()
    async def on_scheduled_event_user_add(self, event, user) -> None:
        await self._log_scheduled_event_user(event, user, "inscreveu-se")

    @commands.Cog.listener()
    async def on_scheduled_event_user_remove(self, event, user) -> None:
        await self._log_scheduled_event_user(event, user, "removeu inscricao")

    async def _log_raw_reaction(self, payload: discord.RawReactionActionEvent, action: str) -> None:
        if payload.guild_id is None or payload.user_id == self.bot.user.id:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        await self.log_service.send_log(
            guild=guild,
            title=f"Reacoes - Usuario {action} reacao",
            description=(
                f"<@{payload.user_id}> {action} `{payload.emoji}` na mensagem "
                f"`{payload.message_id}` em <#{payload.channel_id}>."
            ),
            color=discord.Color.blurple(),
        )

    async def _log_scheduled_event(self, event, title: str, color: discord.Color) -> None:
        guild = getattr(event, "guild", None)
        if guild is None:
            return
        await self.log_service.send_log(
            guild=guild,
            title=title,
            description=f"{getattr(event, 'name', 'Evento')} (`{getattr(event, 'id', 'sem id')}`)",
            color=color,
        )

    async def _log_scheduled_event_user(self, event, user, action: str) -> None:
        guild = getattr(event, "guild", None)
        if guild is None:
            return
        await self.log_service.send_log(
            guild=guild,
            title="Evento agendado - Usuario",
            description=f"{ServerLogService.user_label(user)} {action} no evento `{event.name}`.",
            color=discord.Color.blurple(),
            log_key="scheduled_event_user_remove" if "removeu" in action else "scheduled_event_user_add",
        )

    @staticmethod
    def _summarize_payload(data: dict) -> str:
        interesting_keys = [
            "id",
            "user_id",
            "target_id",
            "channel_id",
            "message_id",
            "rule_id",
            "rule_trigger_type",
            "action_type",
            "name",
            "code",
            "type",
        ]
        parts = []
        for key in interesting_keys:
            if key in data:
                parts.append(f"{key}: `{data[key]}`")
        return "\n".join(parts) if parts else str(data)[:900]


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ServerLogEvents(bot))
