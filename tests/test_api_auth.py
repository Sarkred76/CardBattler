import hashlib
import hmac
import json
import os
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from backend.main import app


class ApiAuthTests(unittest.TestCase):
    def make_init_data(self, token: str, user_id: int = 123456, auth_date: int | None = None) -> str:
        auth_date = int(time.time()) if auth_date is None else auth_date
        fields = {
            "auth_date": str(auth_date),
            "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
        }
        check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
        secret_key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        fields["hash"] = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
        return urlencode(fields)

    def test_api_authenticates_known_bot_player(self):
        token = "123456:TEST_TOKEN"
        raw = self.make_init_data(token)
        client = TestClient(app)
        with patch.dict(os.environ, {"BOT_TOKEN": token, "MAX_INIT_DATA_AGE_SECONDS": "86400"}), patch(
            "backend.main.read_existing_bot_player",
            return_value={"first_name": "Test Player", "cards": [245, 245, 102]},
        ):
            response = client.post("/api/auth/telegram", json={"init_data": raw})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["player"]["first_name"], "Test Player")
        self.assertEqual(response.json()["player"]["cards_count"], 3)

    def test_api_rejects_unknown_bot_player(self):
        token = "123456:TEST_TOKEN"
        raw = self.make_init_data(token)
        client = TestClient(app)
        with patch.dict(os.environ, {"BOT_TOKEN": token}), patch(
            "backend.main.read_existing_bot_player", return_value=None
        ):
            response = client.post("/api/auth/telegram", json={"init_data": raw})

        self.assertEqual(response.status_code, 403)

    def test_collection_uses_request_init_data_for_telegram_media_url(self):
        client = TestClient(app)
        catalogue = [
            {"id": 7, "title": "Telegram card", "rarity": "Rare", "media_type": "photo", "media_source": "file_id", "image_url": "", "has_file": True},
        ]
        raw_init_data = "user%3Dtest%26hash%3Dabc"
        with patch("backend.main.verify_miniapp_user", return_value=("123456", {"cards": [7]})), patch(
            "backend.main.read_card_catalogue", return_value=catalogue
        ):
            response = client.post("/api/collection", json={"init_data": raw_init_data})

        self.assertEqual(response.status_code, 200)
        image_url = response.json()["cards"][0]["image_url"]
        self.assertIn("/api/cards/7/thumbnail?init_data=", image_url)
        self.assertTrue(image_url.endswith("user%253Dtest%2526hash%253Dabc"))


    def test_collection_marks_highlight_as_unavailable_without_media_url(self):
        client = TestClient(app)
        catalogue = [
            {"id": 88, "title": "Highlight card", "rarity": "Highlight", "media_type": "animation", "media_source": "file_id", "image_url": "", "has_file": True},
        ]
        with patch("backend.main.verify_miniapp_user", return_value=("123456", {"cards": [88]})), patch(
            "backend.main.read_card_catalogue", return_value=catalogue
        ):
            response = client.post("/api/collection", json={"init_data": "valid-init-data"})

        self.assertEqual(response.status_code, 200)
        card = response.json()["cards"][0]
        self.assertEqual(card["image_url"], "")
        self.assertTrue(card["unavailable"])

    def test_collection_counts_duplicates_and_returns_catalogue(self):
        client = TestClient(app)
        catalogue = [
            {"id": 1, "title": "First", "rarity": "Common", "media_type": "photo", "media_source": "url", "image_url": "https://example.test/1.jpg", "has_file": False},
            {"id": 2, "title": "Second", "rarity": "Rare", "media_type": "photo", "media_source": "url", "image_url": "https://example.test/2.jpg", "has_file": False},
        ]
        with patch("backend.main.verify_miniapp_user", return_value=("123456", {"cards": [2, 2, 5]})), patch(
            "backend.main.read_card_catalogue", return_value=catalogue
        ):
            response = client.post("/api/collection", json={"init_data": "valid-init-data"})

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual([card["id"] for card in body["cards"]], [1, 2])
        self.assertEqual(body["cards"][0]["count"], 0)
        self.assertEqual(body["cards"][1]["count"], 2)
        self.assertNotIn("media_source", body["cards"][0])


if __name__ == "__main__":
    unittest.main()
