$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pidPath = Join-Path $scriptDir "lavalink.pid"

if (-not (Test-Path $pidPath)) {
    Write-Host "Nenhum PID do Lavalink foi encontrado."
    exit 0
}

$pid = Get-Content -LiteralPath $pidPath -ErrorAction SilentlyContinue | Select-Object -First 1
if ($pid) {
    Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue
}

Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
Write-Host "Lavalink parado."
