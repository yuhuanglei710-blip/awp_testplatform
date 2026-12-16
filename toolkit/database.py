"""MySQL connections directly or through a configured SSH tunnel."""

from __future__ import annotations

import hashlib
import re
import select
import socketserver
import threading
from contextlib import contextmanager

import pymysql
from pymysql.constants import CLIENT

from .sql_template import SqlTemplate, parse_runtime_parameter, render_sql_template
from .ssh_client import connect as ssh_connect


def _credential_target(environment):
    name = str(environment or "").strip()
    if not name or len(name) > 100:
        raise ValueError("请选择有效的数据库环境")
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:32]
    return "TestTools:DB:" + digest


def database_credential(data):
    """Save a DB password in Windows Credential Manager, never browser storage."""
    import pywintypes
    import win32cred

    target = _credential_target(data.get("environment"))
    action = data.get("action")
    if action == "save":
        secret = str(data.get("secret") or "")
        if not secret or len(secret) > 1024:
            raise ValueError("请输入有效数据库密码")
        try:
            win32cred.CredWrite({
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": target,
                "UserName": "TestTools",
                "CredentialBlob": secret,
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            }, 0)
        except pywintypes.error as error:
            raise ValueError("无法保存数据库密码") from error
    elif action == "delete":
        try:
            win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as error:
            if error.args[0] != 1168:
                raise ValueError("无法删除数据库密码") from error
    else:
        raise ValueError("未知凭据操作")
    return {"saved": action == "save"}


def _read_password(environment):
    import pywintypes
    import win32cred

    try:
        item = win32cred.CredRead(_credential_target(environment), win32cred.CRED_TYPE_GENERIC, 0)
    except pywintypes.error as error:
        if error.args[0] == 1168:
            raise ValueError("请先在数据库连接设置中保存密码") from error
        raise ValueError("无法读取数据库密码") from error
    return item["CredentialBlob"].decode("utf-16-le")


class _TunnelHandler(socketserver.BaseRequestHandler):
    def handle(self):
        channel = self.server.transport.open_channel(
            "direct-tcpip", self.server.target, self.client_address, timeout=10,
        )
        if channel is None:
            return
        try:
            peers = (self.request, channel)
            while True:
                readable, _, _ = select.select(peers, [], [], 30)
                if not readable:
                    break
                for source in readable:
                    chunk = source.recv(65536)
                    if not chunk:
                        return
                    (channel if source is self.request else self.request).sendall(chunk)
        finally:
            channel.close()


class _TunnelServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


@contextmanager
def _database_connection(data):
    config = data.get("database") or {}
    ssh_config = data.get("ssh") or {}
    use_ssh = data.get("use_ssh", True)
    if not isinstance(use_ssh, bool) or not isinstance(config, dict) or (use_ssh and not isinstance(ssh_config, dict)):
        raise ValueError("数据库连接配置无效")
    host = str(config.get("host") or "127.0.0.1").strip()
    name = str(config.get("name") or "").strip()
    user = str(config.get("user") or "").strip()
    try:
        port = int(config.get("port") or 3306)
    except (TypeError, ValueError) as error:
        raise ValueError("数据库端口无效") from error
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:-]*", host) or not 1 <= port <= 65535:
        raise ValueError("数据库主机或端口无效")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_$-]*", name) or not user or len(user) > 128:
        raise ValueError("请填写有效的数据库名称和用户")
    password = _read_password(data.get("environment"))
    ssh = None
    server = None
    connection = None
    try:
        connect_host, connect_port = host, port
        if use_ssh:
            ssh = ssh_connect(ssh_config)
            server = _TunnelServer(("127.0.0.1", 0), _TunnelHandler)
            server.transport = ssh.get_transport()
            server.target = (host, port)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            connect_host, connect_port = "127.0.0.1", server.server_address[1]
        try:
            connection = pymysql.connect(
                host=connect_host, port=connect_port, user=user,
                password=password, database=name, charset="utf8mb4",
                connect_timeout=10, read_timeout=30, write_timeout=30,
                autocommit=False, client_flag=CLIENT.MULTI_STATEMENTS,
                cursorclass=pymysql.cursors.DictCursor,
            )
        except pymysql.MySQLError as error:
            raise ValueError(f"数据库连接失败：{error}") from error
        yield connection
    finally:
        if connection is not None:
            connection.close()
        if server is not None:
            server.shutdown()
            server.server_close()
        if ssh is not None:
            ssh.close()


def database_test(data):
    with _database_connection(data) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT DATABASE() AS db_name, VERSION() AS server_version")
            result = cursor.fetchone()
    return {"connected": True, **result}


def database_execute(data):
    if not data.get("confirmed"):
        raise ValueError("执行 SQL 前需要确认")
    sql = str(data.get("sql") or "")
    if not sql or len(sql) > 200_000:
        raise ValueError("SQL 内容无效或过长")
    values = data.get("parameters") or {}
    if not isinstance(values, dict):
        raise ValueError("SQL 参数无效")
    rendered = render_sql_template(
        SqlTemplate("execute", "execute", sql),
        parameters={name: parse_runtime_parameter(value) for name, value in values.items()},
    )
    result_sets = []
    affected_rows = 0
    statement_count = 0
    statement_results = []
    with _database_connection(data) as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(rendered)
                while True:
                    statement_count += 1
                    if cursor.description:
                        rows = cursor.fetchmany(100)
                        result_sets.append({
                            "columns": [column[0] for column in cursor.description],
                            "rows": rows,
                        })
                        statement_results.append({"number": statement_count, "kind": "result", "rows_shown": len(rows)})
                    elif cursor.rowcount > 0:
                        affected_rows += cursor.rowcount
                        statement_results.append({"number": statement_count, "kind": "change", "affected_rows": cursor.rowcount})
                    else:
                        statement_results.append({"number": statement_count, "kind": "no_change", "affected_rows": 0})
                    if not cursor.nextset():
                        break
            connection.commit()
        except pymysql.MySQLError as error:
            connection.rollback()
            raise ValueError(f"SQL 第 {max(1, statement_count + 1)} 条语句执行失败，已回滚：{error}") from error
    return {
        "statements": statement_count,
        "affected_rows": affected_rows,
        "result_sets": result_sets,
        "statement_results": statement_results,
        "sql": rendered,
    }
