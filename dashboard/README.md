# Discord Bot Dashboard

Painel administrativo para o bot Discord, iniciado pela Sprint 1 do planejamento.

## Estrutura

```text
dashboard/
  backend/   API FastAPI
  frontend/  Interface React + Vite + TypeScript
```

## Backend

```powershell
cd dashboard/backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

A API sobe em `http://localhost:8000`.

Testes rapidos:

```powershell
cd dashboard/backend
.\.venv\Scripts\python.exe -m unittest discover
```

Logs internos do painel:

```text
D:\Projetos JAVA\New project\dashboard\logs\dashboard.log
```

O arquivo registra eventos de OAuth, sessao e guilds sem gravar tokens, code OAuth,
Client Secret ou cookies.

Endpoints iniciais:

- `GET /health`
- `GET /docs`
- `GET /auth/config`
- `GET /auth/discord/login`
- `GET /auth/discord/callback`
- `GET /auth/me`
- `POST /auth/logout`
- `GET /guilds`
- `GET /guilds/{guild_id}`
- `GET /guilds/{guild_id}/settings`
- `PATCH /guilds/{guild_id}/settings`
- `GET /guilds/{guild_id}/resources`

### OAuth2 Discord

Copie `dashboard/backend/.env.example` para `dashboard/backend/.env` e preencha:

```env
DISCORD_CLIENT_ID=""
DISCORD_CLIENT_SECRET=""
DISCORD_REDIRECT_URI="http://localhost:8000/auth/discord/callback"
DISCORD_BOT_TOKEN=""
SESSION_SECRET="troque-por-um-valor-longo-e-aleatorio"
```

Se `DISCORD_BOT_TOKEN` ficar vazio, o dashboard usa automaticamente o `DISCORD_TOKEN`
do `.env` raiz do bot em `D:\Projetos JAVA\New project\.env`. O token continua sendo usado
somente no backend; ele nao e enviado para o frontend.

O endpoint `GET /auth/config` retorna apenas flags booleanas sobre o que esta configurado.
Ele nunca retorna o token, segredo OAuth ou qualquer credencial.

No Discord Developer Portal, cadastre o redirect exatamente como:

```text
http://localhost:8000/auth/discord/callback
```

O login por conta Discord so fica ativo quando `DISCORD_CLIENT_SECRET` estiver
preenchido. Esse valor fica em Discord Developer Portal > OAuth2 > General >
Client Secret. O token do bot nao substitui o Client Secret.

## Frontend

```powershell
cd dashboard/frontend
npm install
Copy-Item .env.example .env
npm run dev
```

A interface sobe em `http://localhost:5173`.

## Sprint 1

- Backend FastAPI criado.
- Frontend React/Vite criado.
- CORS configurado.
- Tela inicial consulta `GET /health`.

## Sprint 2

- Rotas OAuth2 do Discord criadas.
- Sessao assinada no backend configurada.
- Frontend consulta `/auth/config` e `/auth/me`.
- Tela inicial mostra login, logout e estado de sessao.
- Sem credenciais Discord, o login fica indisponivel de forma controlada.

## Sprint 3

- Endpoint `GET /guilds` criado.
- Endpoint `GET /guilds/{guild_id}` criado.
- Permissoes `Manage Guild` e `Administrator` filtradas no backend.
- Lista cruza guilds do usuario com guilds onde o bot esta presente.
- Frontend mostra servidores administraveis apos login.
- Frontend permite selecionar um servidor validado para preparar a tela de configuracoes.
- Sem login, endpoints retornam `401` e a UI permanece em estado bloqueado.

## Sprint 4

- Dashboard le e grava a tabela `guild_settings` usada pelo bot.
- Endpoint `GET /guilds/{guild_id}/settings` criado.
- Endpoint `PATCH /guilds/{guild_id}/settings` criado.
- Endpoint `GET /guilds/{guild_id}/resources` criado para canais e cargos.
- Frontend permite editar prefixo, canal de comandos, canal de logs e autorole.

## Sprint 5

- Dashboard le e grava `pokemon_guild_settings`.
- Aba Geral permite configurar canal de spawn, intervalo de verificacao, chance base,
  incremento por ciclo sem spawn, intervalo minimo entre spawns e janela de captura.
- Aba Logs permite ligar/desligar eventos especificos por categoria em
  `guild_log_event_settings`.
- Botao `Adicionar bot` foi adicionado ao painel.
- Deploy do dashboard para Oracle Cloud foi separado do deploy do bot.
- Sessao OAuth do painel passou a persistir em SQLite proprio do dashboard.

## Sprint 6

- Reconstrucao do escopo com base no bot real, banco e dashboard.
- Painel expande configuracoes de automacao/operacao ja existentes no bot.
- Cargo de DJ (`dj_role_id`) passa a ser exibido e alterado pelo dashboard.

## Proximas Sprints

- Sprint 7: auditoria de alteracoes administrativas feitas no painel.
- Sprint 8: validacao fina de hierarquia/permissoes para cargos configurados.
- Sprint 9: status operacional por modulo, mostrando configuracoes ativas e riscos.
- Sprint 10: boas-vindas por servidor quando o bot tiver tabela/evento correspondente.
