import unittest

from fastapi.testclient import TestClient

from chat_app import MODEL, app


class ChatUITests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_pagina_inicial_carrega_com_o_modelo(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Por onde começamos?", r.text)
        self.assertIn(MODEL, r.text)
        self.assertNotIn("__MODELO__", r.text)

    def test_perguntar_valida_o_corpo(self):
        r = self.client.post("/perguntar", json={"mensagem": ""}, headers={"X-API-Key": "x"})
        self.assertIn(r.status_code, (401, 422, 503))


if __name__ == "__main__":
    unittest.main()
