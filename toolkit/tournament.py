"""Create a test account, fund it, then place a configured number of spins."""

from __future__ import annotations

from .environment_config import environment_value

import base64
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event, Lock
from urllib.parse import urlsplit
from uuid import uuid4

import requests

from .test_account import attribution, channel_code, decode_registration_response, https_origin, identity, link_mode, register


def _url(value, label):
    value = str(value or "").strip()
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or not parts.path:
        raise ValueError(f"请配置有效的 {label} HTTPS 地址")
    return value


def _origin_from_url(value):
    parts = urlsplit(value)
    return f"{parts.scheme}://{parts.netloc}"


def _validate_funding_endpoints(api, fund_url, login_url, captcha_url):
    origins = {_origin_from_url(url) for url in (fund_url, login_url, captcha_url)}
    if len(origins) != 1:
        raise ValueError("后台登录、验证码和加钱接口必须属于同一域名")
    expected = {
        environment_value("https://api.dev.example.com"): environment_value("https://admin.dev.example.com"),
        environment_value("https://hdapi.dev.example.com"): environment_value("https://hdadmin.dev.example.com"),
    }.get(api)
    if expected and origins != {expected}:
        raise ValueError(f"当前环境的后台加钱接口应使用 {expected}")


def _credential_target(environment):
    name = str(environment or "").strip()
    if not name or len(name) > 100:
        raise ValueError("请选择有效环境")
    return "TestTools:Tournament:" + hashlib.sha256(name.encode()).hexdigest()[:32]


def tournament_credential(data):
    import pywintypes
    import win32cred

    target = _credential_target(data.get("environment"))
    action = data.get("action")
    if action == "save":
        secret = str(data.get("secret") or "")
        if not secret or len(secret) > 4096:
            raise ValueError("请输入有效后台密码")
        try:
            win32cred.CredWrite({
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": target,
                "UserName": "TestTools",
                "CredentialBlob": secret,
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            }, 0)
        except pywintypes.error as error:
            raise ValueError("无法保存后台密码") from error
    elif action == "delete":
        try:
            win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as error:
            if error.args[0] != 1168:
                raise ValueError("无法删除后台密码") from error
    else:
        raise ValueError("未知凭据操作")
    return {"saved": action == "save"}


def _read_admin_password(environment):
    import pywintypes
    import win32cred

    try:
        item = win32cred.CredRead(_credential_target(environment), win32cred.CRED_TYPE_GENERIC, 0)
    except pywintypes.error as error:
        if error.args[0] == 1168:
            raise ValueError("请先保存后台登录密码") from error
        raise ValueError("无法读取后台登录密码") from error
    return item["CredentialBlob"].decode("utf-16-le")


def _admin_login(config, password):
    login_url = _url(config.get("login_url"), "后台登录接口")
    captcha_url = _url(config.get("captcha_url"), "后台验证码接口")
    username = str(config.get("admin_user") or "").strip()
    if not username:
        raise ValueError("请配置后台用户名")
    origin = _origin_from_url(login_url)
    headers = {"Origin": origin, "Referer": origin + "/", "Accept": "application/json"}
    captcha = _post(captcha_url, {}, headers, "后台验证码")
    captcha_data = captcha.get("data") or {}
    if not isinstance(captcha_data, dict):
        raise ValueError("后台验证码响应格式无效")
    if captcha_data.get("openCaptcha"):
        raise ValueError("后台要求图形验证码，请先在后台网页完成登录")
    login = _post(login_url, {
        "username": username, "password": password, "captcha": "",
        "captchaId": captcha_data.get("captchaId") or "", "openCaptcha": False,
    }, headers, "后台登录")
    login_data = login.get("data") if isinstance(login.get("data"), dict) else {}
    token = login.get("token") or login.get("x-token") or login_data.get("token") or login_data.get("x-token")
    if not isinstance(token, str) or not token:
        if login.get("msg") or login.get("message"):
            raise ValueError(_business_failure(login, "后台登录"))
        raise ValueError("后台登录未返回 Token")
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        user_id = str(claims.get("ID") or claims.get("id") or "")
    except (IndexError, ValueError, TypeError):
        user_id = ""
    if not user_id:
        raise ValueError("后台 Token 缺少用户 ID")
    return token, user_id


_funding_tokens = {}
_funding_tokens_lock = Lock()


def _funding_context(data):
    api = https_origin(data.get("api"))
    config = data.get("workflow") or {}
    if not isinstance(config, dict):
        raise ValueError("后台加钱配置无效")
    fund_url = _url(config.get("fund_url"), "后台加钱接口")
    login_url = _url(config.get("login_url"), "后台登录接口")
    captcha_url = _url(config.get("captcha_url"), "后台验证码接口")
    _validate_funding_endpoints(api, fund_url, login_url, captcha_url)
    environment = str(data.get("environment") or "").strip()
    _credential_target(environment)
    key = (environment, fund_url, login_url, captcha_url, str(config.get("admin_user") or ""))
    return config, fund_url, environment, key


def _funding_auth(config, environment, key):
    with _funding_tokens_lock:
        saved = _funding_tokens.get(key)
        if saved and saved[2] > time.time():
            return saved[:2]
        token, user_id = _admin_login(config, _read_admin_password(environment))
        _funding_tokens[key] = (token, user_id, time.time() + 600)
        return token, user_id


def _find_funding_approval(origin, headers, payload, success_code):
    matches = []
    for page in range(1, 6):
        response = _post(origin + "/api/operationManage/approval/list", {
            "op_type": 9, "status": 0, "op_user_name": "", "page": page, "page_size": 20,
        }, headers, "查询待审核记录")
        data = response.get("data")
        rows = data.get("list") if isinstance(data, dict) else None
        if str(response.get("code")) != str(success_code) or not isinstance(rows, list):
            raise ValueError("待审核列表响应无效")
        for row in rows:
            if (not isinstance(row, dict) or row.get("op_type") != 9 or row.get("status") != 0
                    or str(row.get("op_user_id")) != str(headers["X-User-Id"])):
                continue
            params = row.get("op_params")
            if isinstance(params, str):
                try:
                    params = json.loads(params)
                except ValueError:
                    continue
            if isinstance(params, dict) and all(params.get(key) == value for key, value in payload.items()):
                matches.append(_positive_int(row.get("id"), "审核单 ID", 10**12))
        if len(rows) < 20:
            break
    unique = set(matches)
    if len(unique) != 1:
        raise ValueError("未找到唯一匹配的待审核单")
    return unique.pop()


def _submit_funding(url, payload, headers, success_code, auto_approve):
    if auto_approve:
        payload = {**payload, "remark": f"{payload['remark'][:110]} [TestTools:{uuid4().hex}]".strip()}
    response = _post(url, payload, headers, "加减钱")
    if str(response.get("code")) != str(success_code):
        raise ValueError(_business_failure(response, "加减钱"))
    if not auto_approve:
        return ""
    origin = _origin_from_url(url)
    try:
        data = response.get("data")
        approval_id = (data.get("approval_id") or data.get("approvalId")) if isinstance(data, dict) else None
        if approval_id is None:
            approval_id = _find_funding_approval(origin, headers, payload, success_code)
        approval_id = _positive_int(approval_id, "审核单 ID", 10**12)
        approval = _post(origin + "/api/operationManage/approval/approve", {"id": approval_id}, headers, "通过审核")
        if str(approval.get("code")) != str(success_code):
            raise ValueError(_business_failure(approval, f"审核单 {approval_id}"))
    except ValueError as error:
        return f"余额变更已提交，审核结果待核对。{error}"
    return ""


def _admin_headers(url, token, user_id):
    origin = _origin_from_url(url)
    return {"Origin": origin, "Referer": origin + "/", "Accept": "application/json",
            "X-Token": token, "X-User-Id": user_id}


def manage_test_user(data):
    config, fund_url, environment, key = _funding_context(data)
    origin = _origin_from_url(fund_url)
    action = data.get("action")
    uid = _positive_int(data.get("uid"), "用户 ID", 10**12)
    if action not in ("query", "kyc", "add", "deduct", "clear_both", "orders", "approve_order"):
        raise ValueError("未知用户后台操作")
    if action not in ("query", "orders") and data.get("confirmed") is not True:
        raise ValueError("请确认后台操作。")
    token, user_id = _funding_auth(config, environment, key)
    headers = _admin_headers(fund_url, token, user_id)
    code = config.get("fund_success_code", 0)

    if action in ("orders", "approve_order"):
        page = _positive_int(data.get("order_page", 1), "订单页码", 100000)
        response = _post(origin + "/api/order/getOrderList", {
            "userId": uid, "timezone": 0, "page": page, "pageSize": 10,
        }, headers, "查询订单")
        result = response.get("data")
        rows = result.get("list") if isinstance(result, dict) else None
        if str(response.get("code")) != str(code):
            raise ValueError(_business_failure(response, "查询订单"))
        if not isinstance(rows, list):
            raise ValueError("订单列表响应格式无效。")
        orders = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            serial = row.get("orderSn") or row.get("order_sn")
            if isinstance(serial, str) and serial:
                orders.append({
                    "serial": serial,
                    "amount": next((row[field] for field in ("orderAmount", "order_amount", "amount", "payAmount", "pay_amount")
                                    if row.get(field) is not None and row[field] != ""), None),
                    "created_at": row.get("created_at") or row.get("createdAt") or row.get("createTime"),
                })
        if action == "orders":
            return {"orders": orders, "order_page": page, "has_more_orders": len(rows) == 10}
        serial = data.get("order_sn")
        if not any(row["serial"] == serial for row in orders):
            raise ValueError("该订单不在此 UID 的当前查询页，请重新查询。")
        approval = _post(origin + "/api/order/updateOrderStatus", {
            "orderSn": serial, "remark": str(data.get("remark") or ""),
        }, headers, "通过订单")
        if str(approval.get("code")) != str(code):
            raise ValueError(_business_failure(approval, "通过订单"))
        return {"data": {"message": f"订单 {serial} 已通过。"}, "ok": True}

    if action in ("query", "kyc"):
        path = "/api/operationManage/user/GetUserInfo"
        payload = {"id": uid}
        if action == "kyc":
            status = data.get("status")
            if type(status) is not int or status not in (2, 3):
                raise ValueError("请选择有效的 KYC 状态。")
            path = "/api/operationManage/user/UpdateKycStatus"
            payload = {"user_id": uid, "key": "10011", "status": status}
        response = _post(origin + path, payload, headers, "后台用户操作")
        if str(response.get("code")) != str(code):
            raise ValueError(_business_failure(response, "后台用户操作"))
        return {"data": response.get("data"), "ok": True}

    remark = str(data.get("remark") or "")
    if action in ("add", "deduct"):
        amount = _positive_int(data.get("amount"), "金额（分）", 100_000_000)
        wallet = data.get("wallet", "money")
        if wallet not in ("money", "bonus"):
            raise ValueError("请选择 SC 余额类型")
        pending = _submit_funding(fund_url, {
            "id": uid, "type": 1 if wallet == "money" else 2,
            "remark": remark, "num": amount if action == "add" else -amount,
        }, headers, code, True)
        return {"pending": pending, "approved": not pending}

    results = []
    for field in ("money", "bonus"):
        label = "可撤出 SC" if field == "money" else "不可撤出 SC"
        try:
            user = _post(origin + "/api/operationManage/user/GetUserInfo", {"id": uid}, headers, "查询 SC 余额")
            balances = user.get("data")
            if str(user.get("code")) != str(code) or not isinstance(balances, dict) or balances.get("id") != uid:
                raise ValueError("无法确认该用户的 SC 余额。")
            balance = balances.get(field)
            if type(balance) is not int or balance < 0:
                raise ValueError("后台返回的 SC 余额格式无效。")
            if balance == 0:
                results.append(f"{label}已为零。")
                continue
            pending = _submit_funding(fund_url, {
                "id": uid, "type": 1 if field == "money" else 2,
                "remark": remark, "num": -_positive_int(balance, "SC 余额（分）", 100_000_000),
            }, headers, code, True)
        except ValueError as error:
            return {"pending": " ".join([*results, f"{label}处理结果待核对。{error}"])}
        if pending:
            return {"pending": " ".join([*results, f"{label}：{pending}"])}
        results.append(f"{label}扣款已通过审核。")
    return {"data": {"message": " ".join(results)}, "ok": True}


def prepare_registration_funding(data):
    config, fund_url, environment, key = _funding_context(data)
    _funding_auth(config, environment, key)
    return {"ready": True, "fund_url": fund_url}


def fund_registered_account(data):
    config, fund_url, environment, key = _funding_context(data)
    uid = _positive_int(data.get("uid"), "用户 ID", 10**12)
    amount = _positive_int(data.get("amount"), "加钱金额（分）", 100_000_000)
    token, user_id = _funding_auth(config, environment, key)
    pending = _submit_funding(fund_url, {"id": uid, "type": 1, "remark": "注册后测试加钱", "num": amount},
                              _admin_headers(fund_url, token, user_id),
                              config.get("fund_success_code", 0), config.get("auto_approve_funding"))
    if pending:
        return {"uid": uid, "pending": pending}
    return {"uid": uid, "amount": amount, "ok": True}


def _post(url, payload, headers, stage, client=None):
    try:
        response = (client or requests).post(url, json=payload, headers=headers, timeout=12)
        response.raise_for_status()
        result = response.json()
    except requests.HTTPError as error:
        status = error.response.status_code if error.response is not None else "未知"
        raise ValueError(f"{stage}请求失败（HTTP {status}）") from error
    except requests.Timeout as error:
        raise ValueError(f"{stage}请求超时") from error
    except requests.exceptions.SSLError as error:
        raise ValueError(f"{stage}请求失败，HTTPS 握手或证书校验失败") from error
    except requests.ConnectionError as error:
        raise ValueError(f"{stage}请求失败，无法连接后台服务器") from error
    except ValueError as error:
        raise ValueError(f"{stage}返回的内容不是有效 JSON") from error
    except requests.RequestException as error:
        raise ValueError(f"{stage}请求失败：{type(error).__name__}") from error
    if not isinstance(result, dict):
        raise ValueError(f"{stage}响应格式无效")
    return decode_registration_response(result)


def _find_url(value):
    if isinstance(value, dict):
        if isinstance(value.get("url"), str) and value["url"]:
            return value["url"]
        for nested in value.values():
            found = _find_url(nested)
            if found:
                return found
    elif isinstance(value, list):
        for nested in value:
            found = _find_url(nested)
            if found:
                return found
    return None


def _validate_game_entry(result):
    if str(result.get("code")) != "1" or not _find_url(result.get("data")):
        raise ValueError("游戏入口未返回成功状态和 URL")


def _positive_int(value, label, maximum):
    if isinstance(value, bool):
        raise ValueError(f"{label}必须是正整数")
    try:
        number = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label}必须是正整数") from error
    if not 1 <= number <= maximum:
        raise ValueError(f"{label}必须在 1 到 {maximum} 之间")
    return number


def _business_failure(response, label):
    message = response.get("msg") or response.get("message") or ""
    if not isinstance(message, str):
        message = ""
    message = re.sub(r"eyJ[A-Za-z0-9._-]{40,}", "[已隐藏]", message.strip())[:160]
    detail = f"：{message}" if message else ""
    return f"{label}失败（code={response.get('code')!r}）{detail}"


def _account_balance(user, money_type):
    field = {"SC": "money", "GC": "gc"}.get(money_type.upper())
    if not field or not isinstance(user, dict) or user.get(field) is None:
        return None
    try:
        return int(user[field])
    except (TypeError, ValueError, OverflowError):
        return None


def _user_login_payload(account, data, res_version):
    """Build the gray web login request using the identity created at registration."""
    adid = account["adid"]
    mode = link_mode(data)
    ip_json = json.dumps({
        "ip": "2604:9cc0:1c7c::a", "regionName": "Washington", "countryCode": "US",
        "city": "Seattle", "country": "United States of America",
    })
    adjust_info = json.dumps(attribution(adid, mode))
    session_data = {
        "language": "en", "platform": "android", "time_zone": -8,
        "ip_info": ip_json, "adid": adid,
    }
    return {
        "oaid": adid, "platform": 2,
        "channel_code": attribution(adid, mode)["network"],
        "distribution_channel": channel_code(data),
        "ip_json": ip_json, "country": "US", "province": "Washington", "city": "Seattle",
        "data": base64.b64encode(json.dumps(session_data).encode("utf-8")).decode("ascii"),
        "phone_model": "iPhone XR", "phone_os_version": "18.1.1", "app_version": "1.0.2",
        "advertising_id": account["advertising_id"], "adjust_info": adjust_info,
        "area_limit": {
            "language": "en", "isp": "", "device_country": "US", "ip_country": "US",
            "ip_city": "Seattle", "ip_province": "Washington", "vpn": 1, "zone_info": "",
        },
        "res_version": res_version, "email": account["email"],
        "password": hashlib.md5(account["password"].encode("ascii")).hexdigest(),
    }


def tournament_account(data):
    """Run one account; return partial progress without exposing any token."""
    if not data.get("confirmed"):
        raise ValueError("开始锦标赛造数前需要确认")
    config = data.get("workflow") or {}
    if not isinstance(config, dict):
        raise ValueError("锦标赛配置无效")
    api = https_origin(data.get("api"))
    web = https_origin(data.get("web"))
    fund_url = _url(config.get("fund_url"), "加钱接口")
    login_url = _url(config.get("login_url"), "后台登录接口")
    captcha_url = _url(config.get("captcha_url"), "后台验证码接口")
    _validate_funding_endpoints(api, fund_url, login_url, captcha_url)
    spin_url = _url(config.get("spin_url"), "下注接口")
    spin_origin = https_origin(config.get("spin_origin"))
    game_url_path = str(config.get("game_url_path") or "/v1/gamehall/self_game_url")
    if not game_url_path.startswith("/") or game_url_path.startswith("//"):
        raise ValueError("游戏入口路径必须以 / 开头")
    game_url = _url(api + game_url_path, "游戏入口接口")
    funding = _positive_int(data.get("fund_amount"), "加钱金额（分）", 100_000_000)
    spin_count = _positive_int(data.get("spin_count"), "下注次数", 500)
    spin_parallel = _positive_int(data.get("spin_parallel", 1), "每账号下注并发数", 5)
    bet = _positive_int(data.get("bet_amount"), "每次下注金额（分）", 100_000_000)
    game_id = _positive_int(config.get("game_id"), "游戏入口 ID", 10**9)
    bet_game_id = _positive_int(config.get("bet_game_id"), "下注游戏 ID", 10**9)
    game_channel = _positive_int(config.get("game_channel"), "游戏渠道", 1000)
    game_type = _positive_int(config.get("game_type", 1), "游戏入口 type", 1000)
    exit_event = _url(config.get("exit_event"), "退出回调地址")
    cash_event = _url(config.get("cash_event"), "收银回调地址")
    res_version = str(config.get("res_version") or "").strip()
    try:
        fund_success_code = int(config.get("fund_success_code", 0))
    except (TypeError, ValueError) as error:
        raise ValueError("加钱成功码无效") from error
    money_type = str(config.get("money_type") or "SC").strip()
    if not money_type or len(money_type) > 20:
        raise ValueError("下注币种无效")
    result = {"ok": False, "stage": "admin_login", "uid": None, "email": None, "spins_done": 0, "logs": []}

    try:
        admin_password = _read_admin_password(data.get("environment"))
        admin_token, admin_user_id = _admin_login(config, admin_password)
        result["stage"] = "register"
        account = register(data)
        body = account.get("response") or {}
        user_data = body.get("data") if isinstance(body, dict) else {}
        user = user_data.get("user") if isinstance(user_data, dict) else {}
        user_token = user_data.get("token") if isinstance(user_data, dict) else None
        if not 200 <= int(account.get("status") or 0) < 300 or not isinstance(user, dict) or not user.get("id") or not user_token:
            raise ValueError("注册未返回用户 ID 和 Token")
        uid, email = int(user["id"]), account["email"]
        result.update(uid=uid, email=email, stage="fund")
        result["logs"].append(f"注册成功：UID {uid}，邮箱 {email}")

        pending = _submit_funding(fund_url, {"id": uid, "type": 1, "remark": "锦标赛测试造数", "num": funding},
                                  _admin_headers(fund_url, admin_token, admin_user_id),
                                  fund_success_code, config.get("auto_approve_funding"))
        if pending:
            raise ValueError(pending)
        result["logs"].append(f"加钱成功：{funding} 分")

        result["stage"] = "login"
        login_response = _post(api + "/v1/user/login", _user_login_payload(account, data, res_version),
                               {"Origin": web, "Referer": web + "/", "Accept": "application/json"}, "重新登录")
        login_data = login_response.get("data") or {}
        active_token = login_data.get("token") if isinstance(login_data, dict) else None
        if not active_token:
            raise ValueError("重新登录未返回用户 Token")
        result["logs"].append("重新登录成功")
        login_user = login_data.get("user") if isinstance(login_data, dict) else None
        balance = _account_balance(login_user, money_type)
        first_wave = min(spin_parallel, spin_count)
        if balance is not None and balance < bet * first_wave:
            raise ValueError(f"{money_type.upper()} 余额不足：首批 {first_wave} 路下注至少需要 {bet * first_wave} 分，当前 {balance} 分")

        result["stage"] = "game_entry"
        for retry_delay in (0.5, 1.0, 2.0, 3.0, None):
            game_response = _post(game_url, {
                "type": game_type, "game_id": game_id, "game_channel": game_channel,
                "exit_event": exit_event, "cash_event": cash_event,
            }, {"token": active_token, "Origin": web, "Referer": web + "/", "Accept": "application/json"}, "游戏入口")
            if "token not active yet" not in str(game_response.get("msg") or "").casefold() or retry_delay is None:
                break
            time.sleep(retry_delay)
        _validate_game_entry(game_response)
        result["logs"].append(f"进入游戏成功：游戏 ID {game_id}")

        result["stage"] = "spin"
        queue = Queue()
        stop = Event()
        worker_count = min(spin_parallel, spin_count)

        def spin_worker(worker_index):
            session_id = ""
            try:
                for number in range(worker_index + 1, spin_count + 1, worker_count):
                    if stop.is_set():
                        break
                    spin_response = _post(spin_url, {
                        "token": active_token, "bet": bet, "money_type": money_type,
                        "game_id": bet_game_id, "session_id": session_id,
                    }, {
                        "Origin": spin_origin,
                        "Referer": spin_origin + "/", "Accept": "application/json",
                    }, f"第 {number} 次下注")
                    if str(spin_response.get("code")) != "1":
                        raise ValueError(_business_failure(spin_response, f"第 {number} 次下注"))
                    spin_data = spin_response.get("data")
                    if isinstance(spin_data, dict) and isinstance(spin_data.get("session_id"), str):
                        session_id = spin_data["session_id"]
                    queue.put(("success", number, f"第 {number}/{spin_count} 次下注成功：{bet} 分"))
            except (ValueError, KeyError, TypeError) as error:
                stop.set()
                queue.put(("error", None, str(error)))
            finally:
                queue.put(("done", None, ""))

        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            for worker_index in range(worker_count):
                executor.submit(spin_worker, worker_index)
            workers_done = 0
            spin_error = None
            while workers_done < worker_count:
                event, _, detail = queue.get()
                if event == "done":
                    workers_done += 1
                elif event == "success":
                    result["spins_done"] += 1
                    result["logs"].append(detail)
                elif spin_error is None:
                    spin_error = detail
            if spin_error:
                raise ValueError(spin_error)
        if result["spins_done"] != spin_count:
            raise ValueError("下注未完成，请检查每路下注结果")
        result.update(ok=True, stage="done", funded_amount=funding, bet_amount=bet)
    except (ValueError, KeyError, TypeError) as error:
        result["error"] = str(error)
        result["logs"].append(f"失败（{result['stage']}）：{error}")
    return result


def existing_account_spin_events(data):
    """Yield safe progress events for an existing account as each bet completes."""
    if not data.get("confirmed"):
        raise ValueError("开始下注前需要确认")
    email = str(data.get("email") or "").strip()
    password = str(data.get("password") or "")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or len(email) > 254:
        raise ValueError("请输入有效邮箱")
    if not password or len(password) > 128:
        raise ValueError("请输入有效密码")
    api, web = https_origin(data.get("api")), https_origin(data.get("web"))
    link_mode(data)
    channel_code(data)
    config = data.get("workflow") or {}
    if not isinstance(config, dict):
        raise ValueError("下注配置无效")
    spin_url = _url(config.get("spin_url"), "下注接口")
    game_url_path = str(config.get("game_url_path") or "/v1/gamehall/self_game_url")
    if not game_url_path.startswith("/") or game_url_path.startswith("//"):
        raise ValueError("游戏入口路径必须以 / 开头")
    game_url = _url(api + game_url_path, "游戏入口接口")
    exit_event = _url(config.get("exit_event"), "退出回调地址")
    cash_event = _url(config.get("cash_event"), "收银回调地址")
    game_id = _positive_int(config.get("game_id"), "游戏入口 ID", 10**9)
    bet_game_id = _positive_int(config.get("bet_game_id"), "下注游戏 ID", 10**9)
    game_channel = _positive_int(config.get("game_channel"), "游戏渠道", 1000)
    game_type = _positive_int(config.get("game_type", 1), "游戏入口 type", 1000)
    spin_count = _positive_int(data.get("spin_count"), "下注次数", 500)
    bet = _positive_int(data.get("bet_amount"), "每次下注金额（分）", 100_000_000)
    parallel = _positive_int(data.get("parallel", 1), "并发数", 5)
    display_total = _positive_int(data.get("display_total", spin_count), "目标下注次数", 500)
    spin_numbers = data.get("spin_numbers")
    if spin_numbers is None:
        spin_numbers = list(range(1, spin_count + 1))
    elif (not isinstance(spin_numbers, list) or len(spin_numbers) != spin_count or
          any(isinstance(number, bool) or not isinstance(number, int) or
              not 1 <= number <= display_total for number in spin_numbers) or
          len(set(spin_numbers)) != len(spin_numbers)):
        raise ValueError("待下注序号无效，请重新开始")
    fund_amount = data.get("fund_amount") or 0
    if fund_amount:
        fund_amount = _positive_int(fund_amount, "下注前加钱金额（分）", 100_000_000)
    money_type = str(config.get("money_type") or "SC").strip()
    if not money_type or len(money_type) > 20:
        raise ValueError("下注币种无效")
    res_version = str(config.get("res_version") or "").strip()
    advertising_id, adid = identity()
    account = {"email": email, "password": password, "advertising_id": advertising_id, "adid": adid}

    def login_user():
        response = _post(api + "/v1/user/login", _user_login_payload(account, data, res_version),
                         {"Origin": web, "Referer": web + "/", "Accept": "application/json"}, "登录")
        details = response.get("data") if isinstance(response.get("data"), dict) else {}
        user = details.get("user") if isinstance(details.get("user"), dict) else {}
        token = details.get("token")
        if str(response.get("code")) != "1" or not token:
            raise ValueError(_business_failure(response, "登录"))
        return token, user

    def events():
        yield {"type": "log", "level": "info", "message": "正在登录账号"}
        try:
            token, user = login_user()
            uid = user.get("id")
            yield {"type": "log", "level": "success", "message": f"登录成功：UID {uid or '未知'}，邮箱 {email}", "uid": uid}
            if fund_amount:
                if not uid:
                    raise ValueError("登录未返回 UID，无法给账号加钱")
                yield {"type": "log", "level": "info", "message": f"正在给 UID {uid} 加钱 {fund_amount} 分"}
                fund_url = _url(config.get("fund_url"), "后台加钱接口")
                login_url = _url(config.get("login_url"), "后台登录接口")
                captcha_url = _url(config.get("captcha_url"), "后台验证码接口")
                _validate_funding_endpoints(api, fund_url, login_url, captcha_url)
                admin_password = _read_admin_password(data.get("environment"))
                admin_token, admin_user_id = _admin_login(config, admin_password)
                pending = _submit_funding(fund_url, {
                    "id": int(uid), "type": 1, "remark": "已有账号下注前加钱", "num": fund_amount,
                }, _admin_headers(fund_url, admin_token, admin_user_id),
                    config.get("fund_success_code", 0), config.get("auto_approve_funding"))
                if pending:
                    raise ValueError(pending)
                yield {"type": "log", "level": "success", "message": f"加钱成功：{fund_amount} 分"}
                token, user = login_user()
                yield {"type": "log", "level": "success", "message": "重新登录成功，余额已刷新"}
            balance = _account_balance(user, money_type)
            if balance is not None:
                yield {"type": "log", "level": "info", "message": f"当前 {money_type.upper()} 余额：{balance} 分"}
                first_wave = min(parallel, spin_count)
                required = bet * first_wave
                if balance < required:
                    raise ValueError(f"{money_type.upper()} 余额不足：首批 {first_wave} 路下注至少需要 {required} 分，当前 {balance} 分。请先加钱，或降低并发/金额。")
            for retry_delay in (0.5, 1.0, 2.0, 3.0, None):
                game_response = _post(game_url, {
                    "type": game_type, "game_id": game_id, "game_channel": game_channel,
                    "exit_event": exit_event, "cash_event": cash_event,
                }, {"token": token, "Origin": web, "Referer": web + "/", "Accept": "application/json"}, "游戏入口")
                if "token not active yet" not in str(game_response.get("msg") or "").casefold() or retry_delay is None:
                    break
                time.sleep(retry_delay)
            _validate_game_entry(game_response)
            yield {"type": "log", "level": "success", "message": f"进入游戏成功：游戏 ID {game_id}"}
        except (ValueError, KeyError, TypeError) as error:
            yield {"type": "log", "level": "error", "message": str(error)}
            yield {"type": "done", "ok": False, "spins_done": 0}
            return

        queue = Queue()

        def worker(worker_index):
            session_id = ""
            try:
                # A Session belongs to one worker: its connection pool is reused for that lane.
                with requests.Session() as client:
                    for number in spin_numbers[worker_index::parallel]:
                        try:
                            response = _post(spin_url, {
                                "token": token, "bet": bet, "money_type": money_type,
                                "game_id": bet_game_id, "session_id": session_id,
                            }, {"Origin": web, "Referer": web + "/", "Accept": "application/json"},
                                f"第 {number} 次下注", client=client)
                            if str(response.get("code")) != "1":
                                raise ValueError(_business_failure(response, f"第 {number} 次下注"))
                            spin_data = response.get("data")
                            if isinstance(spin_data, dict) and isinstance(spin_data.get("session_id"), str):
                                session_id = spin_data["session_id"]
                            queue.put({"type": "log", "level": "success", "number": number,
                                       "message": f"第 {number}/{display_total} 次下注成功：{bet} 分"})
                        except (ValueError, KeyError, TypeError) as error:
                            queue.put({"type": "log", "level": "error", "failed_number": number,
                                       "message": str(error)})
            finally:
                queue.put({"type": "worker_done"})

        completed = 0
        workers_done = 0
        executor = ThreadPoolExecutor(max_workers=parallel)
        try:
            for worker_index in range(parallel):
                executor.submit(worker, worker_index)
            while workers_done < parallel:
                event = queue.get()
                if event["type"] == "worker_done":
                    workers_done += 1
                else:
                    if event.get("level") == "success":
                        completed += 1
                    yield event
            yield {"type": "done", "ok": completed == spin_count,
                   "spins_done": completed, "total": spin_count}
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    return events()
