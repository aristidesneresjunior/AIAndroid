import unittest

from fastapi.testclient import TestClient

from app import main


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_app_page_and_pwa_files(self):
        page = self.client.get("/app/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("manifest.webmanifest", page.text)
        for path in ("estilo.css", "geolocalizacao.js", "manifest.webmanifest", "sw.js", "icons/icon-192.png"):
            self.assertEqual(self.client.get(f"/app/{path}").status_code, 200, path)

    def test_api_routes_not_shadowed(self):
        self.assertEqual(self.client.get("/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
