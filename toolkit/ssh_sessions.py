"""Interactive SSH sessions for the local host tools."""

import codecs
import re
import shlex
import secrets
import threading
import time

from .ssh_client import connect


MAIL_SETUP = """cd /data/gameserver/daily_send_mail && python3 - {arguments} <<'PY' && {restart}
import json
import os
import stat
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

path = Path('config.json').resolve(strict=True)
info = path.stat()
with path.open(encoding='utf-8') as source:
    config = json.load(source)
fields = sys.argv[2:5]
if sys.argv[5] == '1':
    fields.append('official_mail_test_server')
if not isinstance(config, dict) or any(field not in config for field in fields):
    raise SystemExit('config.json is missing scheduler fields')
target = datetime.now(timezone(timedelta(hours=8))) + timedelta(minutes=int(sys.argv[1]))
config.update(zip(fields, (target.hour, target.minute, target.second, True)))
with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                 prefix='.config.', delete=False) as output:
    temp = Path(output.name)
try:
    with temp.open('w', encoding='utf-8') as output:
        current = os.fstat(output.fileno())
        if (info.st_uid, info.st_gid) != (current.st_uid, current.st_gid):
            os.fchown(output.fileno(), info.st_uid, info.st_gid)
        os.fchmod(output.fileno(), stat.S_IMODE(info.st_mode))
        json.dump(config, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write(chr(10))
    os.replace(temp, path)
finally:
    if temp.exists():
        temp.unlink()
print(target.strftime('Scheduled time (UTC+8): %Y-%m-%d %H:%M:%S'), flush=True)
PY"""


class Session:
    def __init__(self, client, channel):
        self.client = client
        self.channel = channel
        self.decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
        self.touched = time.monotonic()


_sessions = {}
_lock = threading.Lock()
_IDLE_SECONDS = 120


def _close(token):
    session = _sessions.pop(token, None)
    if session:
        session.client.close()


def _expire(token):
    with _lock:
        session = _sessions.get(token)
        if session is None:
            return
        remaining = _IDLE_SECONDS - (time.monotonic() - session.touched)
        if remaining <= 0:
            _close(token)
        else:
            _schedule_expiry(token, remaining)


def _schedule_expiry(token, delay):
    timer = threading.Timer(delay, _expire, args=(token,))
    timer.daemon = True
    timer.start()


def open_session(data):
    mode = data.get('mode', 'shell')
    if mode not in ('shell', 'redis', 'mail'):
        raise ValueError('Unknown SSH session type')
    command = None
    if mode == 'redis':
        command = 'cd /data/redis && exec ./redis-awp'
    elif mode == 'mail':
        minutes = data.get('minutes')
        if type(minutes) is not int or not 1 <= minutes <= 60:
            raise ValueError('Delay must be between 1 and 60 minutes')
        fields = data.get('fields', ['run_at_day_hour', 'run_at_day_min', 'run_at_day_sec'])
        if (not isinstance(fields, list) or len(fields) != 3 or
                any(not isinstance(field, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}', field)
                    for field in fields) or len(set(fields)) != 3 or 'official_mail_test_server' in fields):
            raise ValueError('请填写三个不同的有效配置字段名。')
        official = fields == ['official_mail_run_at_hour', 'official_mail_run_at_min', 'official_mail_run_at_sec']
        enable_test = official and data.get('officialTest') is True
        arguments = shlex.join([str(minutes), *fields, '1' if enable_test else '0'])
        restart = ('python3 -m json.tool config.json >/dev/null && bash procOpra.sh restart'
                   if official else 'sh procOpra.sh restart')
        command = MAIL_SETUP.format(arguments=arguments, restart=restart)
    client = connect(data)
    try:
        if command is None:
            channel = client.invoke_shell(term='dumb')
        else:
            channel = client.get_transport().open_session(timeout=10)
            channel.settimeout(10)
            if mode == 'redis':
                channel.get_pty(term='dumb')
            else:
                channel.set_combine_stderr(True)
            channel.exec_command(command)
            if mode == 'mail':
                channel.shutdown_write()
        channel.settimeout(2)
        token = secrets.token_urlsafe(24)
        with _lock:
            _sessions[token] = Session(client, channel)
        _schedule_expiry(token, _IDLE_SECONDS)
    except Exception:
        client.close()
        raise
    return {'token': token}


def poll_session(data):
    token = data['token']
    with _lock:
        session = _sessions.get(token)
        if session is None:
            raise ValueError('SSH session is closed')
        session.touched = time.monotonic()
        channel = session.channel
        chunk = channel.recv(65536) if channel.recv_ready() else b''
        done = not channel.recv_ready() and (
            channel.closed or (channel.eof_received and channel.exit_status_ready())
        )
        status = channel.recv_exit_status() if done and channel.exit_status_ready() else None
        output = session.decoder.decode(chunk, final=done)
        if done:
            _close(token)
        return {'output': output, 'done': done, 'status': status}


def send_input(data):
    value = data['input']
    if not isinstance(value, str) or len(value.encode()) > 16384:
        raise ValueError('SSH input exceeds 16 KiB')
    with _lock:
        session = _sessions.get(data['token'])
        if session is None:
            raise ValueError('SSH session is closed')
        session.channel.sendall(value.encode())
        session.touched = time.monotonic()
    return {}


def close_session(data):
    with _lock:
        _close(data['token'])
    return {}
