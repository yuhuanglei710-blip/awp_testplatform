from .environment_config import environment_value
"""Send an interface template request to a built-in API environment."""

import re

import requests

API_ORIGINS = {
    environment_value("https://api.dev.example.com"),
    environment_value("https://hdapi.dev.example.com"),
    environment_value("https://api.prod.example.com"),
}
RESPONSE_LIMIT = 256 * 1024


def send_test_interface(data):
    origin, path, method = data.get("origin"), data.get("path"), data.get("method")
    if not isinstance(origin, str) or origin not in API_ORIGINS:
        raise ValueError("请选择内置 API 环境。")
    if not isinstance(path, str) or not re.fullmatch(r"/(?!/)[A-Za-z0-9._~/%-]+", path):
        raise ValueError("接口路径无效。")
    params = data.get("parameters")
    if method not in ("GET", "POST") or not isinstance(params, dict) or any(
        not isinstance(value, str) for value in params.values()
    ):
        raise ValueError("请求方法或参数无效。")
    options = {"params": params} if method == "GET" else {"json": params}
    try:
        with requests.request(method, origin + path, **options, allow_redirects=False,
                              timeout=(5, 15), stream=True) as response:
            body = bytearray()
            for chunk in response.iter_content(8192):
                body.extend(chunk)
                if len(body) > RESPONSE_LIMIT:
                    break
            return {
                "status": response.status_code,
                "body": body[:RESPONSE_LIMIT].decode(response.encoding or "utf-8", errors="replace"),
                "truncated": len(body) > RESPONSE_LIMIT,
            }
    except (requests.RequestException, LookupError) as error:
        raise ValueError(f"接口请求失败：{type(error).__name__}") from error
