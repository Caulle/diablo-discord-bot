#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-/opt/diablo-bot}"
HELPER_PATH="${HELPER_PATH:-/usr/local/sbin/diablo-music-backend}"
DB_MAINTENANCE_PATH="${DB_MAINTENANCE_PATH:-/usr/local/sbin/diablo-db-maintenance}"

echo "==> Installing restricted music backend helper"
install -o root -g root -m 0755 "${PROJECT_DIR}/deploy/oracle-free/diablo-music-backend" "${HELPER_PATH}"
cat >/etc/sudoers.d/diablo-music-backend <<EOF
diablo-bot ALL=(root) NOPASSWD: ${HELPER_PATH} start
diablo-bot ALL=(root) NOPASSWD: ${HELPER_PATH} stop
diablo-bot ALL=(root) NOPASSWD: ${HELPER_PATH} status
EOF
chmod 0440 /etc/sudoers.d/diablo-music-backend
visudo -cf /etc/sudoers.d/diablo-music-backend >/dev/null

echo "==> Installing database maintenance timer"
install -o root -g root -m 0755 "${PROJECT_DIR}/deploy/oracle-free/db-maintenance.sh" "${DB_MAINTENANCE_PATH}"
install -o root -g root -m 0644 "${PROJECT_DIR}/deploy/oracle-free/diablo-db-maintenance.service" /etc/systemd/system/diablo-db-maintenance.service
install -o root -g root -m 0644 "${PROJECT_DIR}/deploy/oracle-free/diablo-db-maintenance.timer" /etc/systemd/system/diablo-db-maintenance.timer

echo "==> Applying systemd resource limits"
mkdir -p \
  /etc/systemd/system/diablo-bot.service.d \
  /etc/systemd/system/diablo-dashboard.service.d \
  /etc/systemd/system/diablo-lavalink.service.d \
  /etc/systemd/system/diablo-youtube-pot.service.d

cat >/etc/systemd/system/diablo-bot.service.d/limits.conf <<'EOF'
[Service]
MemoryMax=220M
EOF

cat >/etc/systemd/system/diablo-dashboard.service.d/limits.conf <<'EOF'
[Service]
MemoryMax=160M
EOF

cat >/etc/systemd/system/diablo-lavalink.service.d/limits.conf <<'EOF'
[Service]
MemoryMax=420M
EOF

cat >/etc/systemd/system/diablo-youtube-pot.service.d/limits.conf <<'EOF'
[Service]
MemoryMax=384M
EOF

echo "==> Limiting journald disk usage"
mkdir -p /etc/systemd/journald.conf.d
cat >/etc/systemd/journald.conf.d/99-diablo-limits.conf <<'EOF'
[Journal]
SystemMaxUse=100M
RuntimeMaxUse=50M
MaxRetentionSec=14day
EOF

echo "==> Applying lightweight VM sysctl settings"
cat >/etc/sysctl.d/99-diablo-bot.conf <<'EOF'
vm.swappiness=20
vm.vfs_cache_pressure=50
EOF
sysctl --system >/dev/null || true

echo "==> Tuning nginx for the micro VM"
if [[ -f /etc/nginx/nginx.conf ]]; then
  sed -i 's/^worker_processes .*/worker_processes 1;/' /etc/nginx/nginx.conf
fi
if [[ -f /etc/nginx/sites-available/diablo-dashboard ]]; then
  if ! grep -q 'diablo-dashboard.access.log' /etc/nginx/sites-available/diablo-dashboard; then
    sed -i '/server_name _;/a \    access_log /var/log/nginx/diablo-dashboard.access.log combined;\n    error_log /var/log/nginx/diablo-dashboard.error.log warn;' /etc/nginx/sites-available/diablo-dashboard
  fi
fi
cat >/etc/logrotate.d/diablo-dashboard-nginx <<'EOF'
/var/log/nginx/diablo-dashboard*.log {
    daily
    rotate 3
    missingok
    notifempty
    compress
    delaycompress
    sharedscripts
    postrotate
        [ -s /run/nginx.pid ] && kill -USR1 `cat /run/nginx.pid`
    endscript
}
EOF

echo "==> Disabling non-essential services for this bot VM"
systemctl disable --now ModemManager.service fwupd.service udisks2.service rpcbind.service rpcbind.socket 2>/dev/null || true

echo "==> Enabling maintenance and disabling always-on music backend"
systemctl daemon-reload
systemctl enable --now diablo-db-maintenance.timer
systemctl disable --now diablo-lavalink.service 2>/dev/null || true
systemctl disable --now diablo-youtube-pot.service 2>/dev/null || true
systemctl reset-failed diablo-lavalink.service diablo-youtube-pot.service 2>/dev/null || true
systemctl restart systemd-journald
if systemctl is-active --quiet nginx; then
  nginx -t
  systemctl reload nginx
fi

echo "VM optimization applied."
