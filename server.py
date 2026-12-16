"""Serve the built Vue app and local API on loopback."""

import argparse
import json
import re
import socket
import subprocess
import webbrowser
from mimetypes import guess_type
from pathlib import Path
from socketserver import ThreadingMixIn
from threading import Thread
from urllib.parse import urlsplit
from wsgiref.simple_server import WSGIServer, make_server

from toolkit.api import TOOL_ROUTES, dispatch
from toolkit.android_logs import log_events
from toolkit.distribution_cache import CACHE_DIR, upload_distribution_chunk
from toolkit.tournament import existing_account_spin_events


DIST = Path(__file__).resolve().parent / "frontend" / "dist"


class LocalServer(ThreadingMixIn, WSGIServer):
    multithread = True
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


ALLOWED_ORIGINS = {"http://127.0.0.1:8000", "http://127.0.0.1:5173"}


def application(environ, start_response):
    method = environ["REQUEST_METHOD"]
    path = environ["PATH_INFO"]
    headers = []

    if path.startswith("/distribution-cache/") and method in {"GET", "HEAD"}:
        name = path.removeprefix("/distribution-cache/")
        if re.fullmatch(r"manifest\.json|[0-9]+\.(?:apk|ipa)", name):
            target = CACHE_DIR / name
            if target.is_file():
                start_response("200 OK", [
                    ("Content-Type", "application/json" if name == "manifest.json" else "application/octet-stream"),
                    ("Content-Length", str(target.stat().st_size)),
                    ("Cache-Control", "no-store"),
                ])
                if method == "HEAD":
                    return []
                return environ["wsgi.file_wrapper"](target.open("rb"), 1024**2)
        start_response("404 Not Found", [("Content-Length", "0")])
        return []

    if path == "/api/distribution/chunk":
        headers.append(("Cache-Control", "no-store"))
        content_type = "application/json"
        if method != "POST":
            status, result = "405 Method Not Allowed", {"error": "请使用 POST"}
        elif environ.get("HTTP_ORIGIN") not in ALLOWED_ORIGINS:
            status, result = "403 Forbidden", {"error": "请从本地页面访问工具"}
        else:
            try:
                result = upload_distribution_chunk(environ)
                status = "200 OK"
            except (OSError, ValueError, TypeError, KeyError) as error:
                status, result = "400 Bad Request", {"error": str(error)}
        body = json.dumps(result, ensure_ascii=False).encode("utf-8")
    elif path in {"/api/tournament/spin-stream", "/api/android/log-stream"}:
        headers.append(("Cache-Control", "no-store"))
        content_type = "application/json"
        if method != "POST":
            status, result = "405 Method Not Allowed", {"error": "请使用 POST"}
            headers.append(("Allow", "POST"))
        elif environ.get("HTTP_ORIGIN") not in ALLOWED_ORIGINS:
            status, result = "403 Forbidden", {"error": "请从本地页面访问工具"}
        else:
            try:
                length = int(environ.get("CONTENT_LENGTH") or 0)
                if not 0 < length <= 1024**2:
                    raise ValueError("请求内容大小无效")
                data = json.loads(environ["wsgi.input"].read(length))
                if not isinstance(data, dict):
                    raise ValueError("请求必须是 JSON 对象")
                stream = (log_events(data) if path == "/api/android/log-stream"
                          else existing_account_spin_events(data))
            except (ValueError, KeyError, TypeError) as error:
                status, result = "400 Bad Request", {"error": str(error)}
            else:
                start_response("200 OK", [
                    *headers, ("Content-Type", "application/x-ndjson; charset=utf-8"),
                    ("X-Accel-Buffering", "no"),
                ])
                return (json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n" for event in stream)
        body = json.dumps(result, ensure_ascii=False).encode("utf-8")
    elif path in TOOL_ROUTES:
        headers.append(("Cache-Control", "no-store"))
        content_type = "application/json"
        if method != "POST":
            status, result = "405 Method Not Allowed", {"error": "请使用 POST"}
            headers.append(("Allow", "POST"))
        elif environ.get("HTTP_ORIGIN") not in ALLOWED_ORIGINS:
            status, result = "403 Forbidden", {"error": "请从本地页面访问工具"}
        else:
            try:
                result = dispatch(path, environ)
                status = "200 OK"
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError,
                    subprocess.TimeoutExpired) as error:
                status, result = "400 Bad Request", {"error": str(error)}
        body = json.dumps(result, ensure_ascii=False, default=str).encode("utf-8")
    elif path == "/api/health" and method in {"GET", "HEAD"}:
        status, content_type, body = "200 OK", "application/json", b'{"status":"ok"}'
    elif path.startswith("/api/"):
        status, content_type = "404 Not Found", "application/json"
        body = '{"error":"未知接口，请刷新页面或更新本地工具"}'.encode("utf-8")
    elif method not in {"GET", "HEAD"}:
        status, content_type, body = "405 Method Not Allowed", "text/plain", b"Method not allowed"
        headers.append(("Allow", "GET, HEAD"))
    else:
        dist = DIST.resolve()
        requested = "index.html" if path == "/" else path.lstrip("/")
        target = (dist / requested).resolve()
        if target.is_relative_to(dist) and target.is_file():
            status = "200 OK"
            content_type = guess_type(target.name)[0] or "application/octet-stream"
            body = target.read_bytes()
        else:
            status, content_type, body = "404 Not Found", "text/plain", b"Not found"

    headers.extend([
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
    ])
    start_response(status, headers)
    return [body] if method != "HEAD" else []


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--open-browser", action="store_true")
    parser.add_argument("--origin", help="External HTTP or HTTPS origin of the reverse proxy")
    args = parser.parse_args()
    if args.origin:
        origin = urlsplit(args.origin.rstrip("/"))
        if (origin.scheme not in ("http", "https") or not origin.hostname or origin.username
                or origin.password or origin.path or origin.query or origin.fragment):
            parser.error("--origin requires an HTTP or HTTPS origin without a path")
        ALLOWED_ORIGINS.add(f"{origin.scheme}://{origin.netloc}")
    try:
        server = make_server("127.0.0.1", 8000, application, server_class=LocalServer)
    except OSError as error:
        raise SystemExit("8000 端口已被占用。请关闭旧的本地测试工具窗口后重新运行 start.bat。") from error
    with server:
        url = "http://127.0.0.1:8000"
        print(url, flush=True)
        if args.open_browser:
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
