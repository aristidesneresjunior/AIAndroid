"""Fila de mensagens sobre Redis com confirmação, retentativas e dead-letter.

Estruturas no Redis (prefixo configurável):
  <p>:inbox       LIST  jobs prontos para processar
  <p>:processing  LIST  jobs em andamento (recuperados se o worker cair)
  <p>:delayed     ZSET  jobs aguardando nova tentativa (score = timestamp)
  <p>:dead        LIST  jobs que esgotaram as tentativas
  <p>:seen:<id>   STR   idempotência por ID de mensagem da Meta (SET NX EX)
"""
from __future__ import annotations

import json
import time
from typing import Optional

from redis.asyncio import Redis


class MessageQueue:
    def __init__(self, redis: Redis, prefix: str = "wa", dedupe_ttl: int = 86400) -> None:
        self.redis = redis
        self.inbox = f"{prefix}:inbox"
        self.processing = f"{prefix}:processing"
        self.delayed = f"{prefix}:delayed"
        self.dead = f"{prefix}:dead"
        self._seen_prefix = f"{prefix}:seen:"
        self.dedupe_ttl = dedupe_ttl

    # ---- idempotência -------------------------------------------------
    async def claim(self, message_id: str) -> bool:
        """True se é a primeira vez que vemos este ID (e o reserva)."""
        return bool(
            await self.redis.set(self._seen_prefix + message_id, "1", nx=True, ex=self.dedupe_ttl)
        )

    async def release(self, message_id: str) -> None:
        await self.redis.delete(self._seen_prefix + message_id)

    # ---- produção -----------------------------------------------------
    async def enqueue(self, job: dict) -> None:
        job.setdefault("attempts", 0)
        job.setdefault("enqueued_at", time.time())
        await self.redis.lpush(self.inbox, json.dumps(job, ensure_ascii=False))

    # ---- consumo ------------------------------------------------------
    async def fetch(self, timeout: int = 5) -> Optional[tuple[str, dict]]:
        """Move um job da fila para 'processing' e o devolve (raw, job)."""
        raw = await self.redis.blmove(self.inbox, self.processing, timeout, "RIGHT", "LEFT")
        if raw is None:
            return None
        raw = raw.decode() if isinstance(raw, bytes) else raw
        return raw, json.loads(raw)

    async def ack(self, raw: str) -> None:
        await self.redis.lrem(self.processing, 1, raw)

    async def retry_later(self, raw: str, job: dict, delay_seconds: float) -> None:
        job["attempts"] = int(job.get("attempts", 0)) + 1
        pipe = self.redis.pipeline()
        pipe.lrem(self.processing, 1, raw)
        pipe.zadd(self.delayed, {json.dumps(job, ensure_ascii=False): time.time() + delay_seconds})
        await pipe.execute()

    async def send_to_dead_letter(self, raw: str, job: dict, error: str) -> None:
        job["error"] = error[:500]
        pipe = self.redis.pipeline()
        pipe.lrem(self.processing, 1, raw)
        pipe.lpush(self.dead, json.dumps(job, ensure_ascii=False))
        await pipe.execute()

    async def promote_due(self) -> int:
        """Devolve à fila os jobs cuja espera terminou."""
        due = await self.redis.zrangebyscore(self.delayed, 0, time.time())
        moved = 0
        for raw in due:
            if await self.redis.zrem(self.delayed, raw):
                await self.redis.lpush(self.inbox, raw)
                moved += 1
        return moved

    async def recover_processing(self) -> int:
        """Na partida do worker: jobs 'processing' órfãos voltam para a fila."""
        moved = 0
        while await self.redis.lmove(self.processing, self.inbox, "RIGHT", "LEFT"):
            moved += 1
        return moved

    async def stats(self) -> dict:
        return {
            "inbox": await self.redis.llen(self.inbox),
            "processing": await self.redis.llen(self.processing),
            "delayed": await self.redis.zcard(self.delayed),
            "dead": await self.redis.llen(self.dead),
        }
