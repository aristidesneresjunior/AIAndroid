"""Worker: consome a fila, consulta o Ollama e responde pelo WhatsApp.

Executar:  python -m app.worker
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal

from redis.asyncio import Redis

from app.queue import MessageQueue
from app.services import FALLBACK_REPLY, ask_ollama, send_whatsapp

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("junior-whatsapp-ai.worker")

MAX_ATTEMPTS = int(os.getenv("WORKER_MAX_ATTEMPTS", "3"))
BACKOFF_BASE = float(os.getenv("WORKER_BACKOFF_BASE", "5"))
CONCURRENCY = int(os.getenv("WORKER_CONCURRENCY", "2"))


def backoff_delay(attempt: int) -> float:
    """5s, 10s, 20s... (attempt começa em 0)."""
    return BACKOFF_BASE * (2 ** attempt)


async def process_job(queue: MessageQueue, raw: str, job: dict) -> None:
    sender, text = str(job["from"]), str(job["text"])
    try:
        answer = await ask_ollama(text)
        await send_whatsapp(sender, answer)
        await queue.ack(raw)
    except Exception as exc:  # noqa: BLE001 - qualquer falha deve gerar retentativa
        attempts = int(job.get("attempts", 0))
        log.exception("Falha ao processar id=%s (tentativa %d)", str(job.get("id"))[:80], attempts + 1)
        if attempts + 1 < MAX_ATTEMPTS:
            await queue.retry_later(raw, job, backoff_delay(attempts))
            return
        await queue.send_to_dead_letter(raw, job, repr(exc))
        try:
            await send_whatsapp(sender, FALLBACK_REPLY)
        except Exception:  # noqa: BLE001
            log.exception("Falha ao enviar mensagem de contingência")


async def consumer_loop(queue: MessageQueue, stop: asyncio.Event) -> None:
    while not stop.is_set():
        await queue.promote_due()
        item = await queue.fetch(timeout=2)
        if item is None:
            continue
        raw, job = item
        await process_job(queue, raw, job)


async def main() -> None:
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    queue = MessageQueue(redis, dedupe_ttl=int(os.getenv("MESSAGE_DEDUPE_TTL", "86400")))
    recovered = await queue.recover_processing()
    if recovered:
        log.warning("%d job(s) órfão(s) devolvido(s) à fila", recovered)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass  # Windows: Ctrl+C vira KeyboardInterrupt, tratado abaixo

    log.info("Worker iniciado (concorrência=%d, tentativas=%d)", CONCURRENCY, MAX_ATTEMPTS)
    await asyncio.gather(*(consumer_loop(queue, stop) for _ in range(CONCURRENCY)))
    await redis.aclose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Worker encerrado")
