#!/usr/bin/env bash
set -euo pipefail

REMOTE_DASHBOARD_DIR="${REMOTE_DASHBOARD_DIR:-/opt/diablo-dashboard}"
REMOTE_BOT_DIR="${REMOTE_BOT_DIR:-/opt/diablo-bot}"
REMOTE_ZIP_PATH="${REMOTE_ZIP_PATH:-/tmp/diablo-dashboard.zip}"
REMOTE_ENV_PATH="${REMOTE_ENV_PATH:-/tmp/diablo-dashboard.env}"
SKIP_NGINX="${SKIP_NGINX:-0}"

echo '==> Garantindo usuario do dashboard'
if ! id diablo-dashboard >/dev/null 2>&1; then
  sudo useradd --system --home "${REMOTE_DASHBOARD_DIR}" --shell /usr/sbin/nologin diablo-dashboard
fi

echo '==> Criando diretorios'
sudo mkdir -p "${REMOTE_DASHBOARD_DIR}" "${REMOTE_DASHBOARD_DIR}/logs" "${REMOTE_DASHBOARD_DIR}/data"
sudo chown -R ubuntu:ubuntu "${REMOTE_DASHBOARD_DIR}"

echo '==> Atualizando arquivos do dashboard'
sudo rm -rf "${REMOTE_DASHBOARD_DIR}/backend" "${REMOTE_DASHBOARD_DIR}/frontend"
if ! sudo unzip -oq "${REMOTE_ZIP_PATH}" -d "${REMOTE_DASHBOARD_DIR}"; then
  if [ ! -d "${REMOTE_DASHBOARD_DIR}/backend" ] || [ ! -d "${REMOTE_DASHBOARD_DIR}/frontend" ]; then
    echo 'Falha ao extrair pacote do dashboard.'
    exit 1
  fi
  echo 'Aviso do unzip ignorado porque backend e frontend foram extraidos.'
fi
sudo mv "${REMOTE_ENV_PATH}" "${REMOTE_DASHBOARD_DIR}/.env"
sudo chmod 600 "${REMOTE_DASHBOARD_DIR}/.env"

echo '==> Preparando venv'
if [ ! -x "${REMOTE_DASHBOARD_DIR}/.venv/bin/python" ]; then
  python3 -m venv "${REMOTE_DASHBOARD_DIR}/.venv"
fi
"${REMOTE_DASHBOARD_DIR}/.venv/bin/python" -m pip install --upgrade pip
"${REMOTE_DASHBOARD_DIR}/.venv/bin/python" -m pip install -r "${REMOTE_DASHBOARD_DIR}/backend/requirements.txt"

echo '==> Ajustando permissoes de banco compartilhado'
if getent group diablo-bot >/dev/null 2>&1; then
  sudo usermod -aG diablo-bot diablo-dashboard
  sudo chown -R diablo-bot:diablo-bot "${REMOTE_BOT_DIR}/data"
  sudo chmod 770 "${REMOTE_BOT_DIR}/data"
  if [ -f "${REMOTE_BOT_DIR}/data/bot.sqlite3" ]; then sudo chmod 660 "${REMOTE_BOT_DIR}/data/bot.sqlite3"; fi
  if [ -f "${REMOTE_BOT_DIR}/data/bot.sqlite3-wal" ]; then sudo chmod 660 "${REMOTE_BOT_DIR}/data/bot.sqlite3-wal"; fi
  if [ -f "${REMOTE_BOT_DIR}/data/bot.sqlite3-shm" ]; then sudo chmod 660 "${REMOTE_BOT_DIR}/data/bot.sqlite3-shm"; fi
fi

echo '==> Criando servico systemd'
sudo tee /etc/systemd/system/diablo-dashboard.service >/dev/null <<'SERVICE'
[Unit]
Description=Diablo Dashboard
After=network-online.target diablo-bot.service
Wants=network-online.target

[Service]
Type=simple
User=diablo-dashboard
Group=diablo-dashboard
WorkingDirectory=/opt/diablo-dashboard/backend
Environment=PYTHONUNBUFFERED=1
EnvironmentFile=/opt/diablo-dashboard/.env
ExecStart=/opt/diablo-dashboard/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=10
MemoryMax=160M

[Install]
WantedBy=multi-user.target
SERVICE

echo '==> Ajustando dono final'
sudo chown -R diablo-dashboard:diablo-dashboard "${REMOTE_DASHBOARD_DIR}"
if [ -d "${REMOTE_DASHBOARD_DIR}/backend/app/static" ]; then
  sudo find "${REMOTE_DASHBOARD_DIR}/backend/app/static" -type d -exec chmod 755 {} \;
  sudo find "${REMOTE_DASHBOARD_DIR}/backend/app/static" -type f -exec chmod 644 {} \;
fi

echo '==> Validando backend'
sudo -u diablo-dashboard "${REMOTE_DASHBOARD_DIR}/.venv/bin/python" -m compileall "${REMOTE_DASHBOARD_DIR}/backend/app"

echo '==> Subindo servico'
sudo systemctl daemon-reload
sudo systemctl enable diablo-dashboard
sudo systemctl restart diablo-dashboard
sleep 5
sudo systemctl status diablo-dashboard --no-pager --lines=30

if [ "${SKIP_NGINX}" != "1" ]; then
  echo '==> Instalando/configurando Nginx'
  sudo apt-get update
  sudo apt-get install -y nginx
  sudo tee /etc/nginx/sites-available/diablo-dashboard >/dev/null <<'NGINX'
server {
    listen 80 default_server;
    server_name _;
    access_log /var/log/nginx/diablo-dashboard.access.log combined;
    error_log /var/log/nginx/diablo-dashboard.error.log warn;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
NGINX
  sudo rm -f /etc/nginx/sites-enabled/default
  sudo ln -sf /etc/nginx/sites-available/diablo-dashboard /etc/nginx/sites-enabled/diablo-dashboard
  sudo nginx -t
  sudo systemctl reload nginx

  echo '==> Liberando firewall local na porta 80'
  sudo iptables -C INPUT -p tcp -m state --state NEW -m tcp --dport 80 -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 5 -p tcp -m state --state NEW -m tcp --dport 80 -j ACCEPT
  if ! command -v netfilter-persistent >/dev/null 2>&1; then
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent
  fi
  sudo netfilter-persistent save
  sudo systemctl enable netfilter-persistent >/dev/null 2>&1 || true
fi

echo '==> Health local'
curl -fsS http://127.0.0.1:8000/health
