from __future__ import annotations

from dataclasses import dataclass

import discord
from discord.ext import commands

from bot.models.guild_settings import GuildSettings
from bot.services.music.playback_service import BotNotConnectedError, MusicPlaybackService, NothingPlayingError
from bot.utils.messages import error_embed, success_embed


@dataclass(frozen=True, slots=True)
class QueueEntryOption:
    queue_index: int
    track_label: str
    requester_id: int
    requester_name: str


def has_queue_management_permission(member: discord.Member, guild_settings: GuildSettings | None) -> bool:
    if member.guild_permissions.administrator:
        return True
    if guild_settings is None or guild_settings.dj_role_id is None:
        return False
    return any(role.id == guild_settings.dj_role_id for role in member.roles)


async def build_manageable_options(
    bot: commands.Bot,
    guild: discord.Guild,
    member: discord.Member,
) -> list[QueueEntryOption]:
    settings = await bot.guild_settings_repository.get_guild_settings(guild.id)
    current_track, queued_tracks = bot.music_playback_service.get_queue_snapshot(guild.id)
    del current_track
    if not has_queue_management_permission(member, settings):
        return []

    options: list[QueueEntryOption] = []
    for queue_index, track in enumerate(queued_tracks):
        options.append(
            QueueEntryOption(
                queue_index=queue_index,
                track_label=track.display_title,
                requester_id=track.requested_by_id,
                requester_name=track.requested_by_name,
            )
        )
    return options


class QueueManageView(discord.ui.View):
    def __init__(self, *, bot: commands.Bot, guild_id: int) -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.guild_id = guild_id

    @discord.ui.button(label="Remover Faixas", style=discord.ButtonStyle.danger)
    async def remove_tracks(  # type: ignore[override]
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        guild = interaction.guild
        user = interaction.user
        if guild is None or not isinstance(user, discord.Member):
            await interaction.response.send_message(
                embed=error_embed("Nao consegui identificar o servidor ou usuario para editar a fila."),
                ephemeral=True,
            )
            return

        options = await build_manageable_options(self.bot, guild, user)
        if not options:
            await interaction.response.send_message(
                embed=error_embed("Voce nao tem faixas disponiveis para remover na fila atual."),
                ephemeral=True,
            )
            return

        view = QueueRemoveSelectView(bot=self.bot, guild_id=self.guild_id, options=options)
        await interaction.response.send_message(
            embed=success_embed("Selecione as faixas que deseja remover da fila."),
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(label="Mover", style=discord.ButtonStyle.primary)
    async def move_tracks(  # type: ignore[override]
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        guild = interaction.guild
        user = interaction.user
        if guild is None or not isinstance(user, discord.Member):
            await interaction.response.send_message(
                embed=error_embed("Nao consegui identificar o servidor ou usuario para editar a fila."),
                ephemeral=True,
            )
            return

        options = await build_manageable_options(self.bot, guild, user)
        if not options:
            await interaction.response.send_message(
                embed=error_embed("Voce nao tem faixas disponiveis para mover na fila atual."),
                ephemeral=True,
            )
            return

        view = QueueMoveSourceSelectView(bot=self.bot, guild_id=self.guild_id, options=options)
        await interaction.response.send_message(
            embed=success_embed("Primeiro selecione a faixa que deseja mover."),
            view=view,
            ephemeral=True,
        )


class QueueRemoveSelect(discord.ui.Select):
    def __init__(self, *, bot: commands.Bot, guild_id: int, options: list[QueueEntryOption]) -> None:
        self.bot = bot
        self.guild_id = guild_id
        select_options = [
            discord.SelectOption(
                label=_truncate_label(option.track_label),
                description=f"Solicitado por {option.requester_name}",
                value=str(option.queue_index),
            )
            for option in options[:25]
        ]
        super().__init__(
            placeholder="Escolha as faixas para remover",
            min_values=1,
            max_values=min(len(select_options), 25),
            options=select_options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        user = interaction.user
        if guild is None or not isinstance(user, discord.Member):
            await interaction.response.send_message(
                embed=error_embed("Nao consegui identificar o servidor ou usuario para editar a fila."),
                ephemeral=True,
            )
            return

        options = await build_manageable_options(self.bot, guild, user)
        allowed_indexes = {option.queue_index for option in options}
        indexes = [int(value) for value in self.values if int(value) in allowed_indexes]
        if not indexes:
            await interaction.response.send_message(
                embed=error_embed("Voce nao pode mais remover essas faixas da fila atual."),
                ephemeral=True,
            )
            return

        try:
            removed_tracks = await self.bot.music_playback_service.remove_queued_tracks(guild, indexes)
        except BotNotConnectedError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return

        if not removed_tracks:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui remover essas faixas da fila."),
                ephemeral=True,
            )
            return

        lines = "\n".join(f"- {track.display_title}" for track in removed_tracks[:10])
        if len(removed_tracks) > 10:
            lines += f"\n- ... e mais {len(removed_tracks) - 10} faixa(s)"
        await interaction.response.send_message(
            embed=success_embed(f"Faixas removidas da fila:\n{lines}"),
            ephemeral=True,
        )
class QueueRemoveSelectView(discord.ui.View):
    def __init__(self, *, bot: commands.Bot, guild_id: int, options: list[QueueEntryOption]) -> None:
        super().__init__(timeout=180)
        self.add_item(QueueRemoveSelect(bot=bot, guild_id=guild_id, options=options))


class QueueMoveSourceSelectView(discord.ui.View):
    def __init__(self, *, bot: commands.Bot, guild_id: int, options: list[QueueEntryOption]) -> None:
        super().__init__(timeout=180)
        self.add_item(QueueMoveSourceSelect(bot=bot, guild_id=guild_id, options=options))


class QueueMoveSourceSelect(discord.ui.Select):
    def __init__(self, *, bot: commands.Bot, guild_id: int, options: list[QueueEntryOption]) -> None:
        self.bot = bot
        self.guild_id = guild_id
        self.options_map = {option.queue_index: option for option in options}
        select_options = [
            discord.SelectOption(
                label=_truncate_label(option.track_label),
                description=f"Solicitado por {option.requester_name}",
                value=str(option.queue_index),
            )
            for option in options[:25]
        ]
        super().__init__(
            placeholder="Escolha a faixa que deseja mover",
            min_values=1,
            max_values=1,
            options=select_options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        user = interaction.user
        if guild is None or not isinstance(user, discord.Member):
            await interaction.response.send_message(
                embed=error_embed("Nao consegui identificar o servidor ou usuario para editar a fila."),
                ephemeral=True,
            )
            return

        options = await build_manageable_options(self.bot, guild, user)
        allowed_indexes = {option.queue_index for option in options}
        selected_source_index = int(self.values[0])
        if selected_source_index not in allowed_indexes:
            await interaction.response.send_message(
                embed=error_embed("Voce nao pode mais mover essa faixa na fila atual."),
                ephemeral=True,
            )
            return

        selected_option = self.options_map.get(selected_source_index)
        target_view = QueueMoveTargetSelectView(
            bot=self.bot,
            guild_id=self.guild_id,
            selected_source_index=selected_source_index,
            selected_track_label=selected_option.track_label if selected_option else "Faixa selecionada",
            queue_size=len(options),
        )
        await interaction.response.edit_message(
            embed=success_embed("Agora selecione a posicao desejada para essa faixa."),
            view=target_view,
        )


class QueueMoveTargetSelectView(discord.ui.View):
    def __init__(
        self,
        *,
        bot: commands.Bot,
        guild_id: int,
        selected_source_index: int,
        selected_track_label: str,
        queue_size: int,
    ) -> None:
        super().__init__(timeout=180)
        self.add_item(
            QueueMoveTargetSelect(
                bot=bot,
                guild_id=guild_id,
                selected_source_index=selected_source_index,
                selected_track_label=selected_track_label,
                queue_size=queue_size,
            )
        )


class QueueMoveTargetSelect(discord.ui.Select):
    def __init__(
        self,
        *,
        bot: commands.Bot,
        guild_id: int,
        selected_source_index: int,
        selected_track_label: str,
        queue_size: int,
    ) -> None:
        self.bot = bot
        self.guild_id = guild_id
        self.selected_source_index = selected_source_index
        self.selected_track_label = selected_track_label
        select_options = [
            discord.SelectOption(
                label=f"Posicao {position}",
                description="Ficara como a proxima da fila" if position == 1 else f"Vai para a posicao {position}",
                value=str(position - 1),
            )
            for position in range(1, min(queue_size, 25) + 1)
        ]
        super().__init__(
            placeholder="Escolha a nova posicao da faixa",
            min_values=1,
            max_values=1,
            options=select_options,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        user = interaction.user
        if guild is None or not isinstance(user, discord.Member):
            await interaction.response.send_message(
                embed=error_embed("Nao consegui identificar o servidor ou usuario para editar a fila."),
                ephemeral=True,
            )
            return

        options = await build_manageable_options(self.bot, guild, user)
        allowed_indexes = {option.queue_index for option in options}
        if self.selected_source_index not in allowed_indexes:
            await interaction.response.send_message(
                embed=error_embed("Voce nao pode mais mover essa faixa na fila atual."),
                ephemeral=True,
            )
            return

        target_index = int(self.values[0])
        try:
            moved_track = await self.bot.music_playback_service.move_queued_track(
                guild,
                self.selected_source_index,
                target_index,
            )
        except (BotNotConnectedError, NothingPlayingError) as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return

        await interaction.response.edit_message(
            embed=success_embed(
                f"A faixa **{moved_track.display_title}** agora esta na posicao **{target_index + 1}** da fila."
            ),
            view=None,
        )


def _truncate_label(value: str, limit: int = 100) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


async def setup(bot: commands.Bot) -> None:
    del bot
