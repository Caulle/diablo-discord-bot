from __future__ import annotations

import discord
from discord.ext import commands

from bot.repositories.economy_repository import EconomyRepository
from bot.services.economy.economy_service import DailyRewardCooldownError, EconomyService
from bot.utils.messages import error_embed, success_embed


class EconomyCommands(commands.Cog):
    OWNER_GRANT_USER_ID = 852728578541748244

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.economy_service = EconomyService(EconomyRepository(bot.database))

    @commands.hybrid_command(name="saldo", description="Mostra o saldo economico de um usuario.")
    @commands.guild_only()
    async def balance(
        self,
        ctx: commands.Context,
        member: discord.Member | None = None,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        target_member = member or ctx.author
        if not isinstance(target_member, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o usuario solicitado."))
            return

        account = await self.economy_service.get_or_create_account(ctx.guild.id, target_member.id)
        embed = discord.Embed(
            title="Carteira",
            description=f"Saldo de {target_member.mention}",
            color=discord.Color.gold(),
        )
        embed.set_thumbnail(url=target_member.display_avatar.url)
        embed.add_field(
            name="Saldo atual",
            value=self.economy_service.format_money(account.balance),
            inline=False,
        )
        await ctx.reply(embed=embed)

    @commands.hybrid_command(name="daily", description="Resgata 100 moedas diariamente.")
    @commands.guild_only()
    async def daily(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        try:
            account = await self.economy_service.claim_daily(ctx.guild.id, ctx.author.id)
        except DailyRewardCooldownError as exc:
            await ctx.reply(embed=error_embed(f"Voce ja resgatou seu daily. Tente novamente <t:{exc.retry_at}:R>."))
            return

        embed = discord.Embed(
            title="Daily resgatado",
            description=(
                f"Voce recebeu **{self.economy_service.format_money(self.economy_service.DAILY_REWARD_AMOUNT)}**.\n"
                f"Saldo atual: `{self.economy_service.format_money(account.balance)}`"
            ),
            color=discord.Color.gold(),
        )
        await ctx.reply(embed=embed)

    @commands.hybrid_command(name="pay", description="Transfere moedas para outro usuario.")
    @commands.guild_only()
    async def pay(
        self,
        ctx: commands.Context,
        member: discord.Member,
        amount: int,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if amount <= 0:
            await ctx.reply(embed=error_embed("Informe uma quantia maior que zero."))
            return

        if member.bot:
            await ctx.reply(embed=error_embed("Nao e possivel transferir moedas para bots."))
            return

        if member.id == ctx.author.id:
            await ctx.reply(embed=error_embed("Voce nao pode transferir moedas para si mesmo."))
            return

        try:
            payer_account, _ = await self.economy_service.transfer_user_balance(
                guild_id=ctx.guild.id,
                payer_id=ctx.author.id,
                recipient_id=member.id,
                amount=amount,
                payer_name=str(ctx.author),
                recipient_name=str(member),
            )
        except ValueError as exc:
            if str(exc) == "Insufficient balance.":
                message = "Saldo insuficiente para concluir essa transferencia."
            else:
                message = "Nao consegui concluir essa transferencia com os dados informados."
            await ctx.reply(embed=error_embed(message))
            return

        await ctx.reply(
            embed=success_embed(
                f"Transferencia enviada para {member.mention}: "
                f"`{self.economy_service.format_money(amount)}`.\n"
                f"Seu saldo atual: `{self.economy_service.format_money(payer_account.balance)}`"
            )
        )

    @commands.hybrid_command(name="addmoney", description="Adiciona moedas diretamente ao saldo de um usuario.")
    @commands.guild_only()
    async def add_money(
        self,
        ctx: commands.Context,
        member: discord.Member,
        amount: int,
    ) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if ctx.author.id != self.OWNER_GRANT_USER_ID:
            await ctx.reply(embed=error_embed("Voce nao tem permissao para usar este comando."))
            return

        if amount <= 0:
            await ctx.reply(embed=error_embed("Informe uma quantia maior que zero."))
            return

        if member.bot:
            await ctx.reply(embed=error_embed("Nao e possivel adicionar moedas a bots."))
            return

        account = await self.economy_service.reward_user(
            guild_id=ctx.guild.id,
            user_id=member.id,
            amount=amount,
            source="owner_grant",
            description=f"Moedas adicionadas por {ctx.author}.",
        )

        await ctx.reply(
            embed=success_embed(
                f"Foram adicionadas `{self.economy_service.format_money(amount)}` para {member.mention}.\n"
                f"Saldo atual do usuario: `{self.economy_service.format_money(account.balance)}`"
            )
        )

    @commands.hybrid_command(name="extrato", description="Mostra as ultimas movimentacoes economicas.")
    @commands.guild_only()
    async def statement(self, ctx: commands.Context) -> None:
        if ctx.guild is None:
            await ctx.reply(embed=error_embed("Este comando so pode ser usado dentro de um servidor."))
            return

        if not isinstance(ctx.author, discord.Member):
            await ctx.reply(embed=error_embed("Nao consegui identificar o usuario solicitado."))
            return

        await self.economy_service.get_or_create_account(ctx.guild.id, ctx.author.id)
        transactions = await self.economy_service.get_recent_transactions(ctx.guild.id, ctx.author.id)

        embed = discord.Embed(
            title="Extrato economico",
            color=discord.Color.gold(),
        )
        if not transactions:
            embed.description = "Voce ainda nao possui movimentacoes economicas."
        else:
            lines = []
            for transaction in transactions:
                sign = "+" if transaction.amount > 0 else ""
                amount = self.economy_service.format_money(transaction.amount)
                balance = self.economy_service.format_money(transaction.balance_after)
                lines.append(
                    f"`{sign}{amount}` - {transaction.description}\nSaldo apos: `{balance}`"
                )
            embed.description = "\n\n".join(lines)

        await ctx.reply(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(EconomyCommands(bot))
