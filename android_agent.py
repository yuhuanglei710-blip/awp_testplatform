"""Loopback-only Android companion for the hosted test tools page."""

import argparse
from urllib.parse import urlsplit
from wsgiref.simple_server import make_server

from server import LocalServer, application

ANDROID_ROUTES = frozenset(
    "/api/android/" + action for action in ("devices", "packages", "install", "attribution", "log-stream")
)


def android_application(allowed_origin):
    def handle(environ, start_response):
        path = environ["PATH_INFO"]
        if path not in ANDROID_ROUTES:
            start_response("404 Not Found", [("Content-Length", "0")])
            return []
        if environ.get("HTTP_ORIGIN") != allowed_origin:
            start_response("403 Forbidden", [("Content-Length", "0")])
            return []
        cors = [("Access-Control-Allow-Origin", allowed_origin), ("Vary", "Origin")]
        if environ["REQUEST_METHOD"] == "OPTIONS":
            cors += [
                ("Access-Control-Allow-Methods", "POST"),
                ("Access-Control-Allow-Headers", "Content-Type"),
                ("Access-Control-Allow-Private-Network", "true"),
            ]
            start_response("204 No Content", cors)
            return []
        if environ["REQUEST_METHOD"] != "POST":
            start_response("405 Method Not Allowed", cors + [("Allow", "POST, OPTIONS")])
            return []
        request = {**environ, "HTTP_ORIGIN": "http://127.0.0.1:8000"}
        return application(request, lambda status, headers, *args: start_response(status, headers + cors, *args))

    return handle


def main():
    parser = argparse.ArgumentParser(description="Android local agent")
    parser.add_argument("--origin", required=True, help="HTTP or HTTPS origin of the hosted tool page")
    args = parser.parse_args()
    url = urlsplit(args.origin.rstrip("/"))
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
        parser.error("--origin requires an HTTP or HTTPS origin, e.g. https://tools.example.com")
    origin = f"{url.scheme}://{url.netloc}"
    with make_server("127.0.0.1", 8765, android_application(origin), server_class=LocalServer) as server:
        print(f"Android agent listening on http://127.0.0.1:8765 for {origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
