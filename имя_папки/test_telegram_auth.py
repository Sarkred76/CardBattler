import hashlib
import hmac
import json
import unittest
from urllib.parse import urlencode

from backend.telegram_auth import TelegramAuthError, verify_init_data


class TelegramAuthTests(unittest.TestCase):
    def make_init_data(self, token: str, user_id: int = 123456, auth_date: int = 1_700_000_000) -> str:
        fields = {
            "auth_date": str(auth_date),
            "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
        }
        check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
        secret_key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        fields["hash"] = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
        return urlencode(fields)

    def test_valid_signature(self):
        token = "123456:TEST_TOKEN"
        raw = self.make_init_data(token)
        result = verify_init_data(raw, token, now=1_700_000_010)
        self.assertEqual(result["user"]["id"], 123456)

    def test_rejects_modified_data(self):
        token = "123456:TEST_TOKEN"
        raw = self.make_init_data(token).replace("Test", "Evil")
        with self.assertRaises(TelegramAuthError):
            verify_init_data(raw, token, now=1_700_000_010)

    def test_rejects_expired_data(self):
        token = "123456:TEST_TOKEN"
        raw = self.make_init_data(token, auth_date=1_700_000_000)
        with self.assertRaises(TelegramAuthError):
            verify_init_data(raw, token, now=1_700_100_000, max_age_seconds=60)


if __name__ == "__main__":
    unittest.main()
