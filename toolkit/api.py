"""Local tool operations. Request data is kept in memory or temporary files."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from uuid import uuid4
from dataclasses import asdict
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from .player_tier import build_player_tier_values, calculate_player_tier
from .sql_template import (
    SqlTemplate, parse_runtime_parameter, render_sql_template, template_parameters,
)
from .database import database_credential, database_test, database_execute
from .tournament import (tournament_account, tournament_credential,
                         prepare_registration_funding, fund_registered_account, manage_test_user)
from .ssh_client import connect as ssh_connect, execute as ssh_execute, load_private_key, save_credential
from .ssh_sessions import close_session, open_session, poll_session, send_input
from .distribution_cache import cancel_distribution, finish_distribution, restore_ssh, start_distribution
from .timestamp import offset_timestamp, parse_timestamp
from .test_account import guest_link, register
from .test_interface import send_test_interface
from .environment_config import load_environment_config


def copy_environment_credentials(data):
    """Keep saved Windows credentials usable when an environment is renamed."""
    import pywintypes
    import win32cred

    from .database import _credential_target as database_target
    from .tournament import _credential_target as backend_target

    source = str(data.get("source") or "")
    target = str(data.get("target") or "")
    if source == target:
        raise ValueError("环境名称没有变化")
    copied = {}
    for name, make_target in (("database", database_target), ("backend", backend_target)):
        old, new = make_target(source), make_target(target)
        try:
            credential = win32cred.CredRead(old, win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as error:
            if error.args[0] == 1168:
                copied[name] = False
                continue
            raise ValueError("无法读取原环境的 Windows 凭据") from error
        try:
            win32cred.CredWrite({
                "Type": win32cred.CRED_TYPE_GENERIC, "TargetName": new,
                "UserName": "TestTools", "CredentialBlob": credential["CredentialBlob"],
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            }, 0)
        except pywintypes.error as error:
            raise ValueError("无法复制环境的 Windows 凭据") from error
        copied[name] = True
    return copied




def timestamp(data):
    value = data.get("value") or datetime.now().astimezone().isoformat()
    hours = int(data.get("hours") or 0)
    return asdict(offset_timestamp(value, hours) if hours else parse_timestamp(value))


def player(data):
    current = calculate_player_tier(
        data["charge"], data["withdraw"], int(data["money"]) + int(data["bonus"]),
    )
    if data.get("target"):
        current = build_player_tier_values(
            current, data["target"], player_channel=data["channel"],
            target_vip_level=int(data["vip"]),
        )
    return {**asdict(current), "tier_label": current.tier_label}


def sql(data):
    template = SqlTemplate("preview", "", data["sql"])
    if "parameters" not in data:
        specs = template_parameters(template)
        return {"names": [item["name"] for item in specs], "parameters": specs}
    parameters = {
        name: parse_runtime_parameter(value) for name, value in data["parameters"].items()
    }
    return {"sql": render_sql_template(template, parameters=parameters)}


def run_tool(command, timeout=30, input_text=None):
    input_options = {"stdin": subprocess.DEVNULL} if input_text is None else {"input": input_text}
    result = subprocess.run(
        command, capture_output=True, encoding="utf-8", errors="replace",
        timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        **input_options,
    )
    if result.returncode:
        raise ValueError((result.stderr or result.stdout or "命令执行失败").strip())
    return result.stdout.strip()


def imported_key_directory():
    app_data = os.environ.get("LOCALAPPDATA")
    if not app_data:
        raise ValueError("无法找到当前用户的数据目录")
    return Path(app_data) / "TestTools" / "ssh-keys"


def _imported_key_path(key_id):
    if not isinstance(key_id, str) or not re.fullmatch(r"[0-9a-f]{32}", key_id):
        raise ValueError("无效的私钥编号")
    return imported_key_directory() / key_id


def _imported_key_name(path):
    metadata = path.with_name(path.name + ".json")
    if metadata.is_file() and not metadata.is_symlink():
        try:
            name = json.loads(metadata.read_text(encoding="utf-8")).get("name")
            if isinstance(name, str) and name.strip():
                return name[:80]
        except (OSError, ValueError, AttributeError):
            pass
    return "已导入私钥 " + path.name[:8]


def list_ssh_keys(data):
    directory = imported_key_directory()
    if not directory.is_dir():
        return {"keys": []}
    keys = []
    for path in directory.iterdir():
        if re.fullmatch(r"[0-9a-f]{32}", path.name) and path.is_file() and not path.is_symlink():
            keys.append({"id": path.name, "name": _imported_key_name(path), "path": str(path)})
    keys.sort(key=lambda key: (key["name"].casefold(), key["id"]))
    return {"keys": keys}


def delete_ssh_key(data):
    path = _imported_key_path(data.get("id"))
    if path.is_symlink():
        raise ValueError("不能删除符号链接私钥")
    if not path.is_file():
        raise ValueError("私钥已不存在，请刷新列表")
    path.unlink()
    metadata = path.with_name(path.name + ".json")
    if metadata.is_file() or metadata.is_symlink():
        metadata.unlink()
    return {"deleted": True}


def secure_imported_key(path):
    directory = imported_key_directory()
    if path.parent.resolve() != directory.resolve() or not re.fullmatch(r"[0-9a-f]{32}", path.name):
        return False
    if path.is_symlink():
        raise ValueError("导入的 SSH 私钥不能是符号链接")
    if sys.platform != "win32":
        path.chmod(0o600)
        return True
    import ntsecuritycon
    import win32api
    import win32con
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    user_sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    permissions = win32security.ACL()
    permissions.AddAccessAllowedAce(
        win32security.ACL_REVISION, ntsecuritycon.FILE_ALL_ACCESS, user_sid,
    )
    win32security.SetNamedSecurityInfo(
        str(path), win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
        None, None, permissions, None,
    )
    return True


def import_ssh_key(environ):
    size = int(environ.get("CONTENT_LENGTH") or 0)
    if not 0 < size <= 64 * 1024:
        raise ValueError("SSH 私钥文件大小必须在 1 到 65536 字节之间")
    contents = environ["wsgi.input"].read(size)
    if len(contents) != size or not contents.lstrip().startswith((
        b"-----BEGIN OPENSSH PRIVATE KEY-----",
        b"-----BEGIN RSA PRIVATE KEY-----",
        b"-----BEGIN EC PRIVATE KEY-----",
        b"-----BEGIN DSA PRIVATE KEY-----",
        b"-----BEGIN PRIVATE KEY-----",
        b"-----BEGIN ENCRYPTED PRIVATE KEY-----",
    )):
        raise ValueError("请选择 OpenSSH 或 PEM 格式的私钥文件")
    directory = imported_key_directory()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / uuid4().hex
    raw_name = parse_qs(environ.get("QUERY_STRING") or "", keep_blank_values=True).get("name", [""])[0]
    name = "".join(character for character in raw_name.replace("\\", "/").rsplit("/", 1)[-1]
                   if character.isprintable() and character not in '<>:"|?*').strip()[:80]
    if not name:
        name = "私钥 " + path.name[:8]
    metadata = path.with_name(path.name + ".json")
    with path.open("xb") as key_file:
        key_file.write(contents)
    try:
        secure_imported_key(path)
        try:
            load_private_key(path)
        except ValueError as error:
            if "私钥设有口令" not in str(error):
                raise
        metadata.write_text(json.dumps({"name": name}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        path.unlink(missing_ok=True)
        metadata.unlink(missing_ok=True)
        raise
    return {"id": path.name, "name": name, "path": str(path)}


def host_time(data):
    target = data.get("set_time")
    epoch = parse_timestamp(target).epoch_seconds if target and target != "now" else None
    client = ssh_connect(data)
    try:
        if target:
            epoch = int(datetime.now().timestamp()) if target == "now" else epoch
            try:
                ssh_execute(client, f"date -s @{epoch}")
            except ValueError as error:
                if "Operation not permitted" in str(error) or "Permission denied" in str(error):
                    raise ValueError("SSH 已连接，但该用户没有修改服务器时间的权限。") from error
                raise
        return asdict(parse_timestamp(ssh_execute(client, "date +%s")))
    finally:
        client.close()


def device_tool(platform):
    if platform == "android":
        configured = os.environ.get("ADB_PATH")
        if configured:
            executable = shutil.which(configured)
            if not executable:
                raise ValueError("ADB_PATH 指向的 adb 不可用，请检查该路径。")
            return [executable]
        if sys.platform == "win32":
            bundled = Path(__file__).resolve().parents[1] / "tools" / "platform-tools" / "adb.exe"
            if bundled.is_file():
                return [str(bundled)]
        executable = shutil.which("adb")
        if executable:
            return [executable]
        sdk_paths = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
        if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
            sdk_paths.append(Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk")
        for sdk in filter(None, sdk_paths):
            executable = Path(sdk) / "platform-tools" / ("adb.exe" if sys.platform == "win32" else "adb")
            if executable.is_file():
                return [str(executable)]
        raise ValueError("找不到 adb。请安装 Android SDK Platform-Tools，或将 ADB_PATH 指向 adb 可执行文件后重启工具。")
    if find_spec("tidevice") is None:
        raise ValueError("当前 Python 缺少 iOS 依赖，请按 README 安装 requirements-ios.txt 后重启工具。")
    return [sys.executable, "-X", "utf8", "-m", "tidevice"]


def run_device_tool(platform, args, **options):
    command = [*device_tool(platform), *args]
    try:
        return run_tool(command, **options)
    except ValueError as error:
        if platform == "ios" and sys.platform == "win32" and "WinError 10061" in str(error):
            raise ValueError(
                "无法连接 Apple Mobile Device 服务。请确认 Windows 已安装并打开 Apple Devices（Apple 设备），"
                "用 USB 连接并解锁 iPhone，点按「信任」，确认手机出现在 Apple Devices 中后再刷新。"
            ) from error
        raise


def devices(platform):
    if platform == "ios":
        return [
            {"id": item["udid"], "name": item.get("name") or "iPhone"}
            for item in json.loads(run_device_tool(platform, ["list", "--json"]))
            if item.get("udid")
        ]
    return [
        {"id": fields[0], "name": fields[0]}
        for line in run_device_tool(platform, ["devices"]).splitlines()[1:]
        if len(fields := line.split()) >= 2 and fields[1] == "device"
    ]


def device_id(serial):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:\[\]-]{0,255}", serial):
        raise ValueError("请先选择设备")
    return serial


def open_attribution(platform, data):
    serial = device_id(data["device"])
    url = data["url"].strip()
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("归因链接必须使用 HTTP 或 HTTPS")
    if platform == "android":
        command = "am start -a android.intent.action.VIEW -d " + shlex.quote(url)
        run_device_tool(platform, ["-s", serial, "shell"], input_text=command + "\n")
    else:
        output = run_tool(
            [sys.executable, "-X", "utf8", str(Path(__file__).with_name("ios_safari.py"))],
            timeout=90, input_text=json.dumps({"udid": serial, "url": url}),
        )
        result = json.loads(output)
        if result.get("status") != "opened" or result.get("udid") != serial:
            raise ValueError("Safari 未确认已打开归因链接")
    return {"output": "已打开归因链接"}


def incompatible_android_package(output):
    if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" not in output:
        return None
    match = re.search(r"(?:Existing package|Package) ([A-Za-z_][A-Za-z0-9_.]*) signatures do not match", output)
    if not match:
        return None
    package = match.group(1)
    return package if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+", package) else None


def install(platform, environ):
    query = parse_qs(environ.get("QUERY_STRING", ""))
    serial = device_id(query.get("device", [""])[0])
    replace = query.get("replace_incompatible", ["0"])[0]
    if replace not in {"0", "1"} or (replace == "1" and platform != "android"):
        raise ValueError("无效的安装选项")
    remaining = int(environ.get("CONTENT_LENGTH") or 0)
    if not 0 < remaining <= 4 * 1024**3:
        raise ValueError("安装包大小必须在 0 到 4 GiB 之间")
    with TemporaryDirectory(prefix="local-web-install-") as directory:
        path = Path(directory) / ("app.apk" if platform == "android" else "app.ipa")
        with path.open("wb") as package:
            while remaining:
                chunk = environ["wsgi.input"].read(min(remaining, 1024**2))
                if not chunk:
                    raise ValueError("上传中断")
                package.write(chunk)
                remaining -= len(chunk)
        args = ["-s", serial, "install", "-r", "-d"] if platform == "android" else [
            "-u", serial, "install",
        ]
        try:
            installed = run_device_tool(platform, [*args, str(path)], timeout=600)
            if platform == "android" and "Failure [" in installed:
                raise ValueError(installed)
            return {"output": installed}
        except ValueError as error:
            package_name = incompatible_android_package(str(error)) if platform == "android" else None
            if not package_name:
                raise
            if replace == "0":
                return {"conflict_package": package_name,
                        "output": f"设备上已有签名不兼容的同名应用：{package_name}。"}
            try:
                removed = run_device_tool("android", ["-s", serial, "uninstall", package_name], timeout=120)
                if "Success" not in removed.splitlines():
                    raise ValueError(removed or "设备未确认卸载成功")
            except ValueError as uninstall_error:
                raise ValueError(f"卸载旧包 {package_name} 失败：{uninstall_error}") from uninstall_error
            try:
                installed = run_device_tool("android", [*args, str(path)], timeout=600)
                if "Failure [" in installed or "Success" not in installed.splitlines():
                    raise ValueError(installed or "设备未确认安装成功")
            except ValueError as install_error:
                raise ValueError(f"已卸载旧包 {package_name}，但安装新包失败：{install_error}") from install_error
            return {"output": f"已卸载旧包 {package_name} 并安装新包。\n{installed}",
                    "replaced_package": package_name}


JSON_TOOLS = {
    "/api/environment/config": lambda data: load_environment_config(),
    "/api/test-interface/send": send_test_interface,
    "/api/test-account/guest": guest_link,
    "/api/test-account/register": register,
    "/api/test-account/funding-check": prepare_registration_funding,
    "/api/test-account/fund": fund_registered_account,
    "/api/test-account/admin": manage_test_user,
    "/api/timestamp": timestamp,
    "/api/player": player,
    "/api/sql": sql,
    "/api/sql/database/credential": database_credential,
    "/api/sql/database/test": database_test,
    "/api/sql/execute": database_execute,
    "/api/environment/credentials/copy": copy_environment_credentials,
    "/api/tournament/account": tournament_account,
    "/api/tournament/credential": tournament_credential,
    "/api/host/time": host_time,
    "/api/host/credential": save_credential,
    "/api/distribution/ssh": restore_ssh,
    "/api/distribution/start": start_distribution,
    "/api/distribution/finish": finish_distribution,
    "/api/distribution/cancel": cancel_distribution,
    "/api/host/session/open": open_session,
    "/api/host/session/poll": poll_session,
    "/api/host/session/input": send_input,
    "/api/host/session/close": close_session,
    "/api/host/keys/list": list_ssh_keys,
    "/api/host/keys/delete": delete_ssh_key,
}


def dispatch(path, environ):
    if path == "/api/host/import-key":
        return import_ssh_key(environ)
    if path == "/api/android/packages":
        from .android_logs import installed_packages
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if not 0 < length <= 1024**2:
            raise ValueError("请求内容大小无效")
        return installed_packages(json.loads(environ["wsgi.input"].read(length)))
    for platform in ("android", "ios"):
        if path == f"/api/{platform}/devices":
            return {"devices": devices(platform)}
        if path == f"/api/{platform}/install":
            return install(platform, environ)
    length = int(environ.get("CONTENT_LENGTH") or 0)
    if not 0 < length <= 1024**2:
        raise ValueError("请求内容大小无效")
    data = json.loads(environ["wsgi.input"].read(length))
    if not isinstance(data, dict):
        raise ValueError("请求必须是 JSON 对象")
    for platform in ("android", "ios"):
        if path == f"/api/{platform}/attribution":
            return open_attribution(platform, data)
    return JSON_TOOLS[path](data)


TOOL_ROUTES = frozenset(JSON_TOOLS) | {"/api/host/import-key", "/api/android/packages"} | {
    f"/api/{platform}/{action}"
    for platform in ("android", "ios")
    for action in ("devices", "install", "attribution")
}
