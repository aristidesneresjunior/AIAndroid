"""Chat de teste no navegador para conversar com o Llama 3.2 (Ollama).

Rodar:  python -m uvicorn chat_app:app --port 8001
Abrir:  http://127.0.0.1:8001
"""
import os

import httpx
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
SYSTEM_PROMPT = (
    "Você é o Junior WhatsApp AI, um assistente de atendimento simpático. "
    "Responda sempre em português do Brasil, de forma curta e clara."
)

app = FastAPI(title="Junior WhatsApp AI - Chat de teste")


class Pergunta(BaseModel):
    mensagem: str
    historico: list[dict] = []


@app.get("/", response_class=HTMLResponse)
def pagina():
    return HTML


@app.post("/perguntar")
async def perguntar(p: Pergunta):
    historico = [
        {"role": m["role"], "content": m["content"]}
        for m in p.historico[-10:]
        if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
    ]
    mensagens = (
        [{"role": "system", "content": SYSTEM_PROMPT}]
        + historico
        + [{"role": "user", "content": p.mensagem}]
    )
    try:
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={"model": MODEL, "messages": mensagens, "stream": False},
            )
        if r.status_code == 404:
            return JSONResponse(
                {"erro": f"Modelo '{MODEL}' não encontrado. Rode: ollama pull {MODEL}"},
                status_code=404,
            )
        r.raise_for_status()
        return {"resposta": r.json()["message"]["content"]}
    except httpx.ConnectError:
        return JSONResponse(
            {"erro": "Não consegui falar com o Ollama. Abra o aplicativo Ollama e tente de novo."},
            status_code=503,
        )
    except httpx.TimeoutException:
        return JSONResponse(
            {"erro": "O modelo demorou demais para responder. Tente de novo."},
            status_code=504,
        )
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"erro": f"Erro inesperado: {exc}"}, status_code=500)


HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Junior WhatsApp AI - Chat de teste</title>
<style>
  :root { --bg:#f4f6f5; --card:#ffffff; --text:#1c2321; --muted:#6b7773; --user:#1fa855; --bot:#e8ecea; --border:#d9dfdc; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#0e1210; --card:#161c19; --text:#e8eeea; --muted:#8d9a94; --user:#17803f; --bot:#222b27; --border:#2a3430; }
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body { background: var(--bg); color: var(--text); font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; display: flex; justify-content: center; }
  .app { width: 100%; max-width: 720px; height: 100%; display: flex; flex-direction: column; padding: 16px; gap: 12px; }
  header h1 { margin: 0; font-size: 1.15rem; }
  header p { margin: 2px 0 0; color: var(--muted); font-size: .85rem; }
  #chat { flex: 1; overflow-y: auto; background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
  .msg { max-width: 82%; padding: 10px 13px; border-radius: 14px; line-height: 1.45; white-space: pre-wrap; word-wrap: break-word; }
  .user { align-self: flex-end; background: var(--user); color: #fff; border-bottom-right-radius: 4px; }
  .bot { align-self: flex-start; background: var(--bot); border-bottom-left-radius: 4px; }
  .erro { align-self: center; background: #fdecea; color: #8a1c14; font-size: .9rem; }
  .vazio { margin: auto; color: var(--muted); text-align: center; font-size: .95rem; }
  form { display: flex; gap: 8px; }
  textarea { flex: 1; resize: none; padding: 11px 13px; border-radius: 12px; border: 1px solid var(--border); background: var(--card); color: var(--text); font: inherit; max-height: 140px; }
  textarea:focus { outline: 2px solid var(--user); outline-offset: 0; }
  button { border: 0; border-radius: 12px; padding: 0 20px; background: var(--user); color: #fff; font: inherit; font-weight: 600; cursor: pointer; }
  button:disabled { opacity: .5; cursor: wait; }
  .acoes { display: flex; justify-content: flex-end; }
  .limpar { background: transparent; color: var(--muted); padding: 0; font-weight: 400; font-size: .85rem; text-decoration: underline; }
</style>
</head>
<body>
<div class="app">
  <header>
    <h1>Junior WhatsApp AI</h1>
    <p>Chat de teste no navegador, usando o Llama 3.2 no seu computador.</p>
  </header>
  <div id="chat"><div class="vazio" id="vazio">Digite uma pergunta abaixo para começar.</div></div>
  <div class="acoes"><button class="limpar" id="limpar" type="button">Limpar conversa</button></div>
  <form id="form">
    <textarea id="texto" rows="1" placeholder="Escreva sua pergunta..." autofocus></textarea>
    <button id="enviar" type="submit">Enviar</button>
  </form>
</div>
<script>
  const chat = document.getElementById("chat");
  const form = document.getElementById("form");
  const texto = document.getElementById("texto");
  const enviar = document.getElementById("enviar");
  let historico = [];

  function adicionar(classe, conteudo) {
    const vazio = document.getElementById("vazio");
    if (vazio) vazio.remove();
    const div = document.createElement("div");
    div.className = "msg " + classe;
    div.textContent = conteudo;
    chat.appendChild(div);
    chat.scrollTop = chat.scrollHeight;
    return div;
  }

  async function perguntar(mensagem) {
    adicionar("user", mensagem);
    const aguardando = adicionar("bot", "Pensando...");
    enviar.disabled = true;
    try {
      const r = await fetch("/perguntar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mensagem, historico })
      });
      const dados = await r.json();
      if (!r.ok) throw new Error(dados.erro || "Erro desconhecido");
      aguardando.textContent = dados.resposta;
      historico.push({ role: "user", content: mensagem });
      historico.push({ role: "assistant", content: dados.resposta });
    } catch (e) {
      aguardando.className = "msg erro";
      aguardando.textContent = e.message;
    } finally {
      enviar.disabled = false;
      texto.focus();
      chat.scrollTop = chat.scrollHeight;
    }
  }

  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const msg = texto.value.trim();
    if (!msg || enviar.disabled) return;
    texto.value = "";
    texto.style.height = "auto";
    perguntar(msg);
  });

  texto.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      form.requestSubmit();
    }
  });

  texto.addEventListener("input", () => {
    texto.style.height = "auto";
    texto.style.height = Math.min(texto.scrollHeight, 140) + "px";
  });

  document.getElementById("limpar").addEventListener("click", () => {
    historico = [];
    chat.innerHTML = '<div class="vazio" id="vazio">Digite uma pergunta abaixo para começar.</div>';
  });
</script>
</body>
</html>
"""