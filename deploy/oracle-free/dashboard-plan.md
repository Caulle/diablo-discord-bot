# Plano do painel web

Este arquivo deixa o caminho preparado para o painel, sem misturar o ciclo do bot com o ciclo do dashboard.

## Recomendacao de arquitetura

- Bot Python continua em `/opt/diablo-bot`.
- Painel fica em `/opt/diablo-dashboard`.
- O painel conversa com o mesmo banco SQLite inicialmente, em modo leitura/escrita controlado.
- Quando crescer, migramos de SQLite para Postgres para evitar concorrencia entre bot e painel.

## Fluxo recomendado

1. Desenvolver o dashboard localmente em `dashboard/`.
2. Testar local.
3. Publicar para `/opt/diablo-dashboard`.
4. Rodar backend do painel como outro servico `systemd`.
5. Usar Nginx como proxy reverso se o painel precisar ficar aberto pela internet.

## Cuidados

- Nunca publicar `.env` com token do bot no frontend.
- Painel deve ter autenticação.
- Ações administrativas devem registrar log.
- Evitar escrever direto no banco sem passar por serviços/repositórios.
- Se o painel expor porta pública, liberar apenas HTTP/HTTPS na security list da Oracle.

## Proximo passo quando comecarmos

Criar:

- `deploy/oracle-free/diablo-dashboard.service`
- `deploy/oracle-free/deploy-dashboard-vm.ps1`
- `.env.dashboard.example`
- autenticação inicial de admin
