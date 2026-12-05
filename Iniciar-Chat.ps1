# Inicia o chat de teste (estilo ChatGPT) em http://127.0.0.1:8001 e abre em janela propria.
# Uso:  powershell -ExecutionPolicy Bypass -File .\Iniciar-Chat.ps1
#       powershell -ExecutionPolicy Bypass -File .\Iniciar-Chat.ps1 -Parar
param([switch]$Parar)

$Raiz  = $PSScriptRoot
$Porta = 8001
$Url   = "http://127.0.0.1:$Porta/"

if ($Parar) {
  $conns = Get-NetTCPConnection -LocalPort $Porta -State Listen -ErrorAction SilentlyContinue
  if ($conns) {
    $conns | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
    Write-Host "Chat encerrado."
  } else { Write-Host "O chat nao estava rodando." }
  return
}

$Py = Join-Path $Raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { throw "Ambiente .venv nao encontrado em $Raiz. Crie com: python -m venv .venv  e  .venv\Scripts\pip install -r requirements.txt" }
if (-not (Test-Path (Join-Path $Raiz ".env"))) { throw "Arquivo .env nao encontrado em $Raiz. Copie o .env.example para .env e preencha CHAT_API_TOKEN." }

# Garante que o Ollama esta no ar (so avisa; o chat mostra o erro se faltar).
try { Invoke-WebRequest "http://localhost:11434" -UseBasicParsing -TimeoutSec 2 | Out-Null }
catch { Write-Warning "Ollama nao respondeu em localhost:11434. Abra o Ollama antes de conversar." }

$ativo = Get-NetTCPConnection -LocalPort $Porta -State Listen -ErrorAction SilentlyContinue
if (-not $ativo) {
  # --env-file garante que CHAT_API_TOKEN e CHAT_RATE_* do .env sejam lidos.
  Start-Process $Py -ArgumentList '-m','uvicorn','chat_app:app','--host','127.0.0.1','--port',"$Porta",'--env-file','.env' `
    -WorkingDirectory $Raiz -WindowStyle Hidden
  $pronto = $false
  for ($i = 0; $i -lt 30; $i++) {
    try { Invoke-WebRequest $Url -UseBasicParsing -TimeoutSec 1 | Out-Null; $pronto = $true; break }
    catch { Start-Sleep -Milliseconds 500 }
  }
  if (-not $pronto) { throw "O chat nao subiu em 15 s. Rode manualmente para ver o erro: .venv\Scripts\python -m uvicorn chat_app:app --port $Porta" }
}

try { Start-Process msedge "--app=$Url" -ErrorAction Stop }
catch { Start-Process $Url }
Write-Host "Chat em $Url  (para encerrar: .\Iniciar-Chat.ps1 -Parar)"
