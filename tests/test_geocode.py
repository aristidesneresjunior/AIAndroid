import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import geocode, main


class GeocodeTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_without_key_returns_503(self):
        with patch.dict("os.environ", {"LOCATIONIQ_API_KEY": ""}):
            self.assertEqual(self.client.get("/api/geocode/reverse?lat=-27&lon=-52").status_code, 503)

    def test_invalid_coordinates_rejected(self):
        with patch.dict("os.environ", {"LOCATIONIQ_API_KEY": "k"}):
            self.assertEqual(self.client.get("/api/geocode/reverse?lat=999&lon=0").status_code, 422)

    def test_success_hides_key(self):
        def handler(request):
            self.assertEqual(request.url.params["key"], "k")
            return httpx.Response(200, json={"display_name": "Rua A, Chapecó"})
        transport = httpx.MockTransport(handler)
        real = httpx.AsyncClient
        with patch.dict("os.environ", {"LOCATIONIQ_API_KEY": "k"}), \
             patch.object(geocode.httpx, "AsyncClient", lambda **kw: real(transport=transport, **kw)):
            r = self.client.get("/api/geocode/reverse?lat=-27.1&lon=-52.6")
        self.assertEqual(r.json(), {"endereco": "Rua A, Chapecó"})
        self.assertNotIn("k", r.text.replace("Rua A, Chapecó", ""))

    def test_rate_limit(self):
        limiter = geocode.InMemoryRateLimiter(1, 60)
        with patch.dict("os.environ", {"LOCATIONIQ_API_KEY": "k"}), patch.object(geocode, "limiter", limiter), \
             patch.object(geocode.httpx, "AsyncClient", side_effect=RuntimeError("x")):
            codes = [self.client.get("/api/geocode/reverse?lat=1&lon=1").status_code for _ in range(2)]
        self.assertEqual(codes, [502, 429])


if __name__ == "__main__":
    unittest.main()
