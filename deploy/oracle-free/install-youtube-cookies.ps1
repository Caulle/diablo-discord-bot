param(
    [Parameter(Mandatory = $true)]
    [string]$CookiesPath,
    [string]$HostName = "163.176.55.27",
    [string]$User = "ubuntu",
    [string]$KeyPath = "C:\Users\lbsou\.ssh\oracle_diablo_bot.key",
    [string]$RemoteCookiesPath = "/opt/diablo-bot/secrets/youtube.cookies.txt"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $CookiesPath)) {
    throw "Arquivo de cookies nao encontrado em: $CookiesPath"
}

if (-not (Test-Path -LiteralPath $KeyPath)) {
    throw "Chave SSH nao encontrada em: $KeyPath"
}

$sshTarget = "$User@$HostName"

Write-Host "==> Enviando cookies para a VM"
scp -i $KeyPath $CookiesPath "${sshTarget}:/tmp/youtube.cookies.txt"

Write-Host "==> Instalando cookies com permissoes restritas"
ssh -i $KeyPath $sshTarget "sudo mkdir -p /opt/diablo-bot/secrets && sudo mv /tmp/youtube.cookies.txt '$RemoteCookiesPath' && sudo chown diablo-bot:diablo-bot '$RemoteCookiesPath' && sudo chmod 600 '$RemoteCookiesPath' && if ! sudo grep -q '^YTDLP_COOKIES_PATH=' /opt/diablo-bot/.env; then echo 'YTDLP_COOKIES_PATH=$RemoteCookiesPath' | sudo tee -a /opt/diablo-bot/.env >/dev/null; fi && sudo systemctl restart diablo-bot && sleep 8 && sudo systemctl is-active diablo-bot"

Write-Host "Cookies instalados. O bot foi reiniciado."
