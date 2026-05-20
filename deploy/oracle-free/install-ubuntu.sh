#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-/opt/diablo-bot}"
SERVICE_NAME="${SERVICE_NAME:-diablo-bot}"
SERVICE_USER="${SERVICE_USER:-diablo-bot}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Execute com sudo: sudo bash deploy/oracle-free/install-ubuntu.sh"
  exit 1
fi

if [[ ! -f "${PROJECT_DIR}/main.py" ]]; then
  echo "Nao encontrei ${PROJECT_DIR}/main.py."
  echo "Envie o projeto para ${PROJECT_DIR} antes de rodar este script."
  exit 1
fi

echo "==> Atualizando pacotes do Ubuntu"
apt-get update
apt-get install -y \
  ffmpeg \
  git \
  openjdk-21-jre-headless \
  libsodium-dev \
  python3 \
  python3-pip \
  python3-venv \
  sqlite3 \
  build-essential

echo "==> Criando usuario de servico"
if ! id "${SERVICE_USER}" >/dev/null 2>&1; then
  useradd --system --home "${PROJECT_DIR}" --shell /usr/sbin/nologin "${SERVICE_USER}"
fi

echo "==> Ajustando permissoes"
mkdir -p "${PROJECT_DIR}/data" "${PROJECT_DIR}/logs" "${PROJECT_DIR}/backups" "${PROJECT_DIR}/secrets"
chown -R "${SERVICE_USER}:${SERVICE_USER}" "${PROJECT_DIR}"
chmod 700 "${PROJECT_DIR}/secrets"

echo "==> Garantindo swap para Lavalink em VMs pequenas"
if ! swapon --show | grep -q '^/swapfile'; then
  fallocate -l 1G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=1024
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> Criando ambiente virtual"
sudo -u "${SERVICE_USER}" "${PYTHON_BIN}" -m venv "${PROJECT_DIR}/.venv"

echo "==> Instalando dependencias Python"
sudo -u "${SERVICE_USER}" "${PROJECT_DIR}/.venv/bin/python" -m pip install --upgrade pip
sudo -u "${SERVICE_USER}" "${PROJECT_DIR}/.venv/bin/python" -m pip install -r "${PROJECT_DIR}/requirements.txt"

echo "==> Preparando .env"
if [[ ! -f "${PROJECT_DIR}/.env" ]]; then
  cp "${PROJECT_DIR}/deploy/oracle-free/.env.oracle.example" "${PROJECT_DIR}/.env"
  chown "${SERVICE_USER}:${SERVICE_USER}" "${PROJECT_DIR}/.env"
  chmod 600 "${PROJECT_DIR}/.env"
  echo "Arquivo .env criado. Edite DISCORD_TOKEN antes de iniciar o bot:"
  echo "sudo nano ${PROJECT_DIR}/.env"
fi

echo "==> Instalando servicos systemd"
cp "${PROJECT_DIR}/deploy/oracle-free/diablo-bot.service" "/etc/systemd/system/${SERVICE_NAME}.service"
if [[ -f "${PROJECT_DIR}/deploy/oracle-free/diablo-lavalink.service" ]]; then
  cp "${PROJECT_DIR}/deploy/oracle-free/diablo-lavalink.service" /etc/systemd/system/diablo-lavalink.service
fi
systemctl daemon-reload
systemctl enable "${SERVICE_NAME}.service"
if [[ ! -f "${PROJECT_DIR}/tools/lavalink/Lavalink.jar" ]]; then
  echo "Aviso: Lavalink.jar nao encontrado em ${PROJECT_DIR}/tools/lavalink; instale antes de usar musica."
fi

echo "==> Aplicando otimizacoes para VM pequena"
bash "${PROJECT_DIR}/deploy/oracle-free/optimize-vm.sh"

echo
echo "Instalacao concluida."
echo "Depois de configurar o token em ${PROJECT_DIR}/.env, inicie com:"
echo "sudo systemctl start ${SERVICE_NAME}"
echo
echo "Comandos uteis:"
echo "sudo systemctl status ${SERVICE_NAME}"
echo "sudo journalctl -u ${SERVICE_NAME} -f"
