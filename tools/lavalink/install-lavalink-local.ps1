param(
    [string]$Version = "4.2.2"
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$jarPath = Join-Path $scriptDir "Lavalink.jar"
$pluginsDir = Join-Path $scriptDir "plugins"
$logsDir = Join-Path $scriptDir "logs"
$downloadUrl = "https://github.com/lavalink-devs/Lavalink/releases/download/$Version/Lavalink.jar"

New-Item -ItemType Directory -Force -Path $pluginsDir, $logsDir | Out-Null

Write-Host "Baixando Lavalink $Version para $jarPath"
Invoke-WebRequest -Uri $downloadUrl -OutFile $jarPath

Write-Host "Lavalink instalado com sucesso."
Write-Host "Arquivo:" $jarPath
