from __future__ import annotations

import discord
from discord.ext import commands


class HelpCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.hybrid_command(name="help", description="Mostra a lista de comandos do bot por modulo.")
    @commands.guild_only()
    async def help_command(self, ctx: commands.Context) -> None:
        prefix = await self._resolve_prefix(ctx)
        embed = discord.Embed(
            title="Central de ajuda",
            description=(
                "Comandos disponiveis organizados por modulo.\n"
                f"Prefixo atual deste servidor: `{prefix}`\n"
                "Todos os comandos abaixo tambem podem ser usados como slash commands quando disponiveis."
            ),
            color=discord.Color.blurple(),
        )

        for module in self._build_modules(prefix):
            embed.add_field(
                name=module["name"],
                value="\n".join(module["commands"]),
                inline=False,
            )

        embed.set_footer(text=f"Exemplo: {prefix}perfil")
        await ctx.reply(embed=embed)

    async def _resolve_prefix(self, ctx: commands.Context) -> str:
        if ctx.guild is None:
            return self.bot.settings.command_prefix

        guild_settings = await self.bot.guild_settings_repository.get_guild_settings(ctx.guild.id)
        if guild_settings is None:
            return self.bot.settings.command_prefix
        return guild_settings.prefix

    @staticmethod
    def _build_modules(prefix: str) -> list[dict[str, list[str] | str]]:
        return [
            {
                "name": "Administracao",
                "commands": [
                    f"`{prefix}nuke [#canal]` - recria um canal de texto ou voz para limpar/resetar o canal.",
                    (
                        f"`{prefix}clear [@usuario] <quantidade>` - quem tem Gerenciar mensagens pode limpar "
                        "o chat ou filtrar por usuario; usuarios comuns apagam apenas as proprias mensagens."
                    ),
                    f"`{prefix}prefix <novo_prefixo>` - altera o prefixo apenas deste servidor.",
                    (
                        f"`{prefix}commandchannel [#canal]` "
                        "- restringe comandos a um canal, ou remove a restricao se usado sem canal."
                    ),
                    (
                        f"`{prefix}logchat [#canal]` "
                        "- define o canal de logs gerais, ou remove se usado sem canal."
                    ),
                    (
                        f"`{prefix}autorole [@cargo]` "
                        "- define o cargo automatico para novos membros, ou remove se usado sem cargo."
                    ),
                ],
            },
            {
                "name": "Perfil e XP",
                "commands": [
                    f"`{prefix}perfil [@usuario]` - mostra perfil global, foto, descricao, nivel do servidor e Pokemon em destaque.",
                    "XP por mensagem: concedido a cada 5 minutos por usuario.",
                    "XP por voz: concedido a cada 10 minutos conectado em canal de voz.",
                    "No perfil, use os botoes para editar descricao, cor, Pokemon destacado e reputacao.",
                    "Conquistas aparecem como badges no perfil.",
                ],
            },
            {
                "name": "Musica",
                "commands": [
                    f"`{prefix}join [canal]` - entra no seu canal de voz ou no canal informado.",
                    f"`{prefix}play <link ou busca>` - toca YouTube, Spotify resolvido por busca, ou audio anexado.",
                    f"`{prefix}queue` - mostra a faixa atual e a fila de reproducao.",
                    f"`{prefix}skip` - pula a faixa atual.",
                    f"`{prefix}pause` - pausa a reproducao atual.",
                    f"`{prefix}resume` - retoma a reproducao pausada.",
                    f"`{prefix}stop` - para a reproducao e limpa a fila.",
                    f"`{prefix}leave` - desconecta o bot da call e limpa a fila.",
                ],
            },
            {
                "name": "Pokemon",
                "commands": [
                    f"`{prefix}pokechat [#canal]` - define o canal onde Pokemons podem aparecer.",
                    f"`{prefix}pokespawn` - forca um spawn de teste no pokechat configurado.",
                    f"`{prefix}pokestatus` - mostra chance atual, cooldown e spawn ativo.",
                    f"`{prefix}pokemons [@usuario]` - lista a colecao global de Pokemons capturados por um usuario.",
                    f"`{prefix}pokeloja` - compra itens de batalha e TMs aprendiveis por Pokemon.",
                    f"`{prefix}pokecarteira` - mostra seu saldo de Pokecoin e dust especifico por Pokemon.",
                    f"`{prefix}pokevender <id_captura>` - vende uma captura por Pokecoin para usar na Pokeloja.",
                    f"`{prefix}pokedesfazer <id_captura>` - desfaz uma captura para gerar dust especifico.",
                    f"`{prefix}pokedustvender <pokemon> [quantidade]` - vende dust especifico por Pokecoins.",
                    f"`{prefix}pokeconverter <pokecoins>` - converte 2 Pokecoins em 1 moeda normal.",
                    f"`{prefix}shinytransform <id_captura>` - usa dust especifico para transformar uma captura em shiny.",
                    f"`{prefix}batalha @usuario [1|2]` - cria uma arena privada para batalha Pokemon 1v1 ou 2v2.",
                    (
                        f"`{prefix}poketrade @usuario <seu_id> <id_desejado>` "
                        "- oferece uma troca de Pokemon."
                    ),
                ],
            },
            {
                "name": "Economia",
                "commands": [
                    f"`{prefix}saldo [@usuario]` - mostra a carteira e o saldo economico.",
                    f"`{prefix}daily` - resgata 100 moedas uma vez por dia.",
                    f"`{prefix}pay @usuario <quantia>` - transfere moedas para outro usuario.",
                    f"`{prefix}extrato` - mostra as ultimas movimentacoes da sua carteira.",
                ],
            },
            {
                "name": "Mini-games",
                "commands": [
                    f"`{prefix}minigames` - lista os mini-games disponiveis e os proximos jogos.",
                    f"`{prefix}pescar` - joga a pescaria e mostra status, peixes disponiveis e botoes de melhoria.",
                    f"`{prefix}corrida <cavalo> <quantia>` - aposta em uma corrida de cavalos.",
                    (
                        f"`{prefix}betdemoniaca <valor>` "
                        "- aposta em um palpite esportivo ficticio e gira uma roleta de ganho ou perda."
                    ),
                    f"`{prefix}flappy` - abre o Flappy Demon no navegador; ganha 1 moeda por obstaculo ultrapassado.",
                ],
            },
            {
                "name": "Caca ao Tesouro",
                "commands": [
                    f"`{prefix}aventura` - abre a Cidade dos Aventureiros.",
                    f"`{prefix}aventura iniciar` - lista aventuras solo do proximo nivel e permite levar ate 3 itens.",
                    f"`{prefix}aventura party` - abre uma party cooperativa com 4 espacos.",
                    f"`{prefix}aventura entrar <codigo>` - entra em uma party cooperativa aberta.",
                    f"`{prefix}aventura comecar <codigo>` - inicia a party cooperativa criada por voce.",
                    f"`{prefix}aventura perfil` - mostra nivel, XP, sanidade, atributos, classe e guilda do RPG.",
                    f"`{prefix}aventura inventario` - lista equipamentos e itens persistentes do RPG.",
                    f"`{prefix}aventura classe` - escolhe classe no nivel 10 e troca a partir do nivel 30.",
                    f"`{prefix}aventura guilda` - escolhe guilda do RPG a partir do nivel 20.",
                    f"`{prefix}aventura mercado` - compra ou vende itens no mercado usando a moeda principal do bot.",
                ],
            },
            {
                "name": "Temporadas",
                "commands": [
                    f"`{prefix}rank [nivel|call|mensagens|economia]` - mostra o ranking mensal atual.",
                    "Na virada do mes, o bot entrega cargos automaticos aos top players do mes anterior.",
                ],
            },
            {
                "name": "Ajuda",
                "commands": [
                    f"`{prefix}help` - mostra esta central de ajuda.",
                ],
            },
        ]


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(HelpCommands(bot))
