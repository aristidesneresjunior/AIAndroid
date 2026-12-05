from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import PlainTextResponse
from redis.asyncio import Redis

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")  # antes de importar app.* (eles leem variáveis de ambiente)

from app.geocode import router as geocode_router
from app.queue import MessageQueue
from app.security import InMemoryRateLimiter

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("junior-whatsapp-ai")

app = FastAPI(title="Junior WhatsApp AI", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:8080").split(",") if o.strip()],
    allow_methods=["GET"],
    allow_headers=[],
)
app.include_router(geocode_router)

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
APP_SECRET = os.getenv("META_APP_SECRET", "")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
MAX_WEBHOOK_BODY_BYTES = int(os.getenv("MAX_WEBHOOK_BODY_BYTES", "1048576"))
WEBHOOK_RATE_LIMIT = int(os.getenv("WEBHOOK_RATE_LIMIT", "180"))
WEBHOOK_RATE_WINDOW = int(os.getenv("WEBHOOK_RATE_WINDOW", "60"))

webhook_limiter = InMemoryRateLimiter(WEBHOOK_RATE_LIMIT, WEBHOOK_RATE_WINDOW)

_queue: Optional[MessageQueue] = None


def get_queue() -> MessageQueue:
    """Cria a fila sob demanda (conexão Redis preguiçosa)."""
    global _queue
    if _queue is None:
        _queue = MessageQueue(
            Redis.from_url(REDIS_URL),
            dedupe_ttl=int(os.getenv("MESSAGE_DEDUPE_TTL", "86400")),
        )
    return _queue


def extract_text_messages(payload: dict):
    """Extrai apenas mensagens de texto de eventos válidos da Cloud API."""
    for entry in payload.get("entry", []):
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes", []):
            if not isinstance(change, dict):
                continue
            value = change.get("value", {})
            if not isinstance(value, dict):
                continue
            for message in value.get("messages", []):
                if not isinstance(message, dict) or message.get("type") != "text":
                    continue
                text_obj = message.get("text") or {}
                if not isinstance(text_obj, dict):
                    continue
                yield {
                    "id": message.get("id"),
                    "from": message.get("from"),
                    "text": str(text_obj.get("body", "")).strip(),
                }


def verify_meta_signature(raw_body: bytes, signature: Optional[str]) -> bool:
    if not APP_SECRET or not signature or not signature.startswith("sha256="):
        return False
    digest = hmac.new(APP_SECRET.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    expected = "sha256=" + digest
    return hmac.compare_digest(expected, signature)


@app.get("/health")
async def health():
    # Não retorna segredos, tokens ou detalhes da infraestrutura.
    return {"status": "ok", "service": "Junior WhatsApp AI"}


@app.get("/health/queue")
async def health_queue():
    """Contadores da fila (sem dados de clientes)."""
    try:
        return {"status": "ok", **await get_queue().stats()}
    except Exception:
        log.exception("Redis indisponível")
        raise HTTPException(status_code=503, detail="Redis indisponível")


@app.get("/webhook")
async def verify_webhook(request: Request):
    if not VERIFY_TOKEN:
        log.error("WHATSAPP_VERIFY_TOKEN não configurado")
        raise HTTPException(status_code=503, detail="Webhook não configurado")
    params = request.query_params
    supplied = params.get("hub.verify_token", "")
    if (
        params.get("hub.mode") == "subscribe"
        and hmac.compare_digest(supplied, VERIFY_TOKEN)
    ):
        return PlainTextResponse(params.get("hub.challenge", ""))
    raise HTTPException(status_code=403, detail="Verificação do webhook recusada")


@app.post("/webhook")
async def receive_webhook(request: Request):
    client_ip = request.client.host if request.client else "unknown"
    if not webhook_limiter.allow(client_ip):
        raise HTTPException(status_code=429, detail="Muitas requisições")

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_WEBHOOK_BODY_BYTES:
                raise HTTPException(status_code=413, detail="Requisição muito grande")
        except ValueError:
            raise HTTPException(status_code=400, detail="Content-Length inválido")

    raw_buffer = bytearray()
    async for chunk in request.stream():
        raw_buffer.extend(chunk)
        if len(raw_buffer) > MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Requisição muito grande")
    raw = bytes(raw_buffer)
    if not verify_meta_signature(raw, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(status_code=401, detail="Assinatura inválida ou segredo não configurado")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="JSON inválido")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Formato de evento inválido")

    queue = get_queue()
    for item in extract_text_messages(payload):
        message_id = item.get("id")
        sender = item.get("from")
        text = item.get("text", "")
        if not message_id or not sender or not text:
            continue
        if len(text) > 4000:
            log.warning("Mensagem acima do limite ignorada; id=%s", str(message_id)[:80])
            continue
        try:
            # Idempotência compartilhada (Redis): vale para várias réplicas.
            if not await queue.claim(str(message_id)):
                log.info("Evento duplicado ignorado; id=%s", str(message_id)[:80])
                continue
            await queue.enqueue(
                {"id": str(message_id), "from": str(sender), "text": text}
            )
        except Exception:
            # Não conseguimos guardar a mensagem: libera o ID e devolve 503
            # para que a Meta tente entregar novamente.
            log.exception("Falha ao enfileirar mensagem; id=%s", str(message_id)[:80])
            try:
                await queue.release(str(message_id))
            except Exception:
                log.exception("Falha ao liberar ID de idempotência")
            raise HTTPException(status_code=503, detail="Fila indisponível")
    return {"status": "received"}


# Página/app de localização (PWA). Montada por último para não sombrear as rotas da API.
_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
if _WEB_DIR.is_dir():
    app.mount("/app", StaticFiles(directory=_WEB_DIR, html=True), name="web")
