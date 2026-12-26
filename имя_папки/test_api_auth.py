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


if __name__ == "__main__":
    unittest.main()
