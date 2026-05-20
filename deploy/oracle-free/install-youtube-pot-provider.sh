#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-/opt/diablo-bot}"
SERVICE_USER="${SERVICE_USER:-diablo-bot}"
PROVIDER_DIR="${PROVIDER_DIR:-/opt/diablo-bot/bgutil-ytdlp-pot-provider}"
PROVIDER_VERSION="${PROVIDER_VERSION:-1.3.1}"
DENO_BIN="${DENO_BIN:-/usr/local/bin/deno}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Execute com sudo: sudo bash deploy/oracle-free/install-youtube-pot-provider.sh"
  exit 1
fi

echo "==> Instalando dependencias do sistema"
apt-get update
apt-get install -y curl git unzip

if [[ ! -x "${DENO_BIN}" ]]; then
  echo "==> Instalando Deno"
  tmp_home="$(mktemp -d)"
  DENO_INSTALL="${tmp_home}/deno" sh -c 'curl -fsSL https://deno.land/install.sh | sh'
  install -m 0755 "${tmp_home}/deno/bin/deno" "${DENO_BIN}"
  rm -rf "${tmp_home}"
fi

echo "==> Deno instalado em $(${DENO_BIN} --version | head -1)"

echo "==> Instalando plugin Python do PO Token Provider"
sudo -u "${SERVICE_USER}" "${PROJECT_DIR}/.venv/bin/python" -m pip install -U \
  yt-dlp==2026.3.17 \
  bgutil-ytdlp-pot-provider=="${PROVIDER_VERSION}"

echo "==> Baixando provider bgutil ${PROVIDER_VERSION}"
rm -rf "${PROVIDER_DIR}"
git clone --single-branch --branch "${PROVIDER_VERSION}" \
  https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git \
  "${PROVIDER_DIR}"

chown -R "${SERVICE_USER}:${SERVICE_USER}" "${PROVIDER_DIR}"

echo "==> Instalando dependencias do provider com Deno"
cd "${PROVIDER_DIR}/server"
sudo -u "${SERVICE_USER}" "${DENO_BIN}" install --allow-scripts=npm:canvas --frozen

echo "==> Criando servico systemd do PO Token Provider"
cat >/etc/systemd/system/diablo-youtube-pot.service <<EOF
[Unit]
Description=Diablo YouTube PO Token Provider
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${SERVICE_USER}
Group=${SERVICE_USER}
WorkingDirectory=${PROVIDER_DIR}/server/node_modules
ExecStart=${DENO_BIN} run --allow-env --allow-net --allow-ffi=. --allow-read=. ../src/main.ts --port 4416
Restart=always
RestartSec=10
MemoryMax=384M

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl restart diablo-youtube-pot

sleep 5
systemctl status diablo-youtube-pot --no-pager --lines=20
systemctl disable --now diablo-youtube-pot

echo "PO Token Provider instalado."
