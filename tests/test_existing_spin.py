import base64
import io
import json
import threading
import time
import unittest
from unittest.mock import patch

from server import application
from toolkit.tournament import existing_account_spin_events


DATA = {
    "confirmed": True, "api": "https://hdapi.example.com", "web": "https://hdweb.example.com",
    "channel": "test", "mode": "gray_noncompliant", "email": "player@cc.cc",
    "password": "123456", "spin_count": 4, "bet_amount": 100, "parallel": 2,
    "workflow": {
        "spin_url": "https://game.example.com/v1/slot/spin",
        "game_url_path": "/v1/gamehall/self_game_url", "game_id": 100001,
        "bet_game_id": 100001, "game_channel": 1, "game_type": 1,
        "exit_event": "https://res.example.com/back", "cash_event": "https://res.example.com/cash",
        "res_version": "b14d1", "money_type": "SC",
    },
}


class ExistingSpinTests(unittest.TestCase):
    def test_dev_account_can_spin_without_admin_funding(self):
        data = {**DATA, "api": "https://api.dev.example.com", "web": "https://web.dev.example.com",
                "mode": "dev", "channel": "dev", "spin_count": 1, "parallel": 1}
        responses = [
            {"code": 1, "data": {"token": "dev-user-token", "user": {"id": 42, "money": 1000}}},
            {"code": 1, "data": {"url": "https://game.example.com/play"}},
            {"code": 1, "data": {"session_id": "next"}},
        ]
        with patch("toolkit.tournament._post", side_effect=responses) as post:
            events = list(existing_account_spin_events(data))
        self.assertTrue(events[-1]["ok"])
        self.assertEqual(post.call_args_list[0].args[0], "https://api.dev.example.com/v1/user/login")
        self.assertEqual(post.call_args_list[1].args[0], "https://api.dev.example.com/v1/gamehall/self_game_url")
        self.assertEqual(post.call_args_list[2].args[2]["Origin"], "https://web.dev.example.com")

    def test_dev_optional_funding_uses_dev_admin_and_refreshes_login(self):
        data = {**DATA, "api": "https://api.dev.example.com", "web": "https://web.dev.example.com",
                "mode": "dev", "channel": "dev", "spin_count": 1, "parallel": 1,
                "fund_amount": 1000, "workflow": {**DATA["workflow"],
                    "login_url": "https://admin.dev.example.com/api/base/login",
                    "captcha_url": "https://admin.dev.example.com/api/base/captcha",
                    "fund_url": "https://admin.dev.example.com/api/operationManage/user/UpdateUserAccount",
                    "admin_user": "admin", "fund_success_code": 0}}
        responses = [
            {"code": 1, "data": {"token": "first-user-token", "user": {"id": 42, "money": 0}}},
            {"code": 0},
            {"code": 1, "data": {"token": "fresh-user-token", "user": {"id": 42, "money": 1000}}},
            {"code": 1, "data": {"url": "https://game.example.com/play"}},
            {"code": 1, "data": {"session_id": "next"}},
        ]
        with patch("toolkit.tournament._read_admin_password", return_value="secret"), \
             patch("toolkit.tournament._admin_login", return_value=("admin-token", "1")), \
             patch("toolkit.tournament._post", side_effect=responses) as post:
            events = list(existing_account_spin_events(data))
        self.assertTrue(events[-1]["ok"])
        self.assertEqual(post.call_args_list[1].args[0], data["workflow"]["fund_url"])
        self.assertEqual(post.call_args_list[1].args[2]["X-User-Id"], "1")
        self.assertEqual(post.call_args_list[-1].args[1]["token"], "fresh-user-token")

    def test_streams_login_entry_and_each_spin_without_tokens(self):
        calls = []
        spin_threads = set()

        def post(url, payload, headers, stage, client=None):
            calls.append((url, payload, headers))
            if url.endswith("/v1/user/login"):
                return {"code": 1, "data": {"token": "secret-user-token", "user": {"id": 42}}}
            if url.endswith("/self_game_url"):
                return {"code": 1, "data": {"url": "https://game.example.com/play"}}
            spin_threads.add(threading.get_ident())
            time.sleep(0.02)
            return {"code": 1, "data": {"session_id": "next"}}

        with patch("toolkit.tournament._post", side_effect=post):
            events = list(existing_account_spin_events(DATA))
        self.assertEqual(events[0]["message"], "正在登录账号")
        self.assertEqual(events[-1], {"type": "done", "ok": True, "spins_done": 4, "total": 4})
        self.assertEqual(sorted(event["number"] for event in events if event.get("number")), [1, 2, 3, 4])
        self.assertNotIn("secret-user-token", json.dumps(events))
        login_payload = calls[0][1]
        self.assertEqual(login_payload["email"], "player@cc.cc")
        self.assertEqual(login_payload["password"], "e10adc3949ba59abbe56e057f20f883e")
        self.assertEqual(json.loads(base64.b64decode(login_payload["data"]))["adid"], login_payload["oaid"])
        spins = [call for call in calls if call[0].endswith("/v1/slot/spin")]
        self.assertEqual(len(spins), 4)
        self.assertEqual(len(spin_threads), 2)
        self.assertTrue(all(call[1]["token"] == "secret-user-token" for call in spins))
        self.assertTrue(all(call[2]["Origin"] == DATA["web"] for call in spins))

    def test_one_failed_spin_does_not_stop_five_parallel_lanes(self):
        calls = []
        spin_clients = {}

        def post(url, payload, headers, stage, client=None):
            calls.append(url)
            if url.endswith("/v1/user/login"):
                return {"code": 1, "data": {"token": "user-token", "user": {"id": 42, "money": 10000}}}
            if url.endswith("/self_game_url"):
                return {"code": 1, "data": {"url": "https://game.example.com/play"}}
            number = int(stage.split()[1])
            spin_clients.setdefault(threading.get_ident(), set()).add(id(client))
            time.sleep(0.002)
            if number == 1:
                return {"code": 0, "msg": "请求过于频繁"}
            return {"code": 1, "data": {"session_id": f"s{number}"}}

        with patch("toolkit.tournament._post", side_effect=post):
            events = list(existing_account_spin_events({**DATA, "spin_count": 50, "parallel": 5}))
        self.assertEqual(sum(url.endswith("/v1/user/login") for url in calls), 1)
        self.assertEqual(sum(url.endswith("/v1/slot/spin") for url in calls), 50)
        self.assertEqual(len(spin_clients), 5)
        self.assertTrue(all(len(clients) == 1 for clients in spin_clients.values()))
        successes = {event["number"] for event in events if event.get("level") == "success" and event.get("number")}
        self.assertEqual(successes, set(range(2, 51)))
        self.assertTrue(any(event.get("failed_number") == 1 for event in events))
        self.assertEqual(events[-1], {"type": "done", "ok": False, "spins_done": 49, "total": 50})

    def test_login_failure_does_not_spin(self):
        with patch("toolkit.tournament._post", return_value={"code": 2, "data": {}}) as post:
            events = list(existing_account_spin_events(DATA))
        self.assertFalse(events[-1]["ok"])
        self.assertEqual(events[-1]["spins_done"], 0)
        self.assertEqual(post.call_count, 1)

    def test_zero_sc_balance_stops_before_game_or_parallel_bets(self):
        login = {"code": 1, "data": {"token": "user-token", "user": {"id": 721302, "money": 0, "gc": 2000}}}
        with patch("toolkit.tournament._post", return_value=login) as post:
            events = list(existing_account_spin_events({**DATA, "parallel": 5, "spin_count": 5}))
        self.assertFalse(events[-1]["ok"])
        self.assertEqual(events[-1]["spins_done"], 0)
        self.assertEqual(post.call_count, 1)
        self.assertTrue(any("当前 SC 余额：0 分" in event.get("message", "") for event in events))
        self.assertTrue(any("余额不足" in event.get("message", "") for event in events))

    def test_optional_funding_refreshes_balance_before_spin(self):
        workflow = {**DATA["workflow"],
                    "login_url": "https://admin.example.com/api/base/login",
                    "captcha_url": "https://admin.example.com/api/base/captcha",
                    "fund_url": "https://admin.example.com/api/operationManage/user/UpdateUserAccount",
                    "admin_user": "tester"}
        responses = [
            {"code": 1, "data": {"token": "user-token", "user": {"id": 42, "money": 0}}},
            {"code": 0},
            {"code": 1, "data": {"token": "fresh-token", "user": {"id": 42, "money": 1000}}},
            {"code": 1, "data": {"url": "https://game.example.com/play"}},
            {"code": 1, "data": {"session_id": "next"}},
        ]
        with patch("toolkit.tournament._read_admin_password", return_value="secret"), \
             patch("toolkit.tournament._admin_login", return_value=("admin-token", "65")), \
             patch("toolkit.tournament._post", side_effect=responses) as post:
            events = list(existing_account_spin_events({**DATA, "workflow": workflow,
                                                        "fund_amount": 1000, "spin_count": 1, "parallel": 1}))
        self.assertTrue(events[-1]["ok"])
        self.assertEqual(post.call_args_list[1].args[1]["num"], 1000)
        self.assertEqual(post.call_args_list[-1].args[1]["token"], "fresh-token")
        self.assertTrue(any("加钱成功：1000 分" in event.get("message", "") for event in events))

    def test_spin_failure_shows_server_message(self):
        responses = [
            {"code": 1, "data": {"token": "user-token", "user": {"id": 42, "money": 1000}}},
            {"code": 1, "data": {"url": "https://game.example.com/play"}},
            {"code": 0, "msg": "余额不足"},
        ]
        with patch("toolkit.tournament._post", side_effect=responses):
            events = list(existing_account_spin_events({**DATA, "spin_count": 1, "parallel": 1}))
        self.assertFalse(events[-1]["ok"])
        self.assertTrue(any("余额不足" in event.get("message", "") and "code=0" in event.get("message", "") for event in events))

    def test_resume_retries_only_missing_spin_numbers(self):
        data = {**DATA, "spin_count": 2, "parallel": 1,
                "spin_numbers": [3, 6], "display_total": 6}
        responses = [
            {"code": 1, "data": {"token": "user-token", "user": {"id": 42, "money": 1000}}},
            {"code": 1, "data": {"url": "https://game.example.com/play"}},
            {"code": 1, "data": {"session_id": "s3"}},
            {"code": 1, "data": {"session_id": "s6"}},
        ]
        with patch("toolkit.tournament._post", side_effect=responses) as post:
            events = list(existing_account_spin_events(data))
        self.assertEqual(events[-1], {"type": "done", "ok": True, "spins_done": 2, "total": 2})
        self.assertEqual([event["number"] for event in events if event.get("number")], [3, 6])
        self.assertTrue(any("第 3/6 次下注成功" in event.get("message", "") for event in events))
        self.assertEqual(post.call_args_list[3].args[1]["session_id"], "s3")

    def test_resume_rejects_duplicate_spin_numbers(self):
        with self.assertRaisesRegex(ValueError, "待下注序号无效"):
            existing_account_spin_events({**DATA, "spin_count": 2,
                                          "spin_numbers": [3, 3], "display_total": 6})

    def test_stream_route_is_incremental_ndjson(self):
        data = json.dumps(DATA).encode()
        environ = {
            "REQUEST_METHOD": "POST", "PATH_INFO": "/api/tournament/spin-stream",
            "HTTP_ORIGIN": "http://127.0.0.1:8000", "CONTENT_LENGTH": str(len(data)),
            "wsgi.input": io.BytesIO(data),
        }
        captured = {}

        def start_response(status, headers):
            captured.update(status=status, headers=dict(headers))

        with patch("server.existing_account_spin_events", return_value=iter([
            {"type": "log", "message": "第一笔成功"}, {"type": "done", "ok": True},
        ])):
            chunks = list(application(environ, start_response))
        self.assertEqual(captured["status"], "200 OK")
        self.assertEqual(len(chunks), 2)
        self.assertEqual(json.loads(chunks[0])["message"], "第一笔成功")
        self.assertEqual(json.loads(chunks[1])["type"], "done")


if __name__ == "__main__":
    unittest.main()
