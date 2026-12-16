import unittest
import base64
import json
from threading import Barrier, Lock, get_ident
from unittest.mock import patch

from toolkit.tournament import tournament_account, _validate_game_entry, _admin_login, _validate_funding_endpoints
from toolkit.test_account import decode_registration_response


WORKFLOW = {
    "fund_url": "https://admin.example.com/api/operationManage/user/UpdateUserAccount",
    "login_url": "https://admin.example.com/api/base/login",
    "captcha_url": "https://admin.example.com/api/base/captcha",
    "spin_url": "https://game.example.com/v1/slot/spin",
    "spin_origin": "https://game.example.com",
    "game_url_path": "/v1/gamehall/self_game_url",
    "game_id": 100001,
    "bet_game_id": 100001,
    "game_channel": 1,
    "exit_event": "https://res.example.com/web/backtogame/web.html",
    "cash_event": "https://res.example.com/web/cashout/web.html",
    "res_version": "b14d1",
}


class TournamentTests(unittest.TestCase):
    def test_dev_and_gray_funding_use_their_own_admin_hosts(self):
        path = "/api/operationManage/user/UpdateUserAccount"
        for api, admin in (("https://api.dev.example.com", "https://admin.dev.example.com"),
                           ("https://hdapi.dev.example.com", "https://hdadmin.dev.example.com")):
            with self.subTest(api=api):
                self.assertIsNone(_validate_funding_endpoints(
                    api, admin + path, admin + "/api/base/login", admin + "/api/base/captcha"))
                wrong = "https://hdadmin.dev.example.com" if "hdapi" not in api else "https://admin.dev.example.com"
                with self.assertRaisesRegex(ValueError, "当前环境的后台加钱接口"):
                    _validate_funding_endpoints(api, wrong + path,
                                                wrong + "/api/base/login", wrong + "/api/base/captcha")

    def test_admin_login_uses_fresh_captcha_and_token_user_id(self):
        payload = base64.urlsafe_b64encode(json.dumps({"ID": 65}).encode()).decode().rstrip("=")
        token = "header." + payload + ".signature"
        config = {
            "login_url": "https://admin.example.com/api/base/login",
            "captcha_url": "https://admin.example.com/api/base/captcha",
            "admin_user": "tester",
        }
        with patch("toolkit.tournament._post", side_effect=[
            {"data": {"captchaId": "fresh-id", "openCaptcha": False}},
            {"code": 0, "data": {"token": token}},
        ]) as post:
            self.assertEqual(_admin_login(config, "secret"), (token, "65"))
        self.assertEqual(post.call_args_list[1].args[1]["captchaId"], "fresh-id")
        self.assertEqual(post.call_args_list[1].args[1]["password"], "secret")

    def test_requires_confirmation_before_registration(self):
        with self.assertRaisesRegex(ValueError, "确认"):
            tournament_account({})

    def test_game_id_is_required_before_registration(self):
        config = {**WORKFLOW, "game_id": ""}
        data = {
            "confirmed": True, "environment": "test", "api": "https://api.example.com",
            "web": "https://web.example.com", "workflow": config,
            "fund_amount": 10000, "spin_count": 2, "bet_amount": 500,
        }
        with patch("toolkit.tournament.register") as registration:
            with self.assertRaisesRegex(ValueError, "游戏入口 ID"):
                tournament_account(data)
        registration.assert_not_called()

    def test_game_entry_requires_successful_url(self):
        self.assertIsNone(_validate_game_entry({"code": 1, "data": {"game": {"url": "https://game.example.com/play"}}}))
        with self.assertRaisesRegex(ValueError, "成功状态"):
            _validate_game_entry({"code": 0, "data": {"url": "https://game.example.com/play"}})

    def test_spin_base64_payload_decodes_session_id(self):
        encoded = base64.b64encode(json.dumps({"session_id": "next-spin"}).encode()).decode()
        self.assertEqual(decode_registration_response({"code": 1, "data": encoded})["data"]["session_id"], "next-spin")

    def test_registration_funding_login_and_spins(self):
        dev_admin = "https://admin.dev.example.com"
        dev_workflow = {**WORKFLOW,
                        "fund_url": dev_admin + "/api/operationManage/user/UpdateUserAccount",
                        "login_url": dev_admin + "/api/base/login",
                        "captcha_url": dev_admin + "/api/base/captcha"}
        account = {
            "status": 200, "email": "test@cc.cc", "password": "123456",
            "adid": "1234567890123-4276433598049577435", "advertising_id": "TEST-UUID",
            "response": {"code": 1, "data": {"user": {"id": 42}, "token": "old-user-token"}},
        }
        responses = [
            {"code": 0},
            {"code": 1, "data": {"token": "fresh-user-token"}},
            {"code": 1, "data": {"url": "https://game.example.com/play"}},
            {"code": 1, "data": {"session_id": "s1"}},
            {"code": 1, "data": {"session_id": "s2"}},
        ]
        data = {
            "confirmed": True, "environment": "dev", "api": "https://api.dev.example.com",
            "web": "https://web.dev.example.com", "mode": "dev", "channel": "dev",
            "workflow": dev_workflow,
            "fund_amount": 10000, "spin_count": 2, "bet_amount": 500,
        }
        with patch("toolkit.tournament.register", return_value=account), \
             patch("toolkit.tournament._read_admin_password", return_value="admin-password"), \
             patch("toolkit.tournament._admin_login", return_value=("admin-token", "65")), \
             patch("toolkit.tournament._post", side_effect=responses) as post:
            result = tournament_account(data)
        self.assertTrue(result["ok"])
        self.assertEqual(result["uid"], 42)
        self.assertEqual(result["spins_done"], 2)
        self.assertIn("注册成功：UID 42，邮箱 test@cc.cc", result["logs"])
        self.assertIn("加钱成功：10000 分", result["logs"])
        self.assertIn("第 1/2 次下注成功：500 分", result["logs"])
        self.assertIn("第 2/2 次下注成功：500 分", result["logs"])
        self.assertEqual(post.call_args_list[0].args[0], dev_workflow["fund_url"])
        self.assertEqual(post.call_args_list[0].args[1]["num"], 10000)
        login_payload = post.call_args_list[1].args[1]
        self.assertEqual(login_payload["oaid"], account["adid"])
        self.assertEqual(login_payload["advertising_id"], "TEST-UUID")
        self.assertEqual(login_payload["res_version"], "b14d1")
        self.assertEqual(json.loads(base64.b64decode(login_payload["data"]))["adid"], account["adid"])
        self.assertEqual(post.call_args_list[2].args[1]["game_id"], 100001)
        self.assertEqual(post.call_args_list[2].args[1]["exit_event"], WORKFLOW["exit_event"])
        self.assertEqual(post.call_args_list[3].args[1]["bet"], 500)
        self.assertEqual(post.call_args_list[3].args[1]["token"], "fresh-user-token")
        self.assertNotIn("Authorization", post.call_args_list[3].args[2])
        self.assertEqual(post.call_args_list[4].args[1]["session_id"], "s1")
        self.assertNotIn("token", result)

    def test_funding_failure_stops_before_spin(self):
        account = {
            "status": 200, "email": "test@cc.cc", "password": "123456",
            "adid": "1234567890123-4276433598049577435", "advertising_id": "TEST-UUID",
            "response": {"data": {"user": {"id": 42}, "token": "user-token"}},
        }
        data = {
            "confirmed": True, "environment": "test", "api": "https://api.example.com",
            "web": "https://web.example.com", "workflow": WORKFLOW,
            "fund_amount": 10000, "spin_count": 2, "bet_amount": 500,
        }
        with patch("toolkit.tournament.register", return_value=account), \
             patch("toolkit.tournament._read_admin_password", return_value="admin-password"), \
             patch("toolkit.tournament._admin_login", return_value=("admin-token", "65")), \
             patch("toolkit.tournament._post", return_value={"code": 2}) as post:
            result = tournament_account(data)
        self.assertFalse(result["ok"])
        self.assertEqual(result["stage"], "fund")
        self.assertEqual(result["logs"][0], "注册成功：UID 42，邮箱 test@cc.cc")
        self.assertTrue(result["logs"][-1].startswith("失败（fund）"))
        self.assertEqual(post.call_count, 1)

    def test_spins_run_in_parallel_with_separate_session_chains(self):
        account = {
            "status": 200, "email": "test@cc.cc", "password": "123456",
            "adid": "1234567890123-4276433598049577435", "advertising_id": "TEST-UUID",
            "response": {"data": {"user": {"id": 42}, "token": "old-user-token"}},
        }
        data = {
            "confirmed": True, "environment": "test", "api": "https://api.example.com",
            "web": "https://web.example.com", "workflow": WORKFLOW,
            "fund_amount": 10000, "spin_count": 4, "spin_parallel": 2, "bet_amount": 500,
        }
        first_wave = Barrier(2, timeout=3)
        lock = Lock()
        calls = []
        counts = {}

        def post(url, payload, *_):
            if url == WORKFLOW["fund_url"]:
                return {"code": 0}
            if url.endswith("/v1/user/login"):
                return {"code": 1, "data": {"token": "fresh-user-token", "user": {"money": 10000}}}
            if url.endswith("/v1/gamehall/self_game_url"):
                return {"code": 1, "data": {"url": "https://game.example.com/play"}}
            if url == WORKFLOW["spin_url"]:
                thread_id = get_ident()
                with lock:
                    counts[thread_id] = counts.get(thread_id, 0) + 1
                    number = counts[thread_id]
                    calls.append((thread_id, number, payload["session_id"]))
                if number == 1:
                    first_wave.wait()
                return {"code": 1, "data": {"session_id": f"{thread_id}-{number}"}}
            self.fail(f"Unexpected request: {url}")

        with patch("toolkit.tournament.register", return_value=account), \
             patch("toolkit.tournament._read_admin_password", return_value="admin-password"), \
             patch("toolkit.tournament._admin_login", return_value=("admin-token", "65")), \
             patch("toolkit.tournament._post", side_effect=post):
            result = tournament_account(data)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["spins_done"], 4)
        self.assertEqual(len(counts), 2)
        self.assertEqual(sorted(counts.values()), [2, 2])
        for thread_id, number, session_id in calls:
            self.assertEqual(session_id, "" if number == 1 else f"{thread_id}-1")

    def test_invalid_spin_parallel_is_rejected_before_registration(self):
        data = {
            "confirmed": True, "environment": "test", "api": "https://api.example.com",
            "web": "https://web.example.com", "workflow": WORKFLOW,
            "fund_amount": 10000, "spin_count": 4, "spin_parallel": 6, "bet_amount": 500,
        }
        with patch("toolkit.tournament.register") as registration:
            with self.assertRaisesRegex(ValueError, "每账号下注并发数"):
                tournament_account(data)
        registration.assert_not_called()


if __name__ == "__main__":
    unittest.main()
