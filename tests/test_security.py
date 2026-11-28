import hashlib
import hmac
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main
from app.security import InMemoryDeduplicator, InMemoryRateLimiter
from chat_app import app as chat_test_app


class SecurityHelpersTests(unittest.TestCase):
    def test_rate_limiter_blocks_after_limit(self):
        limiter = InMemoryRateLimiter(limit=2, window_seconds=60)
        self.assertTrue(limiter.allow("client"))
        self.assertTrue(limiter.allow("client"))
        self.assertFalse(limiter.allow("client"))

    def test_deduplicator_detects_duplicate_and_forget(self):
        dedupe = InMemoryDeduplicator(ttl_seconds=60)
        self.assertFalse(dedupe.already_seen("wamid.1"))
        self.assertTrue(dedupe.already_seen("wamid.1"))
        dedupe.forget("wamid.1")
        self.assertFalse(dedupe.already_seen("wamid.1"))

    def test_meta_signature(self):
        secret = "test-secret"
        body = b'{"object":"whatsapp_business_account"}'
        signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        with patch.object(main, "APP_SECRET", secret):
            self.assertTrue(main.verify_meta_signature(body, signature))
            self.assertFalse(main.verify_meta_signature(body, "sha256=invalid"))
            self.assertFalse(main.verify_meta_signature(body, None))


class ChatApiTests(unittest.TestCase):
    def test_chat_endpoint_rejects_missing_or_wrong_api_key(self):
        client = TestClient(chat_test_app)
        with patch("chat_app.CHAT_API_TOKEN", "expected-secret"):
            response = client.post("/perguntar", json={"mensagem": "oi"})
        self.assertEqual(response.status_code, 401)


class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_get_webhook_fails_closed_without_verify_token(self):
        with patch.object(main, "VERIFY_TOKEN", ""):
            response = self.client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "123"})
        self.assertEqual(response.status_code, 503)

    def test_get_webhook_accepts_valid_token(self):
        with patch.object(main, "VERIFY_TOKEN", "secret-token"):
            response = self.client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "secret-token", "hub.challenge": "123"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "123")

    def test_post_webhook_rejects_invalid_signature(self):
        with patch.object(main, "APP_SECRET", "secret"):
            response = self.client.post("/webhook", json={"object": "whatsapp_business_account"})
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
