# Discord Bot Base

Base estrutural de um bot para Discord em Python com arquitetura modular, carregamento de extensões, logs, configuração por `.env` e persistência inicial em SQLite.

## Arquitetura escolhida

O projeto segue a separação:

- `commands/`: entrada dos comandos e interação com o Discord
- `services/`: regras de negócio e casos de uso
- `repositories/` e `database/`: persistência e acesso a dados
- `events/`: listeners e tratamento de eventos do bot
- `config/`: ambiente, logging e parâmetros de inicialização
- `models/`: entidades e contratos simples de domínio
- `utils/`: funções auxiliares reutilizáveis

O fluxo principal fica assim:

`command -> service -> repository/database`

## Estrutura de diretórios

```text
.
|-- main.py
|-- .env.example
|-- requirements.txt
|-- README.md
`-- bot/
    |-- __init__.py
    |-- app.py
    |-- app_paths.py
    |-- commands/
    |   |-- __init__.py
    |   |-- admin/
    |   |   |-- __init__.py
    |   |   `-- nuke.py
    |   |-- music/__init__.py
    |   |-- pokemon/__init__.py
    |   |-- profile/__init__.py
    |   `-- xp/__init__.py
    |-- config/
    |   |-- __init__.py
    |   |-- logging.py
    |   `-- settings.py
    |-- core/
    |   |-- __init__.py
    |   `-- bot.py
    |-- database/
    |   |-- __init__.py
    |   |-- connection.py
    |   `-- schema.py
    |-- events/
    |   |-- __init__.py
    |   `-- core.py
    |-- models/
    |   |-- __init__.py
    |   `-- guild_settings.py
    |-- repositories/
    |   |-- __init__.py
    |   `-- guild_settings_repository.py
    |-- services/
    |   |-- __init__.py
    |   |-- admin/
    |   |   |-- __init__.py
    |   |   `-- nuke_service.py
    |   |-- music/__init__.py
    |   |-- pokemon/__init__.py
    |   |-- profile/__init__.py
    |   `-- xp/__init__.py
    `-- utils/
        |-- __init__.py
        |-- extensions.py
        `-- messages.py
```

## Responsabilidade de cada arquivo

- `main.py`: ponto de entrada da aplicação
- `bot/app.py`: orquestra inicialização, logs e ciclo de vida do bot
- `bot/app_paths.py`: centraliza caminhos base do projeto
- `bot/config/settings.py`: carrega variáveis de ambiente e expõe configurações
- `bot/config/logging.py`: configura logging para console e arquivo
- `bot/core/bot.py`: define a classe principal do bot, intents, conexão com banco e loader de extensões
- `bot/database/connection.py`: encapsula conexão SQLite com `aiosqlite`
- `bot/database/schema.py`: cria o schema inicial do banco
- `bot/repositories/guild_settings_repository.py`: exemplo de acesso a dados separado da regra de negócio
- `bot/models/guild_settings.py`: modelo simples de configuração de guild
- `bot/events/core.py`: listeners principais como `on_ready`, `on_guild_join` e tratamento global de erros
- `bot/commands/admin/nuke.py`: comando administrativo `nuke`
- `bot/services/admin/nuke_service.py`: lógica principal do reset do canal
- `bot/utils/extensions.py`: descoberta automática de comandos e eventos
- `bot/utils/messages.py`: fábrica simples de mensagens padronizadas

## Comando `nuke`

O comando `nuke` foi implementado como `hybrid_command`, então a base já fica pronta para evoluir tanto em prefix commands quanto em slash commands.

Comportamento atual:

- exige permissão de administrador no servidor
- usa o canal atual quando nenhum canal é informado
- aceita um canal de texto mencionado como alvo
- valida permissões do bot antes da operação
- clona o canal, mantém a posição e remove o canal original
- responde com mensagens claras em caso de falha

Exemplo:

```text
!nuke
!nuke #geral
```

## Instalação e execução

1. Crie e ative um ambiente virtual:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

2. Instale as dependências:

```powershell
pip install -r requirements.txt
```

3. Crie o arquivo `.env` a partir do exemplo:

```powershell
Copy-Item .env.example .env
```

4. Preencha no `.env` o token do bot:

```env
DISCORD_TOKEN=seu_token_aqui
COMMAND_PREFIX=!
LOG_LEVEL=INFO
DATABASE_URL=sqlite:///data/bot.sqlite3
ENABLE_MEMBERS_INTENT=false
ENABLE_MESSAGE_CONTENT_INTENT=false
SYNC_APP_COMMANDS=true
```

Observacao:

- com `ENABLE_MESSAGE_CONTENT_INTENT=false`, comandos com prefixo como `!nuke` nao vao ler mensagens de usuarios
- nessa configuracao, use preferencialmente o slash command `/nuke`
- se quiser usar prefix commands, ajuste `ENABLE_MESSAGE_CONTENT_INTENT=true` e ative **Message Content Intent** no Developer Portal
- `ENABLE_MEMBERS_INTENT` fica desligado por padrao porque nao e necessario para esta primeira entrega

5. Execute o bot:

```powershell
python main.py
```

## Próximos passos sugeridos

- adicionar sincronização explícita de comandos slash, se você quiser publicar esse fluxo já no início
- criar uma camada de `checks` reutilizáveis para permissões administrativas, moderação e contexto de guild
- expandir os repositórios para prefixos por servidor, perfis, XP e configurações de módulos
- adicionar testes automatizados para serviços e repositórios
- criar um container de dependências simples para injeção de serviços conforme o projeto crescer
