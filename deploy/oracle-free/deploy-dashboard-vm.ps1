param(
    [string]$HostName = "163.176.55.27",
    [string]$User = "ubuntu",
    [string]$KeyPath = "C:\Users\lbsou\.ssh\oracle_diablo_bot.key",
    [string]$RemoteDashboardDir = "/opt/diablo-dashboard",
    [string]$RemoteBotDir = "/opt/diablo-bot",
    [string]$PublicOrigin = "http://163.176.55.27",
    [switch]$SkipBuild,
    [switch]$SkipNginx
)

$ErrorActionPreference = "Stop"

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$dashboardRoot = Join-Path $projectRoot "dashboard"
$backendRoot = Join-Path $dashboardRoot "backend"
$frontendRoot = Join-Path $dashboardRoot "frontend"
$distRoot = Join-Path $projectRoot "deploy\dist"
$stageRoot = Join-Path $distRoot "diablo-dashboard-package"
$zipPath = Join-Path $distRoot "diablo-dashboard.zip"
$remoteZipPath = "/tmp/diablo-dashboard.zip"
$remoteEnvPath = "/tmp/diablo-dashboard.env"
$remoteSetupPath = "/tmp/setup-dashboard-vm.sh"
$setupScript = Join-Path $PSScriptRoot "setup-dashboard-vm.sh"
$sshTarget = "$User@$HostName"

function Read-EnvFile([string]$Path) {
    $values = @{}
    if (-not (Test-Path -LiteralPath $Path)) {
        return $values
    }

    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#") -or -not $trimmed.Contains("=")) {
            continue
        }

        $name, $value = $trimmed.Split("=", 2)
        $value = $value.Trim()
        if ($value.StartsWith('"') -and $value.EndsWith('"')) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        $values[$name.Trim()] = $value
    }

    return $values
}

if (-not (Test-Path -LiteralPath $KeyPath)) {
    throw "Chave SSH nao encontrada em: $KeyPath"
}

New-Item -ItemType Directory -Force -Path $distRoot | Out-Null

if (-not $SkipBuild) {
    Write-Host "==> Buildando frontend em modo mesma origem"
    Push-Location $frontendRoot
    try {
        $previousApiBase = $env:VITE_API_BASE_URL
        $env:VITE_API_BASE_URL = "__SAME_ORIGIN__"
        npm run build
    }
    finally {
        $env:VITE_API_BASE_URL = $previousApiBase
        Pop-Location
    }
}

Write-Host "==> Montando pacote limpo do dashboard"
if (Test-Path -LiteralPath $stageRoot) {
    Remove-Item -LiteralPath $stageRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $stageRoot | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $stageRoot "backend") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $stageRoot "frontend") | Out-Null

Copy-Item -LiteralPath (Join-Path $backendRoot "app") -Destination (Join-Path $stageRoot "backend\app") -Recurse
Copy-Item -LiteralPath (Join-Path $backendRoot "requirements.txt") -Destination (Join-Path $stageRoot "backend\requirements.txt")
Copy-Item -LiteralPath (Join-Path $frontendRoot "dist") -Destination (Join-Path $stageRoot "frontend\dist") -Recurse

if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}
Compress-Archive -Path (Join-Path $stageRoot "*") -DestinationPath $zipPath -Force

$dashboardEnv = Read-EnvFile (Join-Path $backendRoot ".env")
$botEnv = Read-EnvFile (Join-Path $projectRoot ".env")
$clientId = $dashboardEnv["DISCORD_CLIENT_ID"]
$clientSecret = $dashboardEnv["DISCORD_CLIENT_SECRET"]
$botToken = $dashboardEnv["DISCORD_BOT_TOKEN"]
if (-not $botToken) {
    $botToken = $botEnv["DISCORD_TOKEN"]
}
$sessionSecret = $dashboardEnv["SESSION_SECRET"]
if (-not $sessionSecret -or $sessionSecret -eq "change-me-before-production") {
    $secretBytes = New-Object byte[] 48
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($secretBytes)
    $sessionSecret = [Convert]::ToBase64String($secretBytes)
}

if (-not $clientId) {
    throw "DISCORD_CLIENT_ID nao encontrado em dashboard/backend/.env"
}
if (-not $clientSecret) {
    throw "DISCORD_CLIENT_SECRET nao encontrado em dashboard/backend/.env"
}
if (-not $botToken) {
    throw "Token do bot nao encontrado em dashboard/backend/.env nem no .env raiz"
}

$envContent = @"
APP_NAME="Discord Bot Dashboard API"
ENVIRONMENT="production"
FRONTEND_ORIGIN="$PublicOrigin"
FRONTEND_AUTH_SUCCESS_URL="$PublicOrigin"
SESSION_SECRET="$sessionSecret"
DISCORD_CLIENT_ID="$clientId"
DISCORD_CLIENT_SECRET="$clientSecret"
DISCORD_REDIRECT_URI="$PublicOrigin/auth/discord/callback"
DISCORD_BOT_TOKEN="$botToken"
BOT_DATABASE_URL="sqlite:////opt/diablo-bot/data/bot.sqlite3"
DASHBOARD_SESSION_STORE_PATH="/opt/diablo-dashboard/data/dashboard_sessions.sqlite3"
BOT_SERVICE_NAME="diablo-bot"
"@
$localEnvPath = Join-Path $distRoot "diablo-dashboard.env"
Set-Content -LiteralPath $localEnvPath -Value $envContent -Encoding ASCII

Write-Host "==> Enviando pacote e env para a VM"
scp -i $KeyPath $zipPath "${sshTarget}:${remoteZipPath}"
scp -i $KeyPath $localEnvPath "${sshTarget}:${remoteEnvPath}"
scp -i $KeyPath $setupScript "${sshTarget}:${remoteSetupPath}"

$skipNginxValue = "0"
if ($SkipNginx) {
    $skipNginxValue = "1"
}

Write-Host "==> Instalando/atualizando dashboard na VM"
ssh -i $KeyPath $sshTarget "chmod +x ${remoteSetupPath} && REMOTE_DASHBOARD_DIR='${RemoteDashboardDir}' REMOTE_BOT_DIR='${RemoteBotDir}' REMOTE_ZIP_PATH='${remoteZipPath}' REMOTE_ENV_PATH='${remoteEnvPath}' SKIP_NGINX='${skipNginxValue}' ${remoteSetupPath}"

Write-Host "Deploy do dashboard concluido em $PublicOrigin"
