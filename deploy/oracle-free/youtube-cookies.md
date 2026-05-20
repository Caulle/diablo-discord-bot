# Cookies do YouTube para yt-dlp

Alguns links do YouTube podem bloquear VPS com a mensagem `Sign in to confirm you're not a bot`.
O `yt-dlp` recomenda usar cookies exportados do navegador com `--cookies` ou `--cookies-from-browser`.
Tambem instalamos suporte a PO Token Provider, que e a solucao recomendada atualmente para requests de playback.
Quando o YouTube retorna `LOGIN_REQUIRED` ainda na resposta do player, o PO Token sozinho nao resolve: e necessario usar cookies exportados de uma sessao valida do YouTube.
Na VM do bot, o caminho configurado e:

```text
/opt/diablo-bot/secrets/youtube.cookies.txt
```

## Como gerar o arquivo

1. Entre no YouTube pelo navegador no seu PC.
2. Exporte os cookies em formato Netscape `cookies.txt`.
3. Salve localmente como `youtube.cookies.txt`.
4. Envie para a VM:

```powershell
.\deploy\oracle-free\install-youtube-cookies.ps1 -CookiesPath "CAMINHO\youtube.cookies.txt"
```

## Segurança

- Esse arquivo equivale a credenciais temporarias da sua sessao.
- Nao envie em chat, print ou Git.
- Nao coloque dentro do pacote do bot.
- Se suspeitar vazamento, saia da conta no navegador e revogue sessoes.
