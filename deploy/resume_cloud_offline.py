#!/usr/bin/env python3
"""Continue the first deployment after official registry network timeouts.

Only the pre-database checkpoint is supported. Existing application data is
verified, never overwritten. Offline artifacts must match supplied SHA-256s.
"""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess

AUDIT = Path('/root/.cache/qingjuan-deploy/20261113T045936Z')
CODE_SHA = '77701d2278a51ac45532d0a3f04df2b5d5e3dad9822fff7b6d96af480c978354'
DATA_SHA = '10901a181bcf31ab0ac65b86e0edd947f4da2e2dc91ff01d2b94504f8fe15ecb'
INSTALLER_SHA = 'c31d67b3435af457e60f9c66467316a1c7b5f3c5f322a1dae10b824bbff58696'


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument('--wheels', type=Path, required=True)
    p.add_argument('--wheels-sha', required=True)
    p.add_argument('--image', type=Path, required=True)
    p.add_argument('--image-sha', required=True)
    p.add_argument('--image-id', required=True)
    args = p.parse_args()
    installer = AUDIT / 'cloud_install.py'
    assert hashlib.sha256(installer.read_bytes()).hexdigest() == INSTALLER_SHA
    spec = importlib.util.spec_from_file_location('qingjuan_first_install', installer)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert not (m.DATA / 'deployment.json').exists() and not (m.BASE / 'current').exists()
    assert m.digest(AUDIT / 'code-release.tar.gz') == CODE_SHA
    assert m.digest(AUDIT / 'data-migration.tar.gz') == DATA_SHA
    baseline = json.loads((AUDIT / 'migration/baseline.json').read_text())
    for directory, expected in [('media', 'mediaFiles'), ('recognitions', 'recognitionFiles')]:
        actual = [{'key': str(f.relative_to(m.DATA / directory)), 'bytes': f.stat().st_size,
                   'sha256': m.digest(f)} for f in sorted((m.DATA / directory).rglob('*')) if f.is_file()]
        assert actual == baseline[expected]
    os.chown(m.DATA, 0, 0)
    m.DATA.chmod(0o755)
    m.website_preserved()
    wheels = AUDIT / 'offline-wheels'
    m.extract(args.wheels, args.wheels_sha, wheels)
    requirement = next(wheels.rglob('requirements-runtime.txt'))
    wheelhouse = next(wheels.rglob('*.whl')).parent
    release = m.BASE / 'releases' / ('sha256-' + CODE_SHA[:20])
    m.run([m.UV, 'pip', 'sync', '--python', release / 'backend/.venv/bin/python',
           '--offline', '--no-index', '--find-links', wheelhouse, '--require-hashes',
           requirement])
    m.run([m.UV, 'sync', '--project', release / 'backend', '--locked', '--no-dev',
           '--no-install-project', '--offline'],
          env=dict(os.environ, UV_PYTHON_INSTALL_DIR=str(m.BASE / 'runtimes')))
    print('OFFLINE_PYTHON_READY', flush=True)
    assert m.digest(args.image) == args.image_sha
    m.run(['docker', 'load', '--input', args.image])
    info = json.loads(subprocess.check_output(['docker', 'image', 'inspect', args.image_id], text=True))[0]
    assert info['Architecture'] == 'amd64' and info['Os'] == 'linux'
    management = m.BASE / 'management'
    compose = management / 'database/compose.yaml'
    content = compose.read_text()
    old = 'postgres:17-alpine@sha256:3540c0362c809df084ffac0ae69fe794515f9de92692f02178bcdce0ef0302ac'
    assert content.count(old) == 1
    compose.write_text(content.replace(old, args.image_id))
    m.run(['python3', management / 'database/manage.py', 'up'])
    # Continue the reviewed installer at its first post-bootstrap checkpoint.
    tree = ast.parse(installer.read_text())
    stage = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'stage')
    start = next(i for i, n in enumerate(stage.body)
                 if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                 and isinstance(n.value.func, ast.Name) and n.value.func.id == 'print'
                 and n.value.args and isinstance(n.value.args[0], ast.Constant)
                 and n.value.args[0].value == 'POSTGRES17_READY')
    namespace = dict(m.__dict__, release=release, management=management,
                     args=argparse.Namespace(code_sha=CODE_SHA, data_sha=DATA_SHA))
    exec(compile(ast.Module(body=stage.body[start:], type_ignores=[]), str(installer), 'exec'), namespace)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('OFFLINE_RESUME_STOPPED', type(exc).__name__, str(exc), flush=True)
        raise SystemExit(1)
