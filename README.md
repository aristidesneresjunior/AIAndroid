# Junior WhatsApp AI

Agente de atendimento para WhatsApp Business (WhatsApp Cloud API + FastAPI + Ollama + Redis),
com um chat de teste no estilo ChatGPT e um app de localização (PWA).

## Requisitos
- Python 3.11+ e Ollama instalado (`ollama pull llama3.2`)
- Redis (só para o fluxo do WhatsApp; o chat de teste não precisa)
- Conta Meta for Developers + WhatsApp Business Platform e URL pública HTTPS (só em produção)
- Node.js LTS (só para publicar o chat na Cloudflare)

## Instalação local (Windows / PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
Edite o `.env`: cole o valor gerado em `CHAT_API_TOKEN` (e gere outro para `WHATSAPP_VERIFY_TOKEN`).
O `.env` é lido automaticamente de dentro da pasta do projeto, de qualquer pasta que você inicie o servidor.

## Chat de teste (estilo ChatGPT) — no seu computador
```powershell
powershell -ExecutionPolicy Bypass -File .\Iniciar-Chat.ps1          # inicia e abre a janela
powershell -ExecutionPolicy Bypass -File .\Iniciar-Chat.ps1 -Parar   # encerra
```
Abre em `http://127.0.0.1:8001`. Na primeira vez, informe o `CHAT_API_TOKEN` na janelinha da chave.
Recursos: conversas salvas no navegador, busca, chat temporário, anexar arquivo de texto (+),
ditado por voz, exportar conversa em .txt. Mantenha o chat em localhost; não o exponha à internet.

## Chat na Cloudflare (Workers AI)
A pasta `cloudflare/junior-chat` tem a mesma tela rodando em um Worker com Llama 3.2 3B do Workers AI.
```powershell
cd .\cloudflare\junior-chat
powershell -ExecutionPolicy Bypass -File .\Deploy-Cloudflare.ps1             # publica e gera a chave
powershell -ExecutionPolicy Bypass -File .\Deploy-Cloudflare.ps1 -NovaChave  # troca a chave
```
A chave de acesso fica no secret `CHAT_API_TOKEN` do Worker. O limite de 15 mensagens/minuto por IP é aproximado
(cada instância do Worker conta separado); a proteção real é a chave.

## API do WhatsApp
```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python -m app.worker      # em outro terminal (uma instância)
```
Ou, com Docker: `docker compose up --build` (redis + api + worker).

- Verificação: `GET /webhook` · Recebimento: `POST /webhook` (assinatura `X-Hub-Signature-256` com `META_APP_SECRET`)
- Saúde: `GET /health` · Fila: `GET /health/queue`
- O webhook valida a assinatura, registra o ID (idempotência no Redis) e enfileira; o worker consulta o Ollama e responde.
- Falhas são reprocessadas com espera crescente (5s, 10s, 20s...) até `WORKER_MAX_ATTEMPTS`; depois vão para `wa:dead`.
- Redis fora do ar: o webhook responde 503 e a Meta reenvia.

## App de localização (PWA)
Fica em `web/` e é servido pela API em `http://localhost:8000/app/` (`Iniciar-App.ps1`, `Criar-Atalho.ps1`, `Parar-App.ps1`).
A geocodificação reversa usa `LOCATIONIQ_API_KEY` no `.env`.

## Configuração Meta
- Troque `GRAPH_API_VERSION=vXX.X` por uma versão suportada pela Meta.
- Configure `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` e `META_APP_SECRET`.
- Use HTTPS e um servidor público estável para o webhook; teste com número de teste antes de liberar.
- Nunca publique o `.env` nem tokens no Git.

## Testes
```powershell
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

## Estrutura
- `app/main.py`: webhook e rotas da API · `app/worker.py`: consumidor da fila · `app/services.py`: Ollama e WhatsApp
- `app/queue.py`, `app/security.py`, `app/geocode.py`: fila Redis, limites e geocodificação
- `chat_app.py`: chat de teste local (estilo ChatGPT) · `cloudflare/junior-chat/`: versão para a Cloudflare
- `web/`: app de localização · `skills/*.md`: habilidades do agente · `.env.example`: variáveis (sem segredos)

Riscos conhecidos e pendências de produção: veja `AUDITORIA_SEGURANCA.md`.
