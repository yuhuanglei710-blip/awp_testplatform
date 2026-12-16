"""Include the browser's explicitly selected library data in a local release."""

import base64
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from threading import Lock
from uuid import uuid4
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / 'distribution-cache'
SSH_BUNDLE = 'internal-ssh.json'


def export_ssh(connections):
    from .ssh_client import _read_credential, load_private_key

    if not isinstance(connections, list):
        raise ValueError('SSH 连接清单无效。')
    exported = []
    for connection in connections:
        if not isinstance(connection, dict):
            raise ValueError('SSH 连接配置无效。')
        item = {field: connection.get(field) for field in
                ('id', 'name', 'host', 'user', 'port', 'auth_type')}
        secret = _read_credential(item['id'])
        if item['auth_type'] == 'password':
            if not secret:
                item['unverified'] = True
        else:
            path = Path(str(connection.get('key_path') or ''))
            try:
                try:
                    load_private_key(path, secret)
                except ValueError:
                    try:
                        load_private_key(path)
                    except ValueError:
                        item['unverified'] = True
                    else:
                        secret = None
                if not 0 < path.stat().st_size <= 65536:
                    raise ValueError('私钥文件大小无效。')
                item['key'] = path.read_bytes()
            except (OSError, ValueError) as error:
                raise ValueError(f"SSH 连接 {item['name']} 的私钥无法打包：{error}") from error
        item['secret'] = secret
        exported.append(item)
    return exported


def write_ssh_bundle(directory, bundle):
    for item in bundle['connections']:
        raw = item.pop('key', None)
        if raw is None:
            continue
        if isinstance(raw, str):
            raw = base64.b64decode(raw, validate=True)
        key_id = hashlib.sha256(raw).hexdigest()[:32]
        keys = directory / 'ssh-keys'
        keys.mkdir(exist_ok=True)
        (keys / key_id).write_bytes(raw)
        item['key_file'] = key_id
    (directory / SSH_BUNDLE).write_text(json.dumps(bundle, ensure_ascii=False), encoding='utf-8')


def restore_ssh(data):
    from .api import imported_key_directory, secure_imported_key
    from .ssh_client import _credential_target, _read_credential, save_credential

    path = CACHE_DIR / SSH_BUNDLE
    if not path.is_file():
        return {'connections': []}
    bundle = json.loads(path.read_text(encoding='utf-8'))
    if data.get('id') != bundle['id']:
        raise ValueError('SSH 分发清单编号无效。')
    connections = []
    for item in bundle['connections']:
        _credential_target(item['id'])
        entry = {field: item[field] for field in ('id', 'name', 'host', 'user', 'port', 'auth_type')}
        entry['key_path'] = ''
        raw = None
        if item.get('key_file'):
            key_id = item['key_file']
            if not isinstance(key_id, str) or not re.fullmatch(r'[a-f0-9]{32}', key_id):
                raise ValueError('分发私钥文件编号无效。')
            source = CACHE_DIR / 'ssh-keys' / key_id
            if source.is_symlink() or not 0 < source.stat().st_size <= 65536:
                raise ValueError('分发私钥文件无效。')
            raw = source.read_bytes()
        elif item.get('key'):
            raw = base64.b64decode(item['key'], validate=True)
            key_id = hashlib.sha256(raw).hexdigest()[:32]
        if raw is not None:
            if hashlib.sha256(raw).hexdigest()[:32] != key_id:
                raise ValueError('分发私钥文件校验失败。')
            directory = imported_key_directory()
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / key_id
            if target.is_symlink() or (target.exists() and target.read_bytes() != raw):
                raise ValueError('本机已有同名 SSH 私钥，无法导入。')
            if not target.exists():
                try:
                    with target.open('xb') as output:
                        output.write(raw)
                    secure_imported_key(target)
                    target.with_suffix('.json').write_text(
                        json.dumps({'name': str(item['name'])[:80]}, ensure_ascii=False), encoding='utf-8',
                    )
                except Exception:
                    target.unlink(missing_ok=True)
                    raise
            entry['key_path'] = str(target)
        if item.get('secret') and not _read_credential(item['id']):
            save_credential({'action': 'save', 'id': item['id'], 'secret': item['secret']})
        connections.append(entry)
    return {'connections': connections}


_transfer_lock = Lock()
_active_transfer = None


def _release_directory():
    return ROOT / 'release'


def _transfer_path(token):
    if not isinstance(token, str) or not re.fullmatch(r'[a-f0-9]{32}', token):
        raise ValueError('打包会话无效。')
    if token != _active_transfer:
        raise ValueError('打包会话已失效，请重新生成。')
    return _release_directory() / f'cache-{token}'


def start_distribution(data):
    global _active_transfer
    if not (ROOT / 'package_windows.py').is_file():
        raise ValueError('请从项目源码运行工具，再生成内部分发包。')
    packages = data.get('packages')
    if not isinstance(packages, list):
        raise ValueError('安装包清单无效。')
    for index, item in enumerate(packages):
        if not isinstance(item, dict) or type(item.get('size')) is not int or item['size'] <= 0:
            raise ValueError('安装包清单无效。')
        extension = {'android': '.apk', 'ios': '.ipa'}.get(item.get('platform'))
        name = item.get('name')
        if not extension or not isinstance(name, str) or not name.lower().endswith(extension):
            raise ValueError('安装包格式无效。')
        item['asset'] = f'{index}{extension}'
    selected_connections = data.pop('sshConnections', [])
    previous = _release_directory() / 'TestTools-Windows-x64-Internal.zip'
    if previous.is_file():
        prefix = 'TestTools-Windows-x64/distribution-cache/'
        with ZipFile(previous) as archive:
            if prefix + SSH_BUNDLE in archive.namelist():
                saved = json.loads(archive.read(prefix + SSH_BUNDLE))
                connections = saved['connections']
                for item in connections:
                    if item.get('key_file'):
                        key_id = item.pop('key_file')
                        if not re.fullmatch(r'[a-f0-9]{32}', key_id):
                            raise ValueError('原内部包私钥编号无效。')
                        item['key'] = archive.read(prefix + 'ssh-keys/' + key_id)
                data['preferBundledSsh'] = True
            else:
                connections = export_ssh(selected_connections)
    else:
        connections = export_ssh(selected_connections)
    available = {item['id'] for item in connections}
    if data.get('selectedConnection') not in available:
        data['selectedConnection'] = connections[0]['id'] if connections else ''
    for profile in (data.get('environments') or {}).get('profiles', []):
        if profile.get('ssh_connection_id') not in available:
            profile['ssh_connection_id'] = ''
    with _transfer_lock:
        if _active_transfer is not None:
            raise ValueError('已有打包任务正在运行。')
        token = uuid4().hex
        target = _release_directory() / f'cache-{token}'
        target.mkdir(parents=True)
        try:
            data['id'] = token
            data['unverifiedConnections'] = [item['name'] for item in connections if item.pop('unverified', False)]
            (target / 'manifest.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            if connections:
                write_ssh_bundle(target, {'id': token, 'connections': connections})
        except Exception:
            shutil.rmtree(target)
            raise
        _active_transfer = token
    return {'token': token}


def upload_distribution_chunk(environ):
    from urllib.parse import parse_qs

    args = parse_qs(environ.get('QUERY_STRING', ''))
    token = args['token'][0]
    index = int(args['index'][0])
    offset = int(args['offset'][0])
    length = int(environ.get('CONTENT_LENGTH') or 0)
    if not 0 < length <= 16 * 1024**2 or index < 0 or offset < 0:
        raise ValueError('安装包分块无效。')
    chunk = environ['wsgi.input'].read(length)
    if len(chunk) != length:
        raise ValueError('安装包上传中断。')
    with _transfer_lock:
        directory = _transfer_path(token)
        packages = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))['packages']
        if index >= len(packages) or offset + length > packages[index]['size']:
            raise ValueError('安装包大小和清单不符。')
        target = directory / packages[index]['asset']
        if offset != (target.stat().st_size if target.exists() else 0):
            raise ValueError('安装包分块顺序无效。')
        with target.open('ab') as output:
            output.write(chunk)
    return {}


def cancel_distribution(data):
    global _active_transfer
    with _transfer_lock:
        if data.get('token') == _active_transfer and _active_transfer is not None:
            shutil.rmtree(_transfer_path(_active_transfer))
            _active_transfer = None
    return {}


def finish_distribution(data):
    global _active_transfer
    token = data.get('token')
    with _transfer_lock:
        directory = _transfer_path(token)
        try:
            manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
            packages = manifest['packages']
            if any((directory / item['asset']).stat().st_size != item['size'] for item in packages):
                raise ValueError('安装包大小和清单不符。')
            result = subprocess.run(
                [sys.executable, '-B', str(ROOT / 'package_windows.py'), '--cache', str(directory)],
                cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace',
            )
            if result.returncode:
                raise ValueError(result.stderr.strip() or result.stdout.strip() or 'Windows 分发包生成失败。')
        finally:
            shutil.rmtree(directory)
            _active_transfer = None
    return {'path': str(_release_directory() / 'TestTools-Windows-x64-Internal.zip'),
            'unverifiedConnections': manifest['unverifiedConnections']}