"""Read logcat for one Android application process."""

import re
import subprocess
from queue import Empty, Full, Queue
from threading import Thread

from .api import device_id, device_tool, run_device_tool


PACKAGE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+")


def validate_package(value):
    package = str(value or "").strip()
    if not PACKAGE.fullmatch(package) or len(package) > 255:
        raise ValueError("请输入有效的 Android 应用包名")
    return package


def installed_packages(data):
    serial = device_id(data.get("device", ""))
    output = run_device_tool("android", ["-s", serial, "shell", "pm", "list", "packages", "-3"], timeout=20)
    names = [line.removeprefix("package:").strip() for line in output.splitlines()]
    return {"packages": sorted(name for name in names if PACKAGE.fullmatch(name))}


def log_events(data):
    serial = device_id(data.get("device", ""))
    package = validate_package(data.get("package"))
    try:
        output = run_device_tool("android", ["-s", serial, "shell", "pidof", "-s", package], timeout=10)
    except ValueError as error:
        raise ValueError("未找到运行中的应用，请先在手机上打开该应用") from error
    pid = output.strip()
    if not pid.isdecimal():
        raise ValueError("未找到运行中的应用，请先在手机上打开该应用")

    def events():
        process = subprocess.Popen(
            [*device_tool("android"), "-s", serial, "logcat", "-v", "threadtime", "-T", "200", "--pid", pid],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            encoding="utf-8", errors="replace", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        lines = Queue(maxsize=2000)

        def read_lines():
            for line in process.stdout:
                try:
                    lines.put_nowait(line.rstrip("\r\n"))
                except Full:
                    pass
            try:
                lines.put_nowait(None)
            except Full:
                lines.get_nowait()
                lines.put_nowait(None)

        Thread(target=read_lines, daemon=True).start()
        try:
            yield {"type": "started", "package": package, "pid": pid}
            while True:
                try:
                    line = lines.get(timeout=1)
                except Empty:
                    if process.poll() is not None:
                        yield {"type": "error", "message": "日志读取已结束，请检查设备连接或重新开始"}
                        break
                    yield {"type": "heartbeat"}
                    continue
                if line is None:
                    yield {"type": "error", "message": "日志读取已结束，请检查设备连接或重新开始"}
                    break
                yield {"type": "line", "line": line}
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            process.stdout.close()

    return events()
