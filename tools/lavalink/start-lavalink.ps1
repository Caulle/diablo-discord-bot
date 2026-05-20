param(
    [switch]$Restart
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent (Split-Path -Parent $scriptDir)
$jarPath = Join-Path $scriptDir "Lavalink.jar"
$pidPath = Join-Path $scriptDir "lavalink.pid"
$stdoutPath = Join-Path $scriptDir "logs\\lavalink.stdout.log"
$stderrPath = Join-Path $scriptDir "logs\\lavalink.stderr.log"
$envPath = Join-Path $projectRoot ".env"

if (-not (Test-Path $jarPath)) {
    throw "Nao encontrei $jarPath. Rode install-lavalink-local.ps1 antes."
}

New-Item -ItemType Directory -Force -Path (Join-Path $scriptDir "logs"), (Join-Path $scriptDir "plugins") | Out-Null

if (Test-Path $envPath) {
    Get-Content -LiteralPath $envPath | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) {
            return
        }

        $key, $value = $line.Split("=", 2)
        [System.Environment]::SetEnvironmentVariable($key.Trim(), $value.Trim(), "Process")
    }
}

if (Test-Path $pidPath) {
    $oldPid = Get-Content -LiteralPath $pidPath -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($oldPid -and (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)) {
        if (-not $Restart) {
            Write-Host "Lavalink ja esta em execucao com PID $oldPid"
            exit 0
        }

        Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
    }
}

Remove-Item -LiteralPath $stdoutPath, $stderrPath -Force -ErrorAction SilentlyContinue

$process = Start-Process `
    -FilePath "java" `
    -ArgumentList "-jar", "Lavalink.jar" `
    -WorkingDirectory $scriptDir `
    -RedirectStandardOutput $stdoutPath `
    -RedirectStandardError $stderrPath `
    -PassThru `
    -WindowStyle Hidden

Set-Content -LiteralPath $pidPath -Value $process.Id -NoNewline
Start-Sleep -Seconds 8

if ($process.HasExited) {
    Write-Host "Lavalink encerrou imediatamente com codigo $($process.ExitCode)."
    if (Test-Path $stdoutPath) {
        Get-Content -LiteralPath $stdoutPath
    }
    if (Test-Path $stderrPath) {
        Get-Content -LiteralPath $stderrPath
    }
    exit 1
}

Write-Host "Lavalink iniciado com PID $($process.Id)"
Write-Host "Logs em:"
Write-Host " - $stdoutPath"
Write-Host " - $stderrPath"
