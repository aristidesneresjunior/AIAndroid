import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import chat_app


def ndjson(*partes):
    return "".join('{"message":{"content":"%s"},"done":false}\n' % p for p in partes).encode()


class ChatStreamTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(chat_app.app)
        self.body = {"mensagem": "oi", "historico": []}

    def test_requires_key(self):
        with patch.object(chat_app, "CHAT_API_TOKEN", "k"):
            self.assertEqual(self.client.post("/perguntar/stream", json=self.body).status_code, 401)

    def test_streams_text(self):
        transport = httpx.MockTransport(lambda r: httpx.Response(200, content=ndjson("Olá", ", mundo")))
        real = httpx.AsyncClient
        with patch.object(chat_app, "CHAT_API_TOKEN", "k"), \
             patch.object(chat_app.httpx, "AsyncClient", lambda **kw: real(transport=transport, **kw)):
            r = self.client.post("/perguntar/stream", json=self.body, headers={"X-API-Key": "k"})
        self.assertEqual(r.text, "Olá, mundo")

    def test_ui_served(self):
        self.assertIn("/ui/", self.client.get("/", follow_redirects=False).headers["location"])
        self.assertEqual(self.client.get("/ui/").status_code, 200)


if __name__ == "__main__":
    unittest.main()
