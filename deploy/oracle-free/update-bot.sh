#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-/opt/diablo-bot}"
SERVICE_NAME="${SERVICE_NAME:-diablo-bot}"
SERVICE_USER="${SERVICE_USER:-diablo-bot}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Execute com sudo: sudo bash deploy/oracle-free/update-bot.sh"
  exit 1
fi

cd "${PROJECT_DIR}"

if [[ -d .git ]]; then
  echo "==> Atualizando codigo via Git"
  sudo -u "${SERVICE_USER}" git pull --ff-only
else
  echo "==> Pasta sem Git. Pulei git pull."
fi

echo "==> Atualizando dependencias"
sudo -u "${SERVICE_USER}" "${PROJECT_DIR}/.venv/bin/python" -m pip install -r "${PROJECT_DIR}/requirements.txt"

echo "==> Reiniciando servico"
systemctl restart "${SERVICE_NAME}"
systemctl status "${SERVICE_NAME}" --no-pager
