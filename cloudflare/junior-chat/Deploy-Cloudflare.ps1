# Publica o Junior AI (chat estilo ChatGPT) no Cloudflare Workers.
# Uso:  powershell -ExecutionPolicy Bypass -File .\Deploy-Cloudflare.ps1
#       (-NovaChave gera e grava uma chave de acesso nova)
param([switch]$NovaChave)
$ErrorActionPreference = 'Continue'
Set-Location $PSScriptRoot

function Falhar($msg) { Write-Host "ERRO: $msg" -ForegroundColor Red; exit 1 }

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  Falhar "Node.js nao encontrado. Instale a versao LTS em https://nodejs.org e abra um novo PowerShell."
}

if (-not (Test-Path "node_modules")) {
  Write-Host "Instalando dependencias (wrangler)..."
  npm install
  if ($LASTEXITCODE -ne 0) { Falhar "npm install falhou." }
}

$quem = (npx wrangler whoami 2>&1 | Out-String)
if ($quem -match "not authenticated" -or $quem -match "You are not") {
  Write-Host "Abrindo o navegador para entrar na sua conta Cloudflare..."
  npx wrangler login
  if ($LASTEXITCODE -ne 0) { Falhar "Login na Cloudflare nao concluido." }
}

Write-Host "Publicando o Worker..."
$saida = (npx wrangler deploy 2>&1 | Tee-Object -Variable log | Out-Host; $log | Out-String)
if ($LASTEXITCODE -ne 0) { Falhar "wrangler deploy falhou. Veja a mensagem acima." }
$url = [regex]::Match($saida, "https://[\w.-]+\.workers\.dev").Value

$lista = (npx wrangler secret list 2>&1 | Out-String)
$temChave = $lista -match "CHAT_API_TOKEN"

if ($NovaChave -or -not $temChave) {
  $bytes = New-Object byte[] 32
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $token = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
  $token | npx wrangler secret put CHAT_API_TOKEN
  if ($LASTEXITCODE -ne 0) { Falhar "Nao foi possivel gravar o secret CHAT_API_TOKEN." }
  Set-Clipboard -Value $token
  Write-Host ""
  Write-Host "Chave de acesso (ja copiada para a area de transferencia):" -ForegroundColor Yellow
  Write-Host "  $token" -ForegroundColor Yellow
  Write-Host "Guarde-a num gerenciador de senhas; ela so aparece agora."
} else {
  Write-Host "Chave de acesso ja configurada (use -NovaChave para trocar)."
}

Write-Host ""
if ($url) { Write-Host "Pronto: $url" -ForegroundColor Green; Start-Process $url }
else { Write-Host "Deploy concluido. Procure a URL *.workers.dev na saida acima ou no painel da Cloudflare." -ForegroundColor Green }
