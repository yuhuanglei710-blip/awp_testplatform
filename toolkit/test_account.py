from .environment_config import environment_value
"""Generate test identities and submit registrations for configured environments."""

import base64
import hashlib
import json
import re
import secrets
import string
from http.client import HTTPSConnection, HTTPException
from urllib.parse import quote, urlencode, urlsplit
from uuid import uuid4


WEB_ORIGIN = environment_value("https://web.dev.example.com")
PASSWORD = "123456"


def identity():
    return str(uuid4()).upper(), f"{secrets.randbelow(9 * 10**12) + 10**12}-4276433598049577435"


def attribution(adid, mode="dev"):
    network = "AllwinplayOrganicWeb" if mode == "gray_ios" else "test kaifa2"
    return {
        "network": network, "trackerName": network, "trackerToken": "19huppx7",
        "adid": adid, "campaign": "", "creative": "", "costType": "", "costCurrency": "",
        "costAmount": 0,
    }


def https_origin(value):
    try:
        url = urlsplit(value.strip())
        host = url.hostname
        port = url.port
    except (AttributeError, ValueError) as error:
        raise ValueError("请输入有效的 HTTPS 域名") from error
    if (url.scheme != "https" or not host
            or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host)
            or url.netloc.lower() != (host if port is None else f"{host}:{port}")
            or port == 0 or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("请输入 HTTPS 域名，可带端口，例如 https://web.example.com")
    return f"https://{url.netloc.lower()}"


def channel_code(data):
    channel = data.get("channel", "dev")
    if not isinstance(channel, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", channel):
        raise ValueError("渠道只支持字母、数字、下划线和短横线")
    return channel


def link_mode(data):
    mode = data.get("mode", "dev")
    if mode not in ("dev", "gray_ios", "gray_noncompliant", "production"):
        raise ValueError("请选择有效的链接类型")
    return mode


def guest_link(data):
    web_origin = https_origin(data.get("web", WEB_ORIGIN))
    mode = link_mode(data)
    advertising_id, adid = identity()
    query = {
        "channel": channel_code(data),
        "isWebView": "false" if mode == "gray_ios" else "true", "platform": "android",
        "adjustInfo": json.dumps({
            "appToken": "laj4gxy136dc", "needsCost": True, "environment": "production",
            "attribution": attribution(adid, mode),
        }),
        "deviceInfo": json.dumps({
            "advertising_id": advertising_id, "mobileCountry": "US", "brand": "iPhone XR",
            "osVersion": "18.1.1", "deviceId": {
                "gray_ios": "54545454548775454878",
                "gray_noncompliant": "aaaaaaaaaaa",
            }.get(mode, "25E12A0-9EC5-00E9D266bbbb"),
            "countryCode": "US", "localeIdentifier": "zh_US", "phoneZone": "",
            "language": "en", "appVersion": "1.0.2", "openVpn": 1, "simCarrier": "", "sign": "",
        }),
    }
    if mode != "production":
        query = {"v": "12112", **query}
    return {
        "url": f"{web_origin}/?{urlencode(query, quote_via=quote)}",
        "advertising_id": advertising_id, "adid": adid,
    }


def decode_registration_response(details):
    if not isinstance(details, dict):
        return details

    decoded = dict(details)
    for field in ("data", "msg"):
        value = decoded.get(field)
        if not isinstance(value, str) or not value:
            continue
        try:
            raw = base64.b64decode(value, validate=True)
            message = raw.decode("utf-8")
        except ValueError:
            continue
        if field == "data":
            try:
                decoded[field] = json.loads(message)
            except ValueError:
                continue
        elif message.isprintable():
            decoded[field] = message
    return decoded


def register(data):
    web_origin = https_origin(data.get("web", WEB_ORIGIN))
    mode = link_mode(data)
    default_api = {
        "dev": environment_value("https://api.dev.example.com"),
        "gray_ios": environment_value("https://hdapi.dev.example.com"),
        "gray_noncompliant": environment_value("https://hdapi.dev.example.com"),
        "production": environment_value("https://api.prod.example.com"),
    }[mode]
    api_url = https_origin(data.get("api", default_api))
    known_apis = {environment_value("https://api.dev.example.com"), environment_value("https://hdapi.dev.example.com"), environment_value("https://api.prod.example.com")}
    if api_url in known_apis and api_url != default_api:
        raise ValueError(f"当前环境的注册接口应为 {default_api}，请检查环境配置")
    api_origin = urlsplit(api_url)
    registration_url = api_url + "/v1/user/register"
    advertising_id, adid = identity()
    letters = "".join(secrets.choice(string.ascii_lowercase) for _ in range(4))
    email = data.get("email") or f"{letters}{secrets.randbelow(100):02d}@cc.cc"
    if not isinstance(email, str) or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("请输入有效邮箱")
    verify_code = data.get("verify_code") or ""
    if not isinstance(verify_code, str):
        raise ValueError("验证码格式无效")
    account = {
        "email": email, "password": PASSWORD, "advertising_id": advertising_id, "adid": adid,
        "registration_url": registration_url,
    }
    platform = data.get("platform", "android")
    if platform not in ("android", "ios"):
        raise ValueError("请选择 Android 或 iOS 注册平台")
    password_hash = hashlib.md5(PASSWORD.encode("ascii")).hexdigest()
    payload = {
        "oaid": adid, "email": email, "password": password_hash,
        "confirm_password": password_hash, "verify_code": verify_code, "platform": 3 if platform == "ios" else 2,
        "channel_code": "", "distribution_channel": channel_code(data), "user_agent": "",
        "ip_json": json.dumps({
            "ip": "2604:9cc0:1c7c::a", "regionName": "Washington", "countryCode": "US",
            "city": "Seattle", "country": "United States of America",
        }),
        "entered_code": "", "leisure_game_import_token": "", "country": "US",
        "province": "Washington", "city": "Seattle", "phone_model": "iPhone XR",
        "phone_os_version": "18.1.1", "advertising_id": advertising_id,
        "adjust_info": json.dumps(attribution(adid, mode)),
        "area_limit": {
            "language": "en", "isp": "", "device_country": "US", "ip_country": "US",
            "ip_city": "Seattle", "ip_province": "Washington", "vpn": 1, "zone_info": "",
        },
    }
    connection = HTTPSConnection(api_origin.netloc, timeout=15)
    try:
        connection.request("POST", "/v1/user/register", json.dumps(payload), {
            "Content-Type": "application/json", "Accept": "application/json",
            "Origin": web_origin, "Referer": web_origin + "/",
        })
        response = connection.getresponse()
        body = response.read(65537)
    except (OSError, HTTPException) as error:
        return {**account, "error": f"未能确认注册结果（{type(error).__name__}）"}
    finally:
        connection.close()
    if len(body) > 65536:
        return {**account, "error": f"注册接口响应过大（HTTP {response.status}）"}
    try:
        details = json.loads(body)
    except ValueError:
        details = body.decode("utf-8", errors="replace")
    return {
        **account, "status": response.status, "response": decode_registration_response(details),
    }
