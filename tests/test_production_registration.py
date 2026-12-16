import base64
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from toolkit.test_account import guest_link, register


PROFILE = {
    "mode": "production", "web": "https://web.prod.example.com",
    "api": "https://api.prod.example.com", "channel": "production-channel",
}
ADVERTISING_ID = "135C8142-62ED-455C-9634-431F27CA86D8"
ADID = "1794279445526-4276433598049577435"


class ProductionRegistrationTests(unittest.TestCase):
    def test_guest_link_uses_production_channel_and_matching_ids(self):
        with patch("toolkit.test_account.identity", return_value=(ADVERTISING_ID, ADID)):
            result = guest_link(PROFILE)
        url = urlsplit(result["url"])
        query = parse_qs(url.query)
        self.assertEqual(url.netloc, "web.prod.example.com")
        self.assertEqual(query["channel"], ["production-channel"])
        self.assertEqual(query["isWebView"], ["true"])
        self.assertNotIn("v", query)
        self.assertEqual(json.loads(query["adjustInfo"][0])["attribution"]["adid"], ADID)
        self.assertEqual(json.loads(query["deviceInfo"][0])["advertising_id"], ADVERTISING_ID)
        self.assertEqual((result["advertising_id"], result["adid"]), (ADVERTISING_ID, ADID))

    def test_register_uses_production_api_and_matching_ids(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = json.dumps({
            "code": 1,
            "data": base64.b64encode(b'{"user":{"id":724068}}').decode(),
            "msg": base64.b64encode(b"Succeeded").decode(),
        }).encode()
        connection = MagicMock()
        connection.getresponse.return_value = response
        with patch("toolkit.test_account.identity", return_value=(ADVERTISING_ID, ADID)), \
             patch("toolkit.test_account.HTTPSConnection", return_value=connection) as factory:
            result = register(PROFILE)
        factory.assert_called_once_with("api.prod.example.com", timeout=15)
        method, path, body, headers = connection.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1/user/register"))
        self.assertEqual(headers["Origin"], "https://web.prod.example.com")
        payload = json.loads(body)
        self.assertEqual(payload["distribution_channel"], "production-channel")
        self.assertEqual(payload["oaid"], ADID)
        self.assertEqual(payload["advertising_id"], ADVERTISING_ID)
        self.assertEqual(json.loads(payload["adjust_info"])["adid"], ADID)
        self.assertEqual(result["registration_url"], "https://api.prod.example.com/v1/user/register")
        self.assertEqual(result["response"]["data"]["user"]["id"], 724068)

    def test_production_mode_cannot_use_known_dev_or_gray_api(self):
        for api in ("https://api.dev.example.com", "https://hdapi.dev.example.com"):
            with self.subTest(api=api), self.assertRaisesRegex(ValueError, "当前环境的注册接口"):
                register({**PROFILE, "api": api})

    def test_register_uses_specified_email(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'{"code":1,"data":{}}'
        connection = MagicMock()
        connection.getresponse.return_value = response
        with patch("toolkit.test_account.HTTPSConnection", return_value=connection):
            result = register({**PROFILE, "email": "selected@example.com"})
        payload = json.loads(connection.request.call_args.args[2])
        self.assertEqual(payload["email"], "selected@example.com")
        self.assertEqual(result["email"], "selected@example.com")


if __name__ == "__main__":
    unittest.main()
