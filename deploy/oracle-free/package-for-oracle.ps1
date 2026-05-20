$ErrorActionPreference = "Stop"

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$distDir = Join-Path $projectRoot "deploy\dist"
$stagingDir = Join-Path $distDir ("diablo-bot-staging-" + (Get-Date -Format "yyyyMMddHHmmss"))
$zipPath = Join-Path $distDir "diablo-bot-oracle.zip"

$includedPaths = @(
    "bot",
    "deploy\oracle-free",
    ".env.example",
    ".gitignore",
    "main.py",
    "README.md",
    "requirements.txt"
)

if (Test-Path $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}

New-Item -ItemType Directory -Path $stagingDir | Out-Null

foreach ($relativePath in $includedPaths) {
    $sourcePath = Join-Path $projectRoot $relativePath
    if (-not (Test-Path -LiteralPath $sourcePath)) {
        continue
    }

    $destinationPath = Join-Path $stagingDir $relativePath
    $destinationDir = Split-Path -Parent $destinationPath
    New-Item -ItemType Directory -Path $destinationDir -Force | Out-Null
    Copy-Item -LiteralPath $sourcePath -Destination $destinationPath -Recurse -Force
}

Compress-Archive -Path (Join-Path $stagingDir "*") -DestinationPath $zipPath -Force

Write-Host "Pacote criado em: $zipPath"
Write-Host "Esse pacote nao inclui .env, data, logs, .venv, .git, dashboard nem tools/ffmpeg."
Write-Host "Staging temporario: $stagingDir"
