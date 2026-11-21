import os
import hmac
import hashlib
import logging
from pathlib import Path
from typing import Optional

import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import PlainTextResponse
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("junior-whatsapp-ai")

app = FastAPI(title="Junior WhatsApp AI")
SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
APP_SECRET = os.getenv("META_APP_SECRET", "")
GRAPH_VERSION = os.getenv("GRAPH_API_VERSION", "vXX.X")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
BUSINESS_NAME = os.getenv("BUSINESS_NAME", "Nossa empresa")
BUSINESS_HOURS = os.getenv("BUSINESS_HOURS", "A informar")
HUMAN_CONTACT = os.getenv("HUMAN_CONTACT", "A informar")

def load_skills() -> str:
    parts = []
    for path in sorted(SKILLS_DIR.glob("*.md")):
        parts.append(f"\n## SKILL: {path.stem}\n{path.read_text(encoding='utf-8')}")
    return "\n".join(parts)

SYSTEM_PROMPT = f"""
Você é o assistente virtual oficial de {BUSINESS_NAME}.
Atenda em português brasileiro, com educação, clareza e mensagens curtas.
Horário comercial: {BUSINESS_HOURS}.
Contato humano: {HUMAN_CONTACT}.
Não invente preços, estoque, prazos, políticas, descontos ou dados da empresa.
Se não souber, diga que vai encaminhar para uma pessoa.
Não peça senhas, códigos de autenticação, dados completos de cartão ou documentos
desnecessários. Não faça cobranças nem prometa ações que não executou.
Se o cliente pedir uma pessoa, respeite imediatamente e sinalize HUMAN_HANDOFF.
{load_skills()}
"""

def extract_text_messages(payload: dict):
    """Extrai mensagens de texto dos eventos recebidos pela Cloud API."""
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for message in value.get("messages", []):
                if message.get("type") == "text":
                    yield {
                        "id": message.get("id"),
                        "from": message.get("from"),
                        "text": message.get("text", {}).get("body", "").strip()
                    }

async def ask_ollama(user_text: str) -> str:
    body = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_text}
        ]
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(OLLAMA_URL, json=body)
        response.raise_for_status()
        data = response.json()
    return data.get("message", {}).get("content", "").strip() or \
        "Não consegui preparar uma resposta agora. Vou encaminhar seu atendimento."

async def send_whatsapp(to: str, message: str):
    if not all([ACCESS_TOKEN, PHONE_NUMBER_ID]) or "XX" in GRAPH_VERSION:
        log.warning("Credenciais da Meta ainda não configuradas; resposta não enviada.")
        return
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages"
    headers = {"Authorization": f"Bearer {ACCESS_TOKEN}", "Content-Type": "application/json"}
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to,
        "type": "text",
        "text": {"preview_url": False, "body": message[:4096]}
    }
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()

def verify_meta_signature(raw_body: bytes, signature: Optional[str]) -> bool:
    if not APP_SECRET:
        # Configure META_APP_SECRET antes de colocar o webhook em produção.
        return False
    if not signature or not signature.startswith("sha256="):
        return False
    digest = hmac.new(APP_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest("sha256=" + digest, signature)

@app.get("/health")
async def health():
    return {"status": "ok", "service": "Junior WhatsApp AI"}

@app.get("/webhook")
async def verify_webhook(request: Request):
    params = request.query_params
    if params.get("hub.mode") == "subscribe" and params.get("hub.verify_token") == VERIFY_TOKEN:
        return PlainTextResponse(params.get("hub.challenge", ""))
    raise HTTPException(status_code=403, detail="Verificação do webhook recusada")

@app.post("/webhook")
async def receive_webhook(request: Request):
    raw = await request.body()
    if not verify_meta_signature(raw, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(status_code=401, detail="Assinatura inválida ou segredo não configurado")
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="JSON inválido")

    # A Meta pode enviar eventos de status sem mensagens recebidas.
    for item in extract_text_messages(payload):
        if not item["from"] or not item["text"] or not item["id"]:
            continue
        try:
            answer = await ask_ollama(item["text"])
            await send_whatsapp(item["from"], answer)
        except Exception:
            log.exception("Falha ao processar mensagem")
            # Não expõe detalhes internos ao cliente.
            try:
                await send_whatsapp(
                    item["from"],
                    "Tive uma dificuldade técnica neste momento. Vou encaminhar seu atendimento para uma pessoa."
                )
            except Exception:
                log.exception("Também falhou o envio da mensagem de contingência")
    return {"status": "received"}
