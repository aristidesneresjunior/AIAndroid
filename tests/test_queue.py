import hashlib
import hmac
import json
import unittest
from unittest.mock import AsyncMock, patch

from fakeredis import FakeAsyncRedis
from fastapi.testclient import TestClient

from app import main, worker
from app.queue import MessageQueue


def signed(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def meta_payload(msg_id="wamid.1", sender="5549999990000", text="oi"):
    return {
        "entry": [{"changes": [{"value": {"messages": [
            {"id": msg_id, "from": sender, "type": "text", "text": {"body": text}}
        ]}}]}]
    }


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeAsyncRedis()
        self.queue = MessageQueue(self.redis, prefix="t")

    async def asyncTearDown(self):
        await self.redis.aclose()

    async def test_claim_is_idempotent_and_releasable(self):
        self.assertTrue(await self.queue.claim("a"))
        self.assertFalse(await self.queue.claim("a"))
        await self.queue.release("a")
        self.assertTrue(await self.queue.claim("a"))

    async def test_enqueue_fetch_ack(self):
        await self.queue.enqueue({"id": "1", "from": "55", "text": "oi"})
        raw, job = await self.queue.fetch(timeout=1)
        self.assertEqual(job["text"], "oi")
        self.assertEqual((await self.queue.stats())["processing"], 1)
        await self.queue.ack(raw)
        self.assertEqual((await self.queue.stats())["processing"], 0)

    async def test_recover_processing_returns_orphans(self):
        await self.queue.enqueue({"id": "1", "from": "55", "text": "oi"})
        await self.queue.fetch(timeout=1)  # worker "caiu" sem ack
        self.assertEqual(await self.queue.recover_processing(), 1)
        self.assertEqual((await self.queue.stats())["inbox"], 1)

    async def test_retry_later_then_promote(self):
        await self.queue.enqueue({"id": "1", "from": "55", "text": "oi"})
        raw, job = await self.queue.fetch(timeout=1)
        await self.queue.retry_later(raw, job, delay_seconds=0)
        stats = await self.queue.stats()
        self.assertEqual((stats["processing"], stats["delayed"]), (0, 1))
        self.assertEqual(await self.queue.promote_due(), 1)
        _, job2 = await self.queue.fetch(timeout=1)
        self.assertEqual(job2["attempts"], 1)


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeAsyncRedis()
        self.queue = MessageQueue(self.redis, prefix="w")
        await self.queue.enqueue({"id": "1", "from": "5549", "text": "oi"})
        self.raw, self.job = await self.queue.fetch(timeout=1)

    async def asyncTearDown(self):
        await self.redis.aclose()

    async def test_success_sends_reply_and_acks(self):
        with patch.object(worker, "ask_ollama", AsyncMock(return_value="olá")), \
             patch.object(worker, "send_whatsapp", AsyncMock()) as send:
            await worker.process_job(self.queue, self.raw, self.job)
        send.assert_awaited_once_with("5549", "olá")
        self.assertEqual((await self.queue.stats())["processing"], 0)

    async def test_failure_schedules_retry(self):
        with patch.object(worker, "ask_ollama", AsyncMock(side_effect=RuntimeError("x"))), \
             patch.object(worker, "send_whatsapp", AsyncMock()) as send:
            await worker.process_job(self.queue, self.raw, self.job)
        send.assert_not_awaited()
        stats = await self.queue.stats()
        self.assertEqual((stats["delayed"], stats["dead"]), (1, 0))

    async def test_last_attempt_goes_to_dead_letter_and_warns_customer(self):
        self.job["attempts"] = worker.MAX_ATTEMPTS - 1
        with patch.object(worker, "ask_ollama", AsyncMock(side_effect=RuntimeError("x"))), \
             patch.object(worker, "send_whatsapp", AsyncMock()) as send:
            await worker.process_job(self.queue, self.raw, self.job)
        stats = await self.queue.stats()
        self.assertEqual((stats["delayed"], stats["dead"]), (0, 1))
        send.assert_awaited_once()


class WebhookEnqueueTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.redis = FakeAsyncRedis()
        self.queue = MessageQueue(self.redis, prefix="h")
        self.client = TestClient(main.app)

    def post(self, payload):
        body = json.dumps(payload).encode()
        return self.client.post(
            "/webhook", content=body,
            headers={"X-Hub-Signature-256": signed(body, "s3cret"),
                     "Content-Type": "application/json"},
        )

    def test_webhook_enqueues_without_calling_ollama(self):
        import asyncio
        with patch.object(main, "APP_SECRET", "s3cret"), \
             patch.object(main, "get_queue", return_value=self.queue):
            r1 = self.post(meta_payload())
            r2 = self.post(meta_payload())  # reenvio da Meta: mesmo ID
        self.assertEqual((r1.status_code, r2.status_code), (200, 200))
        stats = asyncio.run(self.queue.stats())
        self.assertEqual(stats["inbox"], 1)  # duplicata descartada

    def test_webhook_returns_503_when_queue_down(self):
        broken = AsyncMock(spec=MessageQueue)
        broken.claim.side_effect = ConnectionError("redis fora")
        with patch.object(main, "APP_SECRET", "s3cret"), \
             patch.object(main, "get_queue", return_value=broken):
            r = self.post(meta_payload())
        self.assertEqual(r.status_code, 503)
        broken.release.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
