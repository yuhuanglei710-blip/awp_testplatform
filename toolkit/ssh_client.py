"""Built-in SSH access for the local host-time tool."""

import base64
import binascii
import io
import os
import re
import socket
import struct
import textwrap
import time
from pathlib import Path
from threading import Lock

import paramiko
from cryptography.hazmat.primitives import serialization


_known_hosts_lock = Lock()
_connection_id = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z", re.I)


def _credential_target(connection_id):
    if not _connection_id.fullmatch(str(connection_id or "")):
        raise ValueError("请先保存 SSH 连接")
    return "TestTools:SSH:" + connection_id.lower()


def save_credential(data):
    """Keep SSH passwords and key passphrases out of browser storage."""
    import pywintypes
    import win32cred

    target = _credential_target(data.get("id"))
    action = data.get("action")
    if action == "save":
        secret = str(data.get("secret") or "")
        if not secret or len(secret) > 1024:
            raise ValueError("请输入有效的 SSH 密码或私钥口令")
        try:
            win32cred.CredWrite({
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": target,
                "UserName": "TestTools",
                "CredentialBlob": secret,
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            }, 0)
        except pywintypes.error as error:
            raise ValueError("无法保存 SSH 凭据，请检查 Windows 凭据管理器") from error
    elif action == "delete":
        try:
            win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as error:
            if error.args[0] != 1168:
                raise ValueError("无法删除 Windows 中保存的 SSH 凭据") from error
    else:
        raise ValueError("未知凭据操作")
    return {"saved": True}


def _read_credential(connection_id):
    if not connection_id:
        return None
    import pywintypes
    import win32cred

    try:
        stored = win32cred.CredRead(_credential_target(connection_id), win32cred.CRED_TYPE_GENERIC, 0)
    except pywintypes.error as error:
        if error.args[0] == 1168:
            return None
        raise ValueError("无法读取 Windows 中保存的 SSH 凭据") from error
    return stored["CredentialBlob"].decode("utf-16-le")


def _field(data, offset):
    if offset + 4 > len(data):
        raise ValueError("私钥格式无效")
    length = struct.unpack_from(">I", data, offset)[0]
    end = offset + 4 + length
    if end > len(data):
        raise ValueError("私钥格式无效")
    return data[offset + 4:end], end


def _pack(value):
    return struct.pack(">I", len(value)) + value


def _repair_ecdsa_mpint(raw):
    """Repair a missing positive sign byte in one legacy OpenSSH ECDSA key."""
    lines = raw.splitlines()
    if len(lines) < 3 or lines[0] != b"-----BEGIN OPENSSH PRIVATE KEY-----" or lines[-1] != b"-----END OPENSSH PRIVATE KEY-----":
        raise ValueError("私钥格式无效")
    blob = base64.b64decode(b"".join(lines[1:-1]), validate=True)
    magic = b"openssh-key-v1\0"
    if not blob.startswith(magic):
        raise ValueError("私钥格式无效")
    pos = len(magic)
    cipher, pos = _field(blob, pos)
    kdf, pos = _field(blob, pos)
    _, pos = _field(blob, pos)
    if cipher != b"none" or kdf != b"none" or blob[pos:pos + 4] != b"\0\0\0\1":
        raise ValueError("私钥格式无效")
    pos += 4
    public, pos = _field(blob, pos)
    private, pos = _field(blob, pos)
    if pos != len(blob) or len(private) < 8 or private[:4] != private[4:8]:
        raise ValueError("私钥格式无效")
    inner = 8
    algorithm, inner = _field(private, inner)
    curve, inner = _field(private, inner)
    point, inner = _field(private, inner)
    scalar_start = inner
    scalar, inner = _field(private, inner)
    comment, inner = _field(private, inner)
    if (algorithm != b"ecdsa-sha2-nistp256" or curve != b"nistp256" or
            len(scalar) != 32 or not scalar[0] & 128 or
            private[inner:] != bytes(range(1, len(private) - inner + 1))):
        raise ValueError("私钥格式无效")
    expected_public = _pack(algorithm) + _pack(curve) + _pack(point)
    if public != expected_public:
        raise ValueError("私钥格式无效")
    fixed = private[:scalar_start] + _pack(b"\0" + scalar) + _pack(comment)
    fixed += bytes(range(1, 8 - len(fixed) % 8 + 1))
    corrected = blob[:pos - len(private) - 4] + _pack(fixed)
    body = "\n".join(textwrap.wrap(base64.b64encode(corrected).decode("ascii"), 70))
    encoded = ("-----BEGIN OPENSSH PRIVATE KEY-----\n" + body +
               "\n-----END OPENSSH PRIVATE KEY-----\n")
    key = serialization.load_ssh_private_key(encoded.encode("ascii"), password=None)
    actual_public = base64.b64decode(key.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH,
    ).split()[1])
    if actual_public != public:
        raise ValueError("私钥公钥不匹配")
    return paramiko.ECDSAKey.from_private_key(io.StringIO(encoded))


def load_private_key(path, passphrase=None):
    key_path = Path(str(path or "").strip().strip('"'))
    if not key_path.is_file():
        raise ValueError("SSH 私钥文件不存在，请重新选择")
    try:
        size = key_path.stat().st_size
    except PermissionError as error:
        raise ValueError("当前用户无法读取 SSH 私钥文件") from error
    if not 0 < size <= 65536:
        raise ValueError("SSH 私钥文件大小无效")
    try:
        password = passphrase.encode("utf-8") if isinstance(passphrase, str) else passphrase
        return paramiko.PKey.from_path(key_path, password=password)
    except PermissionError as error:
        raise ValueError("当前用户无法读取 SSH 私钥文件") from error
    except TypeError as error:
        if passphrase:
            try:
                return load_private_key(key_path)
            except ValueError:
                pass
        if not passphrase and "password" in str(error).lower():
            raise ValueError("私钥设有口令，请在连接设置中填写") from error
        raise ValueError("私钥格式无效，请检查私钥口令和文件") from error
    except paramiko.PasswordRequiredException as error:
        raise ValueError("私钥设有口令，请在连接设置中填写") from error
    except (ValueError, paramiko.SSHException) as error:
        if passphrase:
            try:
                return load_private_key(key_path)
            except ValueError:
                raise ValueError("无法解锁私钥，请检查私钥口令") from error
        try:
            return _repair_ecdsa_mpint(key_path.read_bytes())
        except (ValueError, binascii.Error, paramiko.SSHException) as repair_error:
            raise ValueError("私钥格式无效，请重新选择正确的文件") from repair_error


def _known_hosts_path():
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "TestTools"
    root.mkdir(parents=True, exist_ok=True)
    path = root / "known_hosts"
    path.touch(exist_ok=True)
    return path


def _host_target(data):
    host = str(data.get("host") or "").strip()
    try:
        port = int(data.get("port") or 22)
    except (TypeError, ValueError) as error:
        raise ValueError("请检查 SSH 端口") from error
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:-]*", host):
        raise ValueError("请输入有效主机名或 IP")
    if not 1 <= port <= 65535:
        raise ValueError("请检查 SSH 端口")
    return host, port, host if port == 22 else f"[{host}]:{port}"


def connect(data):
    host, port, alias = _host_target(data)
    user = str(data.get("user") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", user):
        raise ValueError("请检查 SSH 用户名及端口")
    auth_type = data.get("auth_type") or "key"
    secret = _read_credential(data.get("id"))
    if auth_type == "key":
        if not data.get("key_path"):
            raise ValueError("请在连接设置中选择 SSH 私钥文件")
        key = load_private_key(data["key_path"], secret)
        password = None
    elif auth_type == "password":
        if not secret:
            raise ValueError("请在连接设置中填写 SSH 密码并保存")
        key, password = None, secret
    else:
        raise ValueError("请选择有效的 SSH 认证方式")

    last_error = None
    refreshed_key = False
    for delay in (0, 0.5, 1.5, 2.5):
        if delay:
            time.sleep(delay)
        client = paramiko.SSHClient()
        try:
            # Keep host records local to this tool. First use and key rotation
            # are handled automatically for this internal utility.
            with _known_hosts_lock:
                client.load_host_keys(str(_known_hosts_path()))
                client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                client.connect(
                    hostname=host, port=port, username=user, password=password, pkey=key,
                    allow_agent=False, look_for_keys=False, timeout=8, auth_timeout=10,
                    banner_timeout=15,
                )
            return client
        except paramiko.BadHostKeyException as error:
            client.close()
            if refreshed_key:
                raise ValueError("SSH 主机密钥持续变化，请检查服务器地址") from error
            with _known_hosts_lock:
                path = _known_hosts_path()
                keys = paramiko.HostKeys()
                keys.load(str(path))
                if alias in keys:
                    del keys[alias]
                    keys.save(str(path))
            refreshed_key = True
            continue
        except paramiko.AuthenticationException as error:
            client.close()
            raise ValueError("SSH 认证失败，请检查私钥或密码是否与服务器匹配") from error
        except (paramiko.SSHException, EOFError, socket.timeout, OSError) as error:
            client.close()
            last_error = error
    raise ValueError(f"SSH 连接失败：{last_error}") from last_error


def execute(client, command):
    try:
        _, stdout, stderr = client.exec_command(command, timeout=15)
        output = stdout.read().decode("utf-8", errors="replace").strip()
        error = stderr.read().decode("utf-8", errors="replace").strip()
        if stdout.channel.recv_exit_status():
            raise ValueError(error or output or "远程命令执行失败")
        return output
    except (paramiko.SSHException, EOFError, socket.timeout, OSError) as error:
        raise ValueError(f"SSH 命令执行失败：{error}") from error
