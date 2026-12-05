# Inicia a API em segundo plano (se ainda não estiver rodando) e abre o app em janela própria.
$Raiz = $PSScriptRoot
$Py   = Join-Path $Raiz ".venv\Scripts\python.exe"
$Url  = "http://localhost:8000/app/"

if (-not (Test-Path $Py)) { throw "Ambiente .venv não encontrado em $Raiz. Crie com: python -m venv .venv" }

$ativo = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if (-not $ativo) {
  Start-Process $Py -ArgumentList '-m','uvicorn','app.main:app','--port','8000' `
    -WorkingDirectory $Raiz -WindowStyle Hidden
  # espera a API responder (até ~15 s)
  for ($i = 0; $i -lt 30; $i++) {
    try { Invoke-WebRequest "http://localhost:8000/health" -UseBasicParsing -TimeoutSec 1 | Out-Null; break }
    catch { Start-Sleep -Milliseconds 500 }
  }
}

try { Start-Process msedge "--app=$Url" -ErrorAction Stop }
catch { Start-Process $Url }
