import unittest
import socket
import socketserver
import threading
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pymysql

from toolkit.database import _TunnelHandler, _TunnelServer, _database_connection, database_execute


class FakeCursor:
    def __init__(self, fail=False):
        self.fail = fail
        self.current = 0
        self.description = None
        self.rowcount = 1
        self.executed = ""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, text):
        self.executed = text
        if self.fail:
            raise pymysql.MySQLError("simulated failure")

    def nextset(self):
        if self.current:
            return None
        self.current = 1
        self.description = [("changed_rows",)]
        self.rowcount = 1
        return True

    def fetchmany(self, _limit):
        return [{"changed_rows": 1}]


class FakeConnection:
    def __init__(self, fail=False):
        self.cursor_value = FakeCursor(fail)
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self.cursor_value

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


class DatabaseExecutionTests(unittest.TestCase):
    def test_direct_database_connection_skips_ssh_tunnel(self):
        connection = MagicMock()
        data = {"environment": "dev", "use_ssh": False,
                "database": {"host": "95.40.160.251", "port": 3307,
                             "name": "awp_game", "user": "root"}}
        with patch("toolkit.database._read_password", return_value="secret"), \
             patch("toolkit.database.ssh_connect") as ssh, \
             patch("toolkit.database.pymysql.connect", return_value=connection) as connect:
            with _database_connection(data) as opened:
                self.assertIs(opened, connection)
        ssh.assert_not_called()
        self.assertEqual(connect.call_args.kwargs["host"], "95.40.160.251")
        self.assertEqual(connect.call_args.kwargs["port"], 3307)
        self.assertEqual(connect.call_args.kwargs["password"], "secret")
        connection.close.assert_called_once()

    def test_ssh_database_connection_still_uses_tunnel(self):
        connection = MagicMock()
        tunnel = MagicMock()
        tunnel.server_address = ("127.0.0.1", 61234)
        data = {"environment": "dev", "use_ssh": True,
                "ssh": {"host": "ssh.example.com", "user": "root", "port": 22},
                "database": {"host": "127.0.0.1", "port": 3306,
                             "name": "awp_game", "user": "root"}}
        with patch("toolkit.database._read_password", return_value="secret"), \
             patch("toolkit.database.ssh_connect") as ssh, \
             patch("toolkit.database._TunnelServer", return_value=tunnel), \
             patch("toolkit.database.threading.Thread") as thread, \
             patch("toolkit.database.pymysql.connect", return_value=connection) as connect:
            with _database_connection(data):
                pass
        ssh.assert_called_once_with(data["ssh"])
        self.assertEqual(tunnel.target, ("127.0.0.1", 3306))
        self.assertEqual(connect.call_args.kwargs["host"], "127.0.0.1")
        self.assertEqual(connect.call_args.kwargs["port"], 61234)
        thread.return_value.start.assert_called_once()
        tunnel.shutdown.assert_called_once()
        ssh.return_value.close.assert_called_once()

    def test_tunnel_forwards_bytes(self):
        class Echo(socketserver.BaseRequestHandler):
            def handle(self):
                self.request.sendall(self.request.recv(1024))

        class Transport:
            def open_channel(self, _kind, target, _origin, timeout=10):
                return socket.create_connection(target, timeout=timeout)

        with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Echo) as echo:
            echo_thread = threading.Thread(target=echo.serve_forever, daemon=True)
            echo_thread.start()
            with _TunnelServer(("127.0.0.1", 0), _TunnelHandler) as tunnel:
                tunnel.transport = Transport()
                tunnel.target = echo.server_address
                tunnel_thread = threading.Thread(target=tunnel.serve_forever, daemon=True)
                tunnel_thread.start()
                with socket.create_connection(tunnel.server_address, timeout=2) as client:
                    client.settimeout(2)
                    client.sendall(b"hello")
                    self.assertEqual(client.recv(1024), b"hello")
                tunnel.shutdown()
            echo.shutdown()

    def test_confirmation_is_required(self):
        with self.assertRaisesRegex(ValueError, "确认"):
            database_execute({"sql": "SET @uid=xxx;"})

    def test_parameters_and_result_sets(self):
        connection = FakeConnection()

        @contextmanager
        def fake_database(_):
            yield connection

        with patch("toolkit.database._database_connection", fake_database):
            result = database_execute({
                "confirmed": True,
                "sql": "SET @uid=xxx; SELECT @uid AS changed_rows;",
                "parameters": {"uid": "42"},
            })
        self.assertIn("SET @uid=42;", connection.cursor_value.executed)
        self.assertTrue(connection.committed)
        self.assertEqual(result["result_sets"][0]["rows"], [{"changed_rows": 1}])
        self.assertEqual(result["statement_results"][0], {"number": 1, "kind": "change", "affected_rows": 1})
        self.assertEqual(result["statement_results"][1], {"number": 2, "kind": "result", "rows_shown": 1})

    def test_registered_uid_is_bound_into_selected_template_parameter(self):
        connection = FakeConnection()

        @contextmanager
        def fake_database(_):
            yield connection

        with patch("toolkit.database._database_connection", fake_database):
            database_execute({
                "confirmed": True,
                "sql": "SET @bp_user = 724459; SET @bp_tier = 2; "
                       "UPDATE user_battle_pass_daily SET price_tier=@bp_tier WHERE user_id=@bp_user;",
                "parameters": {"bp_user": "725001", "bp_tier": "3"},
            })
        self.assertIn("SET @bp_user = 725001;", connection.cursor_value.executed)
        self.assertIn("SET @bp_tier = 3;", connection.cursor_value.executed)
        self.assertTrue(connection.committed)

    def test_sql_error_rolls_back(self):
        connection = FakeConnection(fail=True)

        @contextmanager
        def fake_database(_):
            yield connection

        with patch("toolkit.database._database_connection", fake_database):
            with self.assertRaisesRegex(ValueError, "SQL 第 1 条语句执行失败，已回滚"):
                database_execute({"confirmed": True, "sql": "SET @uid=xxx;", "parameters": {"uid": "1"}})
        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)


if __name__ == "__main__":
    unittest.main()
