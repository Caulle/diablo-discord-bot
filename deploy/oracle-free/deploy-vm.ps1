param(
    [string]$HostName = "163.176.55.27",
    [string]$User = "ubuntu",
    [string]$KeyPath = "C:\Users\lbsou\.ssh\oracle_diablo_bot.key",
    [string]$RemoteProjectDir = "/opt/diablo-bot",
    [switch]$SkipPackage,
    [switch]$SkipPipInstall
)

$ErrorActionPreference = "Stop"

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$packageScript = Join-Path $PSScriptRoot "package-for-oracle.ps1"
$zipPath = Join-Path $projectRoot "deploy\dist\diablo-bot-oracle.zip"
$remoteZipPath = "/tmp/diablo-bot-oracle.zip"
$sshTarget = "$User@$HostName"

if (-not (Test-Path -LiteralPath $KeyPath)) {
    throw "Chave SSH nao encontrada em: $KeyPath"
}

if (-not $SkipPackage) {
    Write-Host "==> Gerando pacote limpo do bot"
    & powershell -ExecutionPolicy Bypass -File $packageScript
}

if (-not (Test-Path -LiteralPath $zipPath)) {
    throw "Pacote nao encontrado em: $zipPath"
}

Write-Host "==> Enviando pacote para a VM"
scp -i $KeyPath $zipPath "${sshTarget}:${remoteZipPath}"

$pipCommand = "sudo -u diablo-bot ${RemoteProjectDir}/.venv/bin/python -m pip install -r ${RemoteProjectDir}/requirements.txt"
if ($SkipPipInstall) {
    $pipCommand = "echo '==> Pulando pip install'"
}

$remoteCommand = @"
set -e
echo '==> Fazendo backup rapido do banco, se existir'
if [ -f '${RemoteProjectDir}/data/bot.sqlite3' ]; then
  sudo mkdir -p '${RemoteProjectDir}/backups'
  sudo cp '${RemoteProjectDir}/data/bot.sqlite3' '${RemoteProjectDir}/backups/bot-before-deploy.sqlite3'
fi

echo '==> Preservando arquivos persistentes'
sudo mkdir -p /tmp/diablo-bot-persist
if [ -f '${RemoteProjectDir}/.env' ]; then sudo cp '${RemoteProjectDir}/.env' /tmp/diablo-bot-persist/.env; fi
if [ -d '${RemoteProjectDir}/data' ]; then sudo cp -a '${RemoteProjectDir}/data' /tmp/diablo-bot-persist/data; fi
if [ -d '${RemoteProjectDir}/logs' ]; then sudo cp -a '${RemoteProjectDir}/logs' /tmp/diablo-bot-persist/logs; fi
if [ -d '${RemoteProjectDir}/backups' ]; then sudo cp -a '${RemoteProjectDir}/backups' /tmp/diablo-bot-persist/backups; fi
if [ -d '${RemoteProjectDir}/secrets' ]; then sudo cp -a '${RemoteProjectDir}/secrets' /tmp/diablo-bot-persist/secrets; fi

echo '==> Atualizando arquivos da aplicacao'
sudo rm -rf '${RemoteProjectDir}/bot' '${RemoteProjectDir}/deploy' '${RemoteProjectDir}/main.py' '${RemoteProjectDir}/README.md' '${RemoteProjectDir}/requirements.txt' '${RemoteProjectDir}/.env.example'
sudo unzip -oq '${remoteZipPath}' -d '${RemoteProjectDir}' || true

echo '==> Restaurando arquivos persistentes'
if [ -f /tmp/diablo-bot-persist/.env ]; then sudo cp /tmp/diablo-bot-persist/.env '${RemoteProjectDir}/.env'; fi
if [ -d /tmp/diablo-bot-persist/data ]; then sudo rm -rf '${RemoteProjectDir}/data' && sudo cp -a /tmp/diablo-bot-persist/data '${RemoteProjectDir}/data'; fi
if [ -d /tmp/diablo-bot-persist/logs ]; then sudo rm -rf '${RemoteProjectDir}/logs' && sudo cp -a /tmp/diablo-bot-persist/logs '${RemoteProjectDir}/logs'; fi
if [ -d /tmp/diablo-bot-persist/backups ]; then sudo rm -rf '${RemoteProjectDir}/backups' && sudo cp -a /tmp/diablo-bot-persist/backups '${RemoteProjectDir}/backups'; fi
if [ -d /tmp/diablo-bot-persist/secrets ]; then sudo rm -rf '${RemoteProjectDir}/secrets' && sudo cp -a /tmp/diablo-bot-persist/secrets '${RemoteProjectDir}/secrets'; fi
sudo rm -rf /tmp/diablo-bot-persist

echo '==> Garantindo configuracao de musica sob demanda'
sudo grep -q '^MUSIC_BACKEND_MODE=' '${RemoteProjectDir}/.env' || echo 'MUSIC_BACKEND_MODE=on_demand' | sudo tee -a '${RemoteProjectDir}/.env' >/dev/null
sudo grep -q '^MUSIC_BACKEND_START_TIMEOUT=' '${RemoteProjectDir}/.env' || echo 'MUSIC_BACKEND_START_TIMEOUT=90' | sudo tee -a '${RemoteProjectDir}/.env' >/dev/null
sudo grep -q '^MUSIC_BACKEND_IDLE_SHUTDOWN_SECONDS=' '${RemoteProjectDir}/.env' || echo 'MUSIC_BACKEND_IDLE_SHUTDOWN_SECONDS=600' | sudo tee -a '${RemoteProjectDir}/.env' >/dev/null
sudo grep -q '^MUSIC_BACKEND_HELPER=' '${RemoteProjectDir}/.env' || echo 'MUSIC_BACKEND_HELPER=/usr/local/sbin/diablo-music-backend' | sudo tee -a '${RemoteProjectDir}/.env' >/dev/null

echo '==> Ajustando permissoes'
sudo chown -R diablo-bot:diablo-bot '${RemoteProjectDir}'
sudo chmod 600 '${RemoteProjectDir}/.env'
sudo mkdir -p '${RemoteProjectDir}/data'
sudo mkdir -p '${RemoteProjectDir}/logs'
sudo chmod 770 '${RemoteProjectDir}/data'
sudo chmod 700 '${RemoteProjectDir}/logs'
if id diablo-dashboard >/dev/null 2>&1; then sudo usermod -aG diablo-bot diablo-dashboard; fi
if [ -f '${RemoteProjectDir}/data/bot.sqlite3' ]; then sudo chmod 660 '${RemoteProjectDir}/data/bot.sqlite3'; fi
if [ -f '${RemoteProjectDir}/data/bot.sqlite3-shm' ]; then sudo chmod 660 '${RemoteProjectDir}/data/bot.sqlite3-shm'; fi
if [ -f '${RemoteProjectDir}/data/bot.sqlite3-wal' ]; then sudo chmod 660 '${RemoteProjectDir}/data/bot.sqlite3-wal'; fi
sudo mkdir -p '${RemoteProjectDir}/secrets'
sudo chmod 700 '${RemoteProjectDir}/secrets'

echo '==> Atualizando servicos systemd'
sudo cp '${RemoteProjectDir}/deploy/oracle-free/diablo-bot.service' /etc/systemd/system/diablo-bot.service
if [ -f '${RemoteProjectDir}/deploy/oracle-free/diablo-lavalink.service' ]; then
  sudo cp '${RemoteProjectDir}/deploy/oracle-free/diablo-lavalink.service' /etc/systemd/system/diablo-lavalink.service
fi
sudo systemctl daemon-reload
sudo systemctl enable diablo-bot.service >/dev/null 2>&1 || true
sudo bash '${RemoteProjectDir}/deploy/oracle-free/optimize-vm.sh'

echo '==> Instalando dependencias, se necessario'
${pipCommand}

echo '==> Validando sintaxe'
sudo -u diablo-bot '${RemoteProjectDir}/.venv/bin/python' -m compileall '${RemoteProjectDir}/bot'

echo '==> Reiniciando bot'
sudo systemctl restart diablo-bot
sleep 8
sudo systemctl status diablo-bot --no-pager --lines=30
"@

Write-Host "==> Atualizando VM e reiniciando servico"
ssh -i $KeyPath $sshTarget $remoteCommand

Write-Host "Deploy concluido."
