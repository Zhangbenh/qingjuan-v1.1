#!/usr/bin/env python3
"""First Tencent deployment. Run as root; secrets and detailed output stay private."""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import secrets
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.request

BASE = Path('/opt/qingjuan')
DATA = Path('/var/lib/qingjuan')
CONFIG = Path('/etc/qingjuan')
AUDIT = Path('/root/.cache/qingjuan-deploy/20261113T045936Z')
VHOST = Path('/etc/nginx/sites-enabled/xzs-test').resolve()
CONTAINER = 'qingjuan-database-postgres-1'
UV = BASE / 'tools/bin/uv'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(args, *, input=None, stdin=None, env=None):
    with (AUDIT / 'install.log').open('a') as log:
        result = subprocess.run(list(map(str, args)), input=input, stdin=stdin,
                                stdout=log, stderr=subprocess.STDOUT, env=env,
                                text=input is not None)
    if result.returncode:
        raise RuntimeError('Command failed; inspect the private install.log')


def sql(statement, database='postgres'):
    result = subprocess.run(['docker', 'exec', '-i', CONTAINER, 'psql', '-X', '-q',
                             '-A', '-t', '-v', 'ON_ERROR_STOP=1', '-U',
                             'qingjuan_admin', '-d', database], input=statement,
                            text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError('Private database operation failed')
    return result.stdout.strip()


def extract(archive, expected, target):
    if digest(archive) != expected:
        raise RuntimeError('Archive checksum mismatch')
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, 'r:gz') as packed:
        for item in packed.getmembers():
            p = Path(item.name)
            if p.is_absolute() or '..' in p.parts or not (item.isfile() or item.isdir()):
                raise RuntimeError('Unsafe archive entry')
        packed.extractall(target, filter='data')


def request(path, base='http://127.0.0.1:18081', expected=200):
    req = urllib.request.Request(base + path, headers={'User-Agent': 'Qingjuan-deployment-check'})
    try:
        response = urllib.request.urlopen(req, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        body = response.read()
        if response.status != expected:
            raise RuntimeError(f'Unexpected HTTP {response.status} for {path}')
        return body, response.headers


def manager():
    spec = importlib.util.spec_from_file_location('qingjuan_cloud_manager', BASE / 'management/database/manage.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_data(database='qingjuan'):
    private = AUDIT / 'migration'
    run(['python3', private / 'verify_migration.py', '--container', CONTAINER,
         '--database', database, '--data-root', DATA, '--config-root', CONFIG / 'source-config',
         '--report', AUDIT / f'migration-{database}.json'])
    report = json.loads((AUDIT / f'migration-{database}.json').read_text())
    if not report['ok']:
        raise RuntimeError('Migration data differs from the local baseline')
    return report


def website_preserved():
    before = json.loads((AUDIT / 'website-before.json').read_text())
    root = Path('/var/lib/personal-notebook')
    now = {str(p.relative_to(root)): digest(p) for p in root.rglob('*') if p.is_file()}
    if now != before['files']:
        raise RuntimeError('Website data changed; investigate before continuing')
    if str(Path('/opt/personal-notebook/current').resolve()) != before['release']:
        raise RuntimeError('Website release changed')
    request('/', 'http://127.0.0.1:18080')
    request('/api/v1/catalog', 'http://127.0.0.1:18080')


def stage(args):
    if (DATA / 'deployment.json').exists():
        raise RuntimeError('A deployed database already exists; use an explicit update procedure')
    website_preserved()
    release = BASE / 'releases' / ('sha256-' + args.code_sha[:20])
    extract(args.code, args.code_sha, release)
    (BASE / 'releases').chmod(0o755)
    extract(args.data, args.data_sha, AUDIT / 'migration')
    try:
        actor = pwd.getpwnam('qingjuan')
    except KeyError:
        run(['useradd', '--system', '--home-dir', DATA, '--shell', '/usr/sbin/nologin', 'qingjuan'])
        actor = pwd.getpwnam('qingjuan')
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ['media', 'recognitions']:
        target = DATA / name
        if target.exists():
            raise RuntimeError('Refusing to overwrite an existing private media directory')
        shutil.copytree(AUDIT / 'migration/data' / name, target)
        for p in [target, *target.rglob('*')]:
            os.chown(p, actor.pw_uid, actor.pw_gid)
            p.chmod(0o700 if p.is_dir() else 0o600)
    # The application owns only its two writable content directories. Root keeps
    # the parent and database management state outside the app's rename boundary.
    os.chown(DATA, 0, 0)
    DATA.chmod(0o755)
    shutil.copytree(AUDIT / 'migration/config', CONFIG / 'source-config')
    for p in (CONFIG / 'source-config').iterdir():
        p.chmod(0o600)
    management = BASE / 'management'
    management.mkdir(mode=0o700, exist_ok=True)
    shutil.copytree(release / 'database', management / 'database')
    state = DATA / 'database-state'
    state.mkdir(mode=0o700)
    (management / '.local-database').symlink_to(state)
    env = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(BASE / 'runtimes'))
    run([UV, 'sync', '--project', release / 'backend', '--locked', '--no-dev', '--no-editable'], env=env)
    run(['python3', management / 'database/manage.py', 'up'])
    print('POSTGRES17_READY', flush=True)
    restored = 'qingjuan_verify_restore_20261113'
    if sql("SELECT datname FROM pg_database WHERE datname='" + restored + "'"):
        raise RuntimeError('Restore verification database already exists')
    sql('CREATE DATABASE ' + restored + ';')
    with (AUDIT / 'migration/db.dump').open('rb') as source:
        run(['docker', 'exec', '-i', CONTAINER, 'pg_restore', '--exit-on-error',
             '--no-owner', '--no-privileges', '-U', 'qingjuan_admin', '-d', restored], stdin=source)
    with (AUDIT / 'install.log').open('a') as log, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        manager().migrate(restored)
    verify_data(restored)
    if sql('SELECT count(*) FROM public.users;', 'qingjuan') != '0':
        raise RuntimeError('Refusing to replace a nonempty Qingjuan database')
    sql('ALTER DATABASE qingjuan RENAME TO qingjuan_bootstrap_20261113;')
    sql('ALTER DATABASE ' + restored + ' RENAME TO qingjuan;')
    with (AUDIT / 'install.log').open('a') as log, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        m = manager()
        m.migrate()
        m.revoke_restored_sessions()
        m.verify_app_login('qingjuan')
    verify_data()
    values = manager().config()
    settings = {
        'QINGJUAN_DB_HOST': '127.0.0.1', 'QINGJUAN_DB_PORT': values['QINGJUAN_DB_PORT'],
        'QINGJUAN_DB_NAME': 'qingjuan', 'QINGJUAN_APP_PASSWORD': values['QINGJUAN_APP_PASSWORD'],
        'QINGJUAN_ALLOWED_ORIGINS': 'https://zhangbenchley.cn', 'QINGJUAN_COOKIE_SECURE': 'true',
        'QINGJUAN_EXTERNAL_PATH_PREFIX': '/qingjuan', 'QINGJUAN_RATE_IP_LIMIT': '150',
        'QINGJUAN_RATE_ACCOUNT_LIMIT': '5', 'QINGJUAN_RATE_WINDOW_SECONDS': '300',
        'QINGJUAN_MEDIA_ROOT': str(DATA / 'media'),
        'QINGJUAN_RECOGNITION_ROOT': str(DATA / 'recognitions'),
        'QINGJUAN_KNOWLEDGE_MAINTAINER_IDS': '', 'PYTHONDONTWRITEBYTECODE': '1',
    }
    for f in (CONFIG / 'source-config').iterdir():
        for line in f.read_text().splitlines():
            if line.startswith(('QINGJUAN_AI_API_KEY=', 'QINGJUAN_AI_BASE_URL=',
                                'QINGJUAN_AI_MODEL=', 'QINGJUAN_KNOWLEDGE_MAINTAINER_IDS=')):
                k, v = line.split('=', 1)
                settings[k] = v
    envfile = CONFIG / 'backend.env'
    envfile.write_text(''.join(k + '=' + json.dumps(v) + '\n' for k, v in settings.items()))
    envfile.chmod(0o600)
    current = BASE / 'current'
    if current.exists() or current.is_symlink():
        raise RuntimeError('A Qingjuan release is already selected')
    current.symlink_to(release)
    Path('/var/www').mkdir(exist_ok=True)
    Path('/var/www/qingjuan').symlink_to(current / 'frontend/dist')
    for p in release.rglob('*'):
        if p.is_dir():
            p.chmod(p.stat().st_mode | 0o555)
        elif p.is_file():
            p.chmod(p.stat().st_mode | 0o444)
    release.chmod(0o755)
    service = f'''[Unit]
Description=Qingjuan teacher-led assessment service
After=network.target docker.service
Requires=docker.service
[Service]
Type=simple
User=qingjuan
Group=qingjuan
WorkingDirectory={current}/backend
EnvironmentFile={envfile}
ExecStart={current}/backend/.venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 18081 --workers 1 --no-access-log --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths={DATA}/media {DATA}/recognitions
[Install]
WantedBy=multi-user.target
'''
    Path('/etc/systemd/system/qingjuan.service').write_text(service)
    run(['systemctl', 'daemon-reload'])
    run(['systemctl', 'enable', '--now', 'qingjuan.service'])
    for _ in range(45):
        try:
            request('/health/ready')
            break
        except (OSError, RuntimeError):
            time.sleep(1)
    else:
        raise RuntimeError('Qingjuan did not become ready')
    website_preserved()
    (DATA / 'deployment.json').write_text(json.dumps({'release': str(release), 'codeSha256': args.code_sha,
                                                   'dataSha256': args.data_sha, 'public': False}))
    print('STAGE_OK private service ready; all business rows and media match', flush=True)


HEADERS = '''add_header Strict-Transport-Security "max-age=604800" always;
add_header X-Frame-Options "SAMEORIGIN" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
add_header X-Content-Type-Options "nosniff" always;'''


def activate(_args):
    website_preserved()
    request('/health/ready')
    verify_data()
    original = VHOST.read_text()
    needle = '    server_name zhangbenchley.cn;'
    if original.count(needle) != 1 or '/qingjuan' in original:
        raise RuntimeError('Unexpected Nginx configuration; automatic edit refused')
    backup = AUDIT / 'nginx-before-qingjuan.conf'
    if backup.exists():
        if backup.read_text() != original:
            raise RuntimeError('Nginx differs from the preserved activation backup')
    else:
        backup.write_text(original)
    locations = f'''
location = /qingjuan {{ return 308 /qingjuan/; }}
location = /qingjuan/ {{ return 302 /qingjuan/live/login; }}
location = /qingjuan/api/v1 {{ default_type application/json; return 404 '{{"error":{{"code":"RESOURCE_NOT_FOUND","message":"接口不存在"}}}}'; }}
location ^~ /qingjuan/api/v1/ {{
    proxy_pass http://127.0.0.1:18081/api/v1/;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Forwarded "";
    proxy_set_header X-Forwarded-Host "";
    proxy_set_header X-Forwarded-Prefix "";
    proxy_request_buffering on;
    proxy_next_upstream off;
    proxy_connect_timeout 5s;
    proxy_read_timeout 190s;
    client_max_body_size 51m;
    error_page 413 = @qingjuan_too_large;
}}
location @qingjuan_too_large {{
    default_type application/json;
    {HEADERS}
    add_header Cache-Control "no-store" always;
    return 413 '{{"error":{{"code":"PAYLOAD_TOO_LARGE","message":"请求内容过大"}}}}';
}}
location ^~ /qingjuan/assets/ {{
    root /var/www;
    try_files $uri =404;
    {HEADERS}
    add_header Cache-Control "public, max-age=31536000, immutable";
    gzip on;
    gzip_vary on;
    gzip_types application/javascript text/css application/json image/svg+xml;
}}
location ^~ /qingjuan/templates/ {{
    root /var/www;
    try_files $uri =404;
    {HEADERS}
}}
location ~ ^/qingjuan/\\. {{ deny all; }}
location /qingjuan/ {{
    root /var/www;
    try_files $uri $uri/ /qingjuan/index.html;
    {HEADERS}
    add_header Cache-Control "no-cache" always;
}}
'''
    include = Path('/etc/nginx/qingjuan.locations.conf')
    include.write_text(locations)
    include.chmod(0o644)
    changed = original.replace(needle, needle + '\n    include /etc/nginx/qingjuan.locations.conf;', 1)
    try:
        VHOST.write_text(changed)
        run(['nginx', '-t'])
        run(['systemctl', 'reload', 'nginx'])
        # A successful reload command can return before new workers accept a
        # connection. Wait for the new static entry, retaining rollback on failure.
        for attempt in range(60):
            try:
                body, _ = request('/qingjuan/live/login', 'https://zhangbenchley.cn')
                if b'/qingjuan/assets/' not in body:
                    raise RuntimeError('New frontend has not become active')
                break
            except (OSError, RuntimeError):
                if attempt == 59:
                    raise
                time.sleep(0.25)
        for path in ['/qingjuan/live/login', '/qingjuan/live/teacher/questions',
                     '/qingjuan/templates/question-import-v2.zip', '/qingjuan/api/v1/me']:
            request(path, 'https://zhangbenchley.cn')
        request('/qingjuan/api/v1/missing-route', 'https://zhangbenchley.cn', 404)
        website_preserved()
    except Exception:
        VHOST.write_text(original)
        run(['nginx', '-t'])
        run(['systemctl', 'reload', 'nginx'])
        raise
    record = json.loads((DATA / 'deployment.json').read_text())
    record['public'] = True
    (DATA / 'deployment.json').write_text(json.dumps(record))
    print('ACTIVATE_OK https://zhangbenchley.cn/qingjuan/ ; website data preserved', flush=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['stage', 'activate', 'verify'])
    parser.add_argument('--code', type=Path)
    parser.add_argument('--code-sha')
    parser.add_argument('--data', type=Path)
    parser.add_argument('--data-sha')
    args = parser.parse_args()
    if args.command == 'stage':
        stage(args)
    elif args.command == 'activate':
        activate(args)
    else:
        website_preserved()
        print(json.dumps(verify_data()))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('DEPLOYMENT_STOPPED', type(exc).__name__, str(exc), flush=True)
        raise SystemExit(1)
