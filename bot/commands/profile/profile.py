from __future__ import annotations

import discord
from discord.ext import commands

from bot.models.achievement import Achievement
from bot.models.pokemon_capture import PokemonCapture
from bot.models.user_profile import UserProfile
from bot.repositories.achievement_repository import AchievementRepository
from bot.repositories.pokemon_repository import PokemonRepository
from bot.repositories.profile_repository import ProfileRepository
from bot.repositories.reputation_repository import ReputationRepository
from bot.services.achievements.achievement_service import AchievementService
from bot.services.profile.profile_service import ProfileService
from bot.services.reputation.reputation_service import ReputationService
from bot.utils.messages import error_embed


class EditProfileDescriptionModal(discord.ui.Modal, title="Editar descricao"):
    description = discord.ui.TextInput(
        label="Descricao do perfil",
        placeholder="Escreva uma descricao curta para o seu perfil",
        max_length=140,
        required=True,
    )

    def __init__(self, *, service: ProfileService, view: "ProfileView", profile: UserProfile) -> None:
        super().__init__()
        self.service = service
        self.view = view
        self.description.default = profile.description

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=error_embed("Esse botao so funciona dentro de um servidor."),
                ephemeral=True,
            )
            return

        if interaction.user.id != self.view.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Voce so pode editar o seu proprio perfil."),
                ephemeral=True,
            )
            return

        member = interaction.guild.get_member(self.view.owner_id)
        if member is None:
            member = await interaction.guild.fetch_member(self.view.owner_id)

        profile = await self.service.update_description(
            interaction.guild.id,
            self.view.owner_id,
            str(self.description),
        )
        self.view.profile = profile
        embed = build_profile_embed(
            self.service,
            member,
            profile,
            self.view.featured_pokemon,
            self.view.badges,
            self.view.reputation_score,
        )

        target_message = await self.view.resolve_message(interaction)
        if target_message is not None:
            await target_message.edit(embed=embed, view=self.view)

        await interaction.response.send_message("Descricao atualizada com sucesso.", ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(
                embed=error_embed("Nao consegui atualizar sua descricao agora."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=error_embed("Nao consegui atualizar sua descricao agora."),
            ephemeral=True,
        )


class EditProfileColorModal(discord.ui.Modal, title="Alterar cor da embed"):
    color = discord.ui.TextInput(
        label="Cor hexadecimal",
        placeholder="Exemplo: #5865F2 ou 'default'",
        max_length=16,
        required=True,
    )

    def __init__(self, *, service: ProfileService, view: "ProfileView", profile: UserProfile) -> None:
        super().__init__()
        self.service = service
        self.view = view
        self.color.default = (
            f"#{profile.embed_color:06X}" if profile.embed_color is not None else "default"
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=error_embed("Esse botao so funciona dentro de um servidor."),
                ephemeral=True,
            )
            return

        if interaction.user.id != self.view.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Voce so pode alterar a cor do seu proprio perfil."),
                ephemeral=True,
            )
            return

        member = interaction.guild.get_member(self.view.owner_id)
        if member is None:
            member = await interaction.guild.fetch_member(self.view.owner_id)

        try:
            color_value = self.service.parse_embed_color(str(self.color))
        except ValueError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return

        profile = await self.service.update_embed_color(
            interaction.guild.id,
            self.view.owner_id,
            color_value,
        )
        self.view.profile = profile
        embed = build_profile_embed(
            self.service,
            member,
            profile,
            self.view.featured_pokemon,
            self.view.badges,
            self.view.reputation_score,
        )

        target_message = await self.view.resolve_message(interaction)
        if target_message is not None:
            await target_message.edit(embed=embed, view=self.view)

        await interaction.response.send_message("Cor do perfil atualizada com sucesso.", ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(
                embed=error_embed("Nao consegui atualizar a cor do perfil agora."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=error_embed("Nao consegui atualizar a cor do perfil agora."),
            ephemeral=True,
        )


class PokemonSelect(discord.ui.Select["SelectFeaturedPokemonView"]):
    def __init__(
        self,
        captures: list[PokemonCapture],
        current_capture_id: int | None,
        *,
        page: int,
        total_pages: int,
    ) -> None:
        options = [
            discord.SelectOption(
                label="Nenhum destaque",
                value="none",
                description="Remove o Pokemon destacado do perfil.",
                default=current_capture_id is None,
            )
        ]
        for capture in captures:
            options.append(
                discord.SelectOption(
                    label=capture.pokemon_name[:100],
                    value=str(capture.id),
                    description=f"ID {capture.id}",
                    default=current_capture_id == capture.id,
                )
            )

        super().__init__(
            placeholder=f"Escolha um Pokemon para destacar (pagina {page + 1}/{total_pages})",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        select_view = self.view
        if select_view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui atualizar o destaque agora."),
                ephemeral=True,
            )
            return

        profile_view = select_view.profile_view
        if interaction.user.id != profile_view.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Voce so pode alterar o destaque do seu proprio perfil."),
                ephemeral=True,
            )
            return

        if interaction.guild is None:
            await interaction.response.send_message(
                embed=error_embed("Esse seletor so funciona dentro de um servidor."),
                ephemeral=True,
            )
            return

        selected_value = self.values[0]
        if selected_value == "none":
            selected_capture_id = None
            featured_pokemon = None
        else:
            selected_capture_id = int(selected_value)
            featured_pokemon = next(
                (capture for capture in profile_view.available_captures if capture.id == selected_capture_id),
                None,
            )
            if featured_pokemon is None:
                await interaction.response.send_message(
                    embed=error_embed("Nao encontrei esse Pokemon na sua colecao."),
                    ephemeral=True,
                )
                return

        profile = await profile_view.service.update_featured_pokemon(
            interaction.guild.id,
            profile_view.owner_id,
            selected_capture_id,
        )
        profile_view.profile = profile
        profile_view.featured_pokemon = featured_pokemon

        member = interaction.guild.get_member(profile_view.owner_id)
        if member is None:
            member = await interaction.guild.fetch_member(profile_view.owner_id)

        embed = build_profile_embed(
            profile_view.service,
            member,
            profile,
            featured_pokemon,
            profile_view.badges,
            profile_view.reputation_score,
        )
        target_message = await profile_view.resolve_message(interaction)
        if target_message is not None:
            await target_message.edit(embed=embed, view=profile_view)

        await interaction.response.send_message("Pokemon destacado atualizado com sucesso.", ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(
                embed=error_embed("Nao consegui atualizar o Pokemon destacado agora."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=error_embed("Nao consegui atualizar o Pokemon destacado agora."),
            ephemeral=True,
        )


class FeaturedPokemonPageButton(discord.ui.Button["SelectFeaturedPokemonView"]):
    def __init__(self, *, delta: int, disabled: bool) -> None:
        self.delta = delta
        super().__init__(
            label="Pagina anterior" if delta < 0 else "Proxima pagina",
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        select_view = self.view
        if select_view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui trocar a pagina agora."),
                ephemeral=True,
            )
            return

        if interaction.user.id != select_view.profile_view.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Voce so pode alterar o destaque do seu proprio perfil."),
                ephemeral=True,
            )
            return

        next_page = select_view.page + self.delta
        next_view = SelectFeaturedPokemonView(
            profile_view=select_view.profile_view,
            captures=select_view.captures,
            page=next_page,
        )
        await interaction.response.edit_message(content=next_view.message_content, view=next_view)


class SelectFeaturedPokemonView(discord.ui.View):
    PAGE_SIZE = 24

    def __init__(
        self,
        *,
        profile_view: "ProfileView",
        captures: list[PokemonCapture],
        page: int = 0,
    ) -> None:
        super().__init__(timeout=180)
        self.profile_view = profile_view
        self.captures = captures
        self.total_pages = max(1, (len(captures) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page = min(max(0, page), self.total_pages - 1)
        start = self.page * self.PAGE_SIZE
        page_captures = captures[start : start + self.PAGE_SIZE]

        self.add_item(
            PokemonSelect(
                page_captures,
                profile_view.profile.featured_pokemon_capture_id,
                page=self.page,
                total_pages=self.total_pages,
            )
        )
        if self.total_pages > 1:
            self.add_item(FeaturedPokemonPageButton(delta=-1, disabled=self.page == 0))
            self.add_item(
                FeaturedPokemonPageButton(
                    delta=1,
                    disabled=self.page >= self.total_pages - 1,
                )
            )

    @property
    def message_content(self) -> str:
        return (
            "Escolha qual Pokemon voce quer destacar no perfil "
            f"(pagina {self.page + 1}/{self.total_pages}):"
        )

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
    ) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(
                embed=error_embed("Nao consegui atualizar o Pokemon destacado agora."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=error_embed("Nao consegui atualizar o Pokemon destacado agora."),
            ephemeral=True,
        )


class EditDescriptionButton(discord.ui.Button["ProfileView"]):
    def __init__(self, *, disabled: bool) -> None:
        super().__init__(
            label="Editar descricao",
            style=discord.ButtonStyle.primary,
            emoji="✏️",
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui abrir o editor agora."),
                ephemeral=True,
            )
            return

        if interaction.user.id != view.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Voce so pode editar o seu proprio perfil."),
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            EditProfileDescriptionModal(
                service=view.service,
                view=view,
                profile=view.profile,
            )
        )


class EditColorButton(discord.ui.Button["ProfileView"]):
    def __init__(self, *, disabled: bool) -> None:
        super().__init__(
            label="Alterar cor",
            style=discord.ButtonStyle.secondary,
            emoji="🎨",
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui abrir o editor de cor agora."),
                ephemeral=True,
            )
            return

        if interaction.user.id != view.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Voce so pode alterar a cor do seu proprio perfil."),
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            EditProfileColorModal(
                service=view.service,
                view=view,
                profile=view.profile,
            )
        )


class FeaturedPokemonButton(discord.ui.Button["ProfileView"]):
    def __init__(self, *, disabled: bool) -> None:
        super().__init__(
            label="Destacar Pokemon",
            style=discord.ButtonStyle.success,
            emoji="⭐",
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui abrir o seletor de Pokemon agora."),
                ephemeral=True,
            )
            return

        if interaction.user.id != view.owner_id:
            await interaction.response.send_message(
                embed=error_embed("Voce so pode alterar o destaque do seu proprio perfil."),
                ephemeral=True,
            )
            return

        captures = await view.pokemon_repository.list_user_captures(interaction.guild.id, view.owner_id)
        if not captures:
            await interaction.response.send_message(
                embed=error_embed("Voce ainda nao capturou nenhum Pokemon para destacar."),
                ephemeral=True,
            )
            return

        view.available_captures = captures
        select_view = SelectFeaturedPokemonView(profile_view=view, captures=captures)
        await interaction.response.send_message(
            select_view.message_content,
            view=select_view,
            ephemeral=True,
        )


class ReputationButton(discord.ui.Button["ProfileView"]):
    def __init__(self, *, vote_value: int) -> None:
        self.vote_value = vote_value
        super().__init__(
            label="Like" if vote_value > 0 else "Dislike",
            style=discord.ButtonStyle.success if vote_value > 0 else discord.ButtonStyle.danger,
            emoji="👍" if vote_value > 0 else "👎",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if view is None:
            await interaction.response.send_message(
                embed=error_embed("Nao consegui registrar seu voto agora."),
                ephemeral=True,
            )
            return

        if interaction.guild is None:
            await interaction.response.send_message(
                embed=error_embed("Reputacao so funciona dentro de um servidor."),
                ephemeral=True,
            )
            return

        try:
            if self.vote_value > 0:
                score = await view.reputation_service.like(
                    interaction.guild.id,
                    view.owner_id,
                    interaction.user.id,
                )
            else:
                score = await view.reputation_service.dislike(
                    interaction.guild.id,
                    view.owner_id,
                    interaction.user.id,
                )
        except ValueError as exc:
            await interaction.response.send_message(embed=error_embed(str(exc)), ephemeral=True)
            return

        view.reputation_score = score
        member = interaction.guild.get_member(view.owner_id)
        if member is None:
            member = await interaction.guild.fetch_member(view.owner_id)

        embed = build_profile_embed(
            view.service,
            member,
            view.profile,
            view.featured_pokemon,
            view.badges,
            view.reputation_score,
        )
        target_message = await view.resolve_message(interaction)
        if target_message is not None:
            await target_message.edit(embed=embed, view=view)

        await interaction.response.send_message("Voto registrado com sucesso.", ephemeral=True)


class ProfileView(discord.ui.View):
    def __init__(
        self,
        *,
        owner_id: int,
        service: ProfileService,
        profile: UserProfile,
        pokemon_repository: PokemonRepository,
        featured_pokemon: PokemonCapture | None,
        badges: list[Achievement],
        reputation_service: ReputationService,
        reputation_score: int,
        can_edit: bool,
    ) -> None:
        super().__init__(timeout=None)
        self.owner_id = owner_id
        self.service = service
        self.profile = profile
        self.pokemon_repository = pokemon_repository
        self.featured_pokemon = featured_pokemon
        self.badges = badges
        self.reputation_service = reputation_service
        self.reputation_score = reputation_score
        self.available_captures: list[PokemonCapture] = []
        self.message: discord.Message | None = None
        self.add_item(EditDescriptionButton(disabled=not can_edit))
        self.add_item(EditColorButton(disabled=not can_edit))
        self.add_item(FeaturedPokemonButton(disabled=not can_edit))
        if not can_edit:
            self.add_item(ReputationButton(vote_value=1))
            self.add_item(ReputationButton(vote_value=-1))

    async def resolve_message(self, interaction: discord.Interaction) -> discord.Message | None:
        if self.message is not None:
            return self.message

        if interaction.message is not None:
            self.message = interaction.message
            return self.message
        return None


class ProfileCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.profile_repository = ProfileRepository(bot.database)
        self.pokemon_repository = PokemonRepository(bot.database)
        self.achievement_service = AchievementService(AchievementRepository(bot.database))
        self.reputation_service = ReputationService(ReputationRepository(bot.database))
        self.profile_service = ProfileService(self.profile_repository)

    @commands.hybrid_command(name="perfil", description="Exibe o perfil de um membro.")
    @commands.guild_only()
    async def profile(
        self,
        ctx: commands.Context,
        member: discord.Member | None = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        target_member = member or ctx.author
        if not isinstance(target_member, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o membro solicitado."))
            return

        profile = await self.profile_service.get_or_create_profile(ctx.guild.id, target_member.id)
        featured_pokemon = await self._load_featured_pokemon(ctx.guild.id, profile)
        badges = await self.achievement_service.get_user_badges(ctx.guild.id, target_member.id)
        reputation_score = await self.reputation_service.get_score(ctx.guild.id, target_member.id)
        embed = build_profile_embed(
            self.profile_service,
            target_member,
            profile,
            featured_pokemon,
            badges,
            reputation_score,
        )
        can_edit = isinstance(ctx.author, discord.Member) and ctx.author.id == target_member.id
        view = ProfileView(
            owner_id=target_member.id,
            service=self.profile_service,
            profile=profile,
            pokemon_repository=self.pokemon_repository,
            featured_pokemon=featured_pokemon,
            badges=badges,
            reputation_service=self.reputation_service,
            reputation_score=reputation_score,
            can_edit=can_edit,
        )

        sent_message = await ctx.reply(embed=embed, view=view)
        view.message = sent_message

    async def _load_featured_pokemon(
        self,
        guild_id: int,
        profile: UserProfile,
    ) -> PokemonCapture | None:
        if profile.featured_pokemon_capture_id is None:
            return None
        featured_capture = await self.pokemon_repository.get_capture(guild_id, profile.featured_pokemon_capture_id)
        if featured_capture is None or featured_capture.user_id != profile.user_id:
            await self.profile_service.update_featured_pokemon(guild_id, profile.user_id, None)
            return None
        return featured_capture


def build_profile_embed(
    service: ProfileService,
    member: discord.Member,
    profile: UserProfile,
    featured_pokemon: PokemonCapture | None,
    badges: list[Achievement],
    reputation_score: int,
) -> discord.Embed:
    progress = service.get_xp_progress(profile.total_xp)
    progress_bar = service.build_progress_bar(progress.current_xp, progress.required_xp)
    color = (
        discord.Color(profile.embed_color)
        if profile.embed_color is not None
        else (member.color if member.color.value else discord.Color.from_rgb(71, 79, 212))
    )

    embed = discord.Embed(
        title="Perfil de usuario",
        description=profile.description,
        color=color,
    )
    embed.set_author(name=member.name, icon_url=member.display_avatar.url)
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="Nome da conta", value=member.name, inline=True)
    embed.add_field(name="Nivel neste servidor", value=str(progress.level), inline=True)
    embed.add_field(name="Reputacao", value=f"`{reputation_score:+d}`", inline=True)
    embed.add_field(
        name="Conta criada há",
        value=service.format_account_age(member.created_at),
        inline=True,
    )
    embed.add_field(
        name="Tempo total em voz",
        value=service.format_duration(service.get_current_voice_session_seconds(profile)),
        inline=True,
    )
    embed.add_field(
        name="Progresso de XP",
        value=f"{progress_bar}\n`{progress.current_xp}/{progress.required_xp} XP`",
        inline=False,
    )
    embed.add_field(
        name="Conquistas",
        value=(
            "\n".join(f"{achievement.badge} {achievement.name}" for achievement in badges)
            if badges
            else "Nenhuma conquista desbloqueada ainda."
        ),
        inline=False,
    )

    if featured_pokemon is not None:
        embed.add_field(
            name="Destaque de Pokemon",
            value=f"`{featured_pokemon.id}` - {featured_pokemon.pokemon_name}",
            inline=False,
        )
        embed.set_image(url=featured_pokemon.image_url)
    else:
        embed.add_field(
            name="Destaque de Pokemon",
            value="Nenhum Pokemon destacado ainda.",
            inline=False,
        )

    embed.set_footer(text="Use os botoes abaixo para editar descricao, cor e destaque.")
    return embed


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProfileCommands(bot))
