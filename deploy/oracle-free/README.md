# Deploy gratuito 24/7 na Oracle Cloud Always Free

Este kit prepara o bot para rodar em uma VM Ubuntu gratuita da Oracle Cloud Always Free.
O bot fica como um servico `systemd`, reinicia sozinho se cair e sobe automaticamente se a VM reiniciar.

## Por que nao da para rodar com o PC desligado?

Se o PC hiberna ou desliga, o processo Python para junto com ele. Para ficar online 24/7 sem mensalidade,
o bot precisa rodar em uma maquina sempre ligada. A opcao gratuita mais solida e uma VM Always Free.

## O que criar na Oracle Cloud

Crie uma instancia Compute Always Free com Ubuntu.

Recomendado:

- Shape: `VM.Standard.A1.Flex`, se estiver disponivel.
- Recursos: `1 OCPU` e `1 GB` ou `2 GB` de RAM ja bastam para comecar.
- Imagem: Ubuntu.
- Disco: 50 GB.

Se A1.Flex estiver sem capacidade na regiao, tente outra disponibilidade ou use `VM.Standard.E2.1.Micro`.

## Preparar o projeto na VM

Na VM, use o caminho sem espacos:

```bash
sudo mkdir -p /opt/diablo-bot
sudo chown "$USER:$USER" /opt/diablo-bot
```

Envie os arquivos do projeto para `/opt/diablo-bot`.

Para criar um `.zip` limpo no Windows, rode no PowerShell, dentro do projeto:

```powershell
.\deploy\oracle-free\package-for-oracle.ps1
```

O pacote sera criado em:

```text
D:\Projetos JAVA\New project\deploy\dist\diablo-bot-oracle.zip
```

Exemplo via `scp`, rodando no seu PC:

```powershell
scp -r "D:\Projetos JAVA\New project\*" ubuntu@IP_DA_VM:/opt/diablo-bot/
```

Ou envie o `.zip` limpo:

```powershell
scp "D:\Projetos JAVA\New project\deploy\dist\diablo-bot-oracle.zip" ubuntu@IP_DA_VM:/tmp/
```

Na VM:

```bash
sudo apt-get update
sudo apt-get install -y unzip
sudo unzip /tmp/diablo-bot-oracle.zip -d /opt/diablo-bot
sudo chown -R "$USER:$USER" /opt/diablo-bot
```

Se voce usar Git no futuro, pode clonar direto na VM:

```bash
git clone URL_DO_REPOSITORIO /opt/diablo-bot
```

## Instalar dependencias e servico

Na VM:

```bash
cd /opt/diablo-bot
sudo bash deploy/oracle-free/install-ubuntu.sh
```

Depois edite o `.env`:

```bash
sudo nano /opt/diablo-bot/.env
```

Coloque um token novo em:

```env
DISCORD_TOKEN=cole_o_token_novo_aqui
```

Importante: se o token ja foi enviado em conversa, codigo ou print, gere outro no Discord Developer Portal.

## Ligar o bot

```bash
sudo systemctl start diablo-bot
```

Ver status:

```bash
sudo systemctl status diablo-bot
```

Ver logs ao vivo:

```bash
sudo journalctl -u diablo-bot -f
```

Reiniciar:

```bash
sudo systemctl restart diablo-bot
```

Parar:

```bash
sudo systemctl stop diablo-bot
```

## Atualizar o bot

No Windows, a forma mais simples de publicar alteracoes feitas localmente e:

```powershell
.\deploy\oracle-free\deploy-vm.ps1
```

Esse comando:

- gera um pacote limpo do bot;
- envia para a VM;
- preserva `.env`, banco, logs e backups;
- atualiza dependencias se necessario;
- valida a sintaxe;
- reinicia o servico `diablo-bot`;
- mostra o status final.

Se o projeto estiver com Git na VM:

```bash
cd /opt/diablo-bot
sudo bash deploy/oracle-free/update-bot.sh
```

Se voce enviar os arquivos manualmente por `scp`, envie primeiro e depois rode o mesmo comando para atualizar dependencias e reiniciar.

## Backup do banco SQLite

Instale o sqlite se necessario:

```bash
sudo apt-get install -y sqlite3
```

Criar backup:

```bash
cd /opt/diablo-bot
sudo bash deploy/oracle-free/backup-db.sh
```

Os backups ficam em:

```text
/opt/diablo-bot/backups
```

## Checklist rapido

- A VM esta ligada.
- O projeto esta em `/opt/diablo-bot`.
- O `.env` existe e tem token valido.
- `FFMPEG_PATH=/usr/bin/ffmpeg`.
- Intents necessarias estao ativadas no Discord Developer Portal.
- `sudo systemctl status diablo-bot` mostra `active (running)`.
