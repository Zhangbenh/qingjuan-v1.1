#!/usr/bin/env python3
"""Incremental Qingjuan API/Pi-client release; never bootstrap or restore production.

Run as root on the existing cloud server. The old web current pointer, frontend
bundle, media and personal website are preservation boundaries. Rollback changes
code/configuration pointers only; additive migration 008 and business data remain.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from uuid import uuid4

BASE = Path("/opt/qingjuan")
DATA = Path("/var/lib/qingjuan")
STATE_ROOT = Path("/root/.cache/qingjuan-pi-release")
DROPIN = Path("/etc/systemd/system/qingjuan.service.d/30-pi-api-release.conf")
NGINX = Path("/etc/nginx/qingjuan.locations.conf")
CONTAINER = "qingjuan-database-postgres-1"
MARK_BEGIN = "# BEGIN QINGJUAN PI CLIENT"
MARK_END = "# END QINGJUAN PI CLIENT"


class ReleaseError(RuntimeError):
    pass


def require(ok, label):
    if not ok:
        raise ReleaseError(label)


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def save(path, value):
    temporary = Path(str(path) + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.chmod(0o600)
    os.replace(temporary, path)


def run(argv, log, *, input=None, capture=False):
    result = subprocess.run([str(x) for x in argv], input=input, capture_output=True,
                            text=isinstance(input, str), timeout=1200)
    with Path(log).open("ab") as output:
        for block in (result.stdout, result.stderr):
            output.write(block.encode() if isinstance(block, str) else block)
    require(result.returncode == 0, "Private deployment operation failed; inspect retained audit state")
    return result.stdout if capture else None


def sql(statement, log):
    return run(["docker", "exec", "-i", CONTAINER, "psql", "-X", "-q", "-A", "-t",
                "-v", "ON_ERROR_STOP=1", "-U", "qingjuan_admin", "-d", "qingjuan"],
               log, input=statement, capture=True).strip()


def tree_hash(root):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), "Expected a real preservation directory")
    rows = []
    for path in sorted(root.rglob("*")):
        require(not path.is_symlink(), "A protected or release tree contains a symbolic link")
        if path.is_file():
            rows.append([path.relative_to(root).as_posix(), path.stat().st_size, digest(path)])
        else:
            require(path.is_dir(), "Unsupported release filesystem entry")
    return rows


def pointer(path):
    path = Path(path)
    require(not path.exists() or path.is_symlink(), "A release pointer is not a symbolic link")
    return os.readlink(path) if path.is_symlink() else None


def switch(path, target):
    path = Path(path)
    require(not path.exists() or path.is_symlink(), "Cannot replace a real release directory")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    if target is None:
        if path.is_symlink():
            path.unlink()
        return
    temporary = path.with_name(path.name + ".next-" + uuid4().hex[:8])
    temporary.symlink_to(target)
    os.replace(temporary, path)


def boundaries():
    return {"webPointer": pointer(BASE/"current"),
            "webRelease": str((BASE/"current").resolve(strict=True)),
            "webAssetsPointer": pointer(Path("/var/www/qingjuan")),
            "webAssets": tree_hash(Path("/var/www/qingjuan").resolve(strict=True)),
            "websitePointer": pointer(Path("/opt/personal-notebook/current")),
            "websiteFiles": tree_hash("/var/lib/personal-notebook"),
            "media": tree_hash(DATA/"media"), "recognitions": tree_hash(DATA/"recognitions"),
            "backendEnvironmentSha256": digest("/etc/qingjuan/backend.env")}


def business_hash(log):
    tables = json.loads(sql("SELECT coalesce(jsonb_agg(tablename ORDER BY tablename),'[]') FROM pg_tables WHERE schemaname='public';", log))
    require(tables and all(re.fullmatch(r"[a-z_]+", table) for table in tables), "Unexpected business table names")
    parts = ["SELECT '" + table + "' AS name,count(*) AS count,"
             "encode(sha256(convert_to(coalesce(jsonb_agg(to_jsonb(t) ORDER BY "
             "to_jsonb(t)::text COLLATE \"C\")::text,'[]'),'UTF8')),'hex') AS sha256 "
             "FROM public." + table + " t" for table in tables]
    return json.loads(sql("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; "
        "SET LOCAL TIME ZONE 'UTC'; SELECT jsonb_object_agg(name,jsonb_build_object('count',count,'sha256',sha256) ORDER BY name) FROM ("
        + " UNION ALL ".join(parts) + ") x; COMMIT;", log))


def checked_backup(args, directory, log):
    if args.backup_receipt:
        receipt = json.loads(args.backup_receipt.read_text())
    else:
        require(args.backup_script.is_file(), "A reviewed full backup script is required")
        receipt = json.loads(run([sys.executable, args.backup_script], log, capture=True))
    archive = Path(receipt["backup"])
    require(archive.is_file() and not archive.is_symlink() and archive.stat().st_size > 0
            and digest(archive) == receipt["sha256"], "Full backup archive verification failed")
    with tarfile.open(archive, "r:gz") as packed:
        names = set(packed.getnames())
        require({"database/qingjuan.dump", "metadata/release.json", "metadata/deployment.json"} <= names,
                "A database-only backup is insufficient")
        require(packed.extractfile("database/qingjuan.dump").read(5) == b"PGDMP", "Backup database format differs")
    save(directory/"backup-receipt.json", receipt)
    return receipt


def migration_plan(source, log):
    files = {path.stem: path for path in (source/"database/migrations").glob("[0-9]*.sql")}
    require(files and all(re.fullmatch(r"[0-9]{3}_[a-z0-9_]+", key) for key in files), "Unexpected migration filenames")
    ledger = dict(line.split("|", 1) for line in sql("SELECT version,checksum FROM infra.schema_migrations ORDER BY version;", log).splitlines() if line)
    require(ledger and set(ledger) <= set(files), "Release omits a previously applied migration")
    for version, checksum in ledger.items():
        require(digest(files[version]) == checksum, "An applied migration checksum differs from the release")
    pending = sorted(set(files) - set(ledger))
    require(len(pending) <= 1 and all(version.startswith("008_") for version in pending),
            "Only the additive migration 008 may be newly applied")
    eight = [version for version in files if version.startswith("008_")]
    require(len(eight) == 1 and (not pending or pending == eight), "Release must contain exactly one migration 008")
    if pending:
        content = files[pending[0]].read_text()
        require(re.search(r"^\s*(?:COMMIT|ROLLBACK|BEGIN)\s*;", content, re.I | re.M) is None,
                "Migration 008 must let the release transaction control commit")
    return files, ledger, pending


def apply_008(source, log):
    files, ledger, pending = migration_plan(source, log)
    if not pending:
        return {"applied": False, "version": next(key for key in files if key.startswith("008_"))}
    version = pending[0]
    expected = ",".join("('" + key + "','" + checksum + "')" for key, checksum in sorted(ledger.items()))
    guard = """DO $guard$ BEGIN
IF EXISTS ((SELECT version,checksum::text FROM infra.schema_migrations EXCEPT SELECT * FROM (VALUES %s) e(version,checksum))
UNION ALL (SELECT * FROM (VALUES %s) e(version,checksum) EXCEPT SELECT version,checksum::text FROM infra.schema_migrations))
THEN RAISE EXCEPTION 'Migration ledger changed'; END IF; END $guard$;
""" % (expected, expected)
    sql("BEGIN; SELECT pg_advisory_xact_lock(175033,1);\n" + guard + files[version].read_text()
        + "\nINSERT INTO infra.schema_migrations(version,checksum) VALUES ('" + version + "','" + digest(files[version]) + "'); COMMIT;", log)
    return {"applied": True, "version": version, "sha256": digest(files[version])}


def nginx_block():
    root = "/opt/qingjuan/pi-client/current"
    headers = ('add_header X-Content-Type-Options "nosniff" always;\n'
               'add_header Referrer-Policy "strict-origin-when-cross-origin" always;\n'
               'add_header X-Frame-Options "SAMEORIGIN" always;\n')
    return ("\n" + MARK_BEGIN + "\n" +
        'location = /qingjuan/pi { return 308 /qingjuan/pi/; }\n'
        'location = /qingjuan/pi/ {\n root ' + root + ';\n try_files /index.html =404;\n'
        + headers + ' add_header Cache-Control "no-cache" always;\n}\n'
        'location ~ ^/qingjuan/pi/(?:.*/)?\\. { return 404; }\n'
        'location ^~ /qingjuan/pi/assets/ {\n root ' + root + ';\n'
        ' rewrite ^/qingjuan/pi/(.*)$ /$1 break;\n try_files $uri =404;\n'
        + headers + ' add_header Cache-Control "public, max-age=31536000, immutable";\n}\n'
        'location ~ ^/qingjuan/pi/.*\\.(?:js|mjs|css|json|webmanifest|svg|png|jpg|jpeg|webp|ico|woff|woff2)$ {\n'
        ' root ' + root + ';\n rewrite ^/qingjuan/pi/(.*)$ /$1 break;\n try_files $uri =404;\n'
        + headers + ' add_header Cache-Control "no-cache" always;\n'
        ' add_header Service-Worker-Allowed "/qingjuan/pi/" always;\n}\n'
        'location /qingjuan/pi/ {\n root ' + root + ';\n'
        ' rewrite ^/qingjuan/pi/(.*)$ /$1 break;\n try_files $uri @qingjuan_pi_entry;\n'
        + headers + ' add_header Cache-Control "no-cache" always;\n}\n'
        'location @qingjuan_pi_entry {\n root ' + root + ';\n try_files /index.html =404;\n'
        + headers + ' add_header Cache-Control "no-cache" always;\n}\n' + MARK_END + "\n")


def file_record(path, directory, name):
    path = Path(path)
    require(not path.is_symlink(), "Managed configuration must not be a symbolic link")
    record = {"path": str(path), "present": path.exists()}
    if path.exists():
        target = directory/name
        shutil.copy2(path, target)
        target.chmod(0o600)
        record.update({"saved": str(target), "sha256": digest(target), "mode": stat.S_IMODE(path.stat().st_mode)})
    return record


def restore_files(state, *, skip_paths=()):
    for item in state["files"]:
        path = Path(item["path"])
        if path in skip_paths:
            continue
        if item["present"]:
            require(digest(item["saved"]) == item["sha256"], "Rollback configuration snapshot changed")
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item["saved"], path)
            path.chmod(item["mode"])
        elif path.exists():
            require(path.is_file() and not path.is_symlink(), "Rollback refuses an unexpected managed path")
            path.unlink()


def split_managed_nginx(text, *, required):
    """Split only our complete marker block; leave all other bytes untouched."""
    lines = text.splitlines(keepends=True)
    begins = [index for index, line in enumerate(lines) if line.strip() == MARK_BEGIN]
    ends = [index for index, line in enumerate(lines) if line.strip() == MARK_END]
    require(text.count(MARK_BEGIN) == len(begins) and text.count(MARK_END) == len(ends),
            "Pi nginx markers are not complete standalone lines")
    if not begins and not ends:
        require(not required, "The expected managed Pi nginx block is missing")
        return text, "", ""
    require(len(begins) == len(ends) == 1 and begins[0] < ends[0],
            "Pi nginx markers are duplicated, reversed or incomplete")
    start, stop = begins[0], ends[0] + 1
    return "".join(lines[:start]), "".join(lines[start:stop]), "".join(lines[stop:])


def rollback_nginx_text(before, current, *, require_current=True):
    _old_prefix, old_block, _old_suffix = split_managed_nginx(before, required=False)
    prefix, current_block, suffix = split_managed_nginx(current, required=require_current or bool(old_block))
    if not current_block:
        # A first deployment can fail before ever writing its nginx block.
        return current
    return prefix + old_block + suffix


def nginx_rollback_plan(state):
    snapshots = [item for item in state["files"] if Path(item["path"]) == NGINX]
    require(len(snapshots) == 1 and snapshots[0]["present"], "The complete nginx evidence snapshot is missing")
    saved = snapshots[0]
    require(digest(saved["saved"]) == saved["sha256"], "The nginx evidence snapshot hash differs")
    require(NGINX.is_file() and not NGINX.is_symlink(), "Current nginx include is not a regular file")
    required = state.get("nginxUpdated", False) or state.get("phase") in {"activated", "complete"}
    return rollback_nginx_text(Path(saved["saved"]).read_bytes().decode("utf-8"),
                               NGINX.read_bytes().decode("utf-8"), require_current=required)


def request(url, expected=200):
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Qingjuan-pi-release-check"}), timeout=12)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        body = response.read()
        require(response.status == expected, "Release HTTP status verification failed")
        return body, response.headers


def wait_for_html(url, expected):
    """Nginx reload can finish before old workers stop answering requests."""
    checksum = hashlib.sha256(expected).digest()
    for attempt in range(60):
        try:
            body, headers = request(url)
            require(hashlib.sha256(body).digest() == checksum, "Selected client HTML is not active yet")
            return body, headers
        except (OSError, ReleaseError):
            if attempt == 59:
                raise
            time.sleep(0.25)
    raise ReleaseError("Selected client HTML did not become active")


def ready():
    for _ in range(45):
        try:
            request("http://127.0.0.1:18081/health/ready")
            return
        except Exception:
            time.sleep(1)
    raise ReleaseError("Unified backend did not become ready")


def copy_release(source, target, selections):
    target.mkdir(parents=True, mode=0o755)
    for relative in selections:
        source_path = source/relative
        destination = target/relative
        if source_path.is_dir():
            tree_hash(source_path)
            shutil.copytree(source_path, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".venv", ".pytest_cache"))
        else:
            require(source_path.is_file() and not source_path.is_symlink(), "A required release input is missing")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_path, destination)
    for path in [target, *target.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)


def public_directory(path):
    path = Path(path)
    require(not path.is_symlink(), "Public release directory must not be a symbolic link")
    path.mkdir(parents=True, exist_ok=True, mode=0o755)
    path.chmod(0o755)


def prepare_offline_artifacts(wheelhouse, requirements, old_backend, new_backend, directory):
    """Freeze and trace local artifacts; only lock/hash-listed wheels are usable."""
    require(digest(old_backend/"uv.lock") == digest(new_backend/"uv.lock"),
            "Offline reuse requires the exact original web release backend uv.lock")
    require(not wheelhouse.is_symlink() and wheelhouse.is_dir() and requirements.is_file()
            and not requirements.is_symlink(), "Offline inputs must be regular local files/directories")
    wheelhouse, requirements = wheelhouse.resolve(strict=True), requirements.resolve(strict=True)
    text = requirements.read_text()
    require(re.search(r"--hash(?:=|\s+)sha256:[a-f0-9]{64}", text), "Runtime requirements must contain SHA-256 pins")
    # Prevent requirements from changing input locations or adding nested files.
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("--hash"):
            continue
        require(not line.startswith("-") and " @ " not in line and not line.startswith(("./", "../", "/")),
                "Offline requirements may contain only pinned packages and hashes")
    allowed_hashes = set(re.findall(r"sha256:([a-f0-9]{64})", text + "\n" + (new_backend/"uv.lock").read_text()))
    entries = tree_hash(wheelhouse)
    require(entries, "Offline wheelhouse is empty")
    offline = directory/"offline-inputs"
    offline.mkdir(mode=0o700)
    validated = offline/"validated-wheels"; validated.mkdir(mode=0o700)
    staged_requirements = offline/"requirements-runtime.txt"
    shutil.copyfile(requirements, staged_requirements); staged_requirements.chmod(0o600)
    require(digest(staged_requirements) == digest(requirements), "Runtime requirements changed while being copied")
    records = []
    for key, size, checksum in entries:
        selected = key.endswith(".whl") and checksum in allowed_hashes
        if selected:
            require(len(Path(key).parts) == 1, "Validated wheelhouse must be flat")
            copied = validated/key
            shutil.copyfile(wheelhouse/key, copied); copied.chmod(0o600)
            require(digest(copied) == checksum, "An offline wheel changed while being copied")
        records.append({"key": key, "bytes": size, "sha256": checksum, "usable": selected,
                        "reason": "listed in requirements/identical lock" if selected else "excluded from find-links; not a hash-listed wheel"})
    require(any(row["usable"] for row in records), "No hash-listed runtime wheels were found")
    manifest = {"formatVersion": 1, "wheelhouseSource": str(wheelhouse), "runtimeRequirementsSource": str(requirements),
                "runtimeRequirementsSha256": digest(staged_requirements), "oldBackend": str(old_backend),
                "oldUvLockSha256": digest(old_backend/"uv.lock"), "newUvLockSha256": digest(new_backend/"uv.lock"),
                "files": records, "validatedWheelhouse": str(validated), "requirements": str(staged_requirements)}
    save(directory/"offline-artifacts.json", manifest)
    return manifest


def build_backend(args, api_release, selected_backend, directory, log):
    environment = dict(os.environ, UV_PYTHON_DOWNLOADS="never", PYTHONDONTWRITEBYTECODE="1",
                       UV_PYTHON_INSTALL_DIR=str(BASE/"runtimes"))
    backend = api_release/"backend"
    offline = None
    if args.wheelhouse:
        original_backend = (BASE/"current").resolve(strict=True)/"backend"
        offline = prepare_offline_artifacts(args.wheelhouse, args.runtime_requirements,
                                            original_backend, backend, directory)
        commands = [
            [str(args.uv), "venv", "--offline", "--python", str(selected_backend/".venv/bin/python"), str(backend/".venv")],
            [str(args.uv), "pip", "sync", "--python", str(backend/".venv/bin/python"), "--offline", "--no-index",
             "--find-links", offline["validatedWheelhouse"], "--require-hashes", offline["requirements"]],
            [str(args.uv), "sync", "--project", str(backend), "--locked", "--no-dev", "--no-install-project", "--offline"],
        ]
    else:
        commands = [[str(args.uv), "sync", "--project", str(backend), "--python", str(selected_backend/".venv/bin/python"),
                     "--locked", "--no-dev", "--no-editable"]]
    for command in commands:
        with log.open("ab") as output:
            built = subprocess.run(command, env=environment, stdout=output, stderr=output, timeout=1200)
        require(built.returncode == 0, "API environment build failed; existing service is unchanged")
    # No project wheel is installed in offline mode: the service's backend cwd
    # must select this release source, exactly as python -m uvicorn will do.
    check = subprocess.run([str(backend/".venv/bin/python"), "-c", "import app,pathlib;print(pathlib.Path(app.__file__).resolve())"],
                           cwd=backend, env=environment, capture_output=True, text=True, timeout=30)
    with log.open("ab") as output:
        output.write(check.stdout.encode()); output.write(check.stderr.encode())
    require(check.returncode == 0 and Path(check.stdout.strip()) == (backend/"app/__init__.py").resolve(),
            "Backend import path does not select this release source")
    if offline:
        require(digest(offline["requirements"]) == offline["runtimeRequirementsSha256"], "Offline requirements changed during build")
        actual = tree_hash(Path(offline["validatedWheelhouse"]))
        expected = [[row["key"], row["bytes"], row["sha256"]] for row in offline["files"] if row["usable"]]
        require(actual == expected, "Validated offline wheels changed during build")
    return offline


def rollback_state(state, path, *, check_boundaries=True):
    log = path.parent/"rollback.log"
    # Validate both the retained snapshot and live marker boundary before
    # interrupting service. Never restore the whole shared nginx include.
    nginx_rollback_plan(state)
    run(["systemctl", "stop", "qingjuan.service"], log)
    restore_files(state, skip_paths=(NGINX,))
    switch(BASE/"api-current", state["pointers"]["api"])
    switch(BASE/"pi-client/current", state["pointers"]["pi"])
    # Read and merge again so unrelated changes since preflight are preserved.
    nginx_contents = nginx_rollback_plan(state)
    temporary = NGINX.with_name("." + NGINX.name + ".pi-rollback-" + uuid4().hex[:8])
    temporary.write_bytes(nginx_contents.encode("utf-8")); temporary.chmod(0o644)
    os.replace(temporary, NGINX)
    run(["systemctl", "daemon-reload"], log)
    run(["nginx", "-t"], log)
    run(["systemctl", "reload", "nginx"], log)
    run(["systemctl", "start", "qingjuan.service"], log)
    ready()
    if check_boundaries:
        require(boundaries() == state["preservation"], "Protected production files differ after rollback")
    state["phase"] = "code-and-config-rolled-back"
    state["databaseRollback"] = "none; additive 008 and all business data retained"
    state["nginxRollbackScope"] = "managed Pi marker block only; unrelated current configuration retained"
    save(path, state)
    return {"ok": True, "state": str(path), "phase": state["phase"], "databaseRestored": False}


def deploy(args):
    source = args.source.resolve(strict=True)
    dist = args.pi_dist.resolve(strict=True)
    require(source.is_dir() and dist.is_dir(), "Release source and Pi dist must exist")
    static_hashes = tree_hash(dist)
    require((dist/"index.html").is_file() and "/qingjuan/pi/" in (dist/"index.html").read_text(),
            "Pi client must be built with base /qingjuan/pi/")
    require(not any(any(part.startswith(".") for part in Path(row[0]).parts) for row in static_hashes),
            "Pi dist must not contain hidden files")
    require(NGINX.is_file() and (BASE/"current").is_symlink() and Path("/etc/qingjuan/backend.env").is_file(),
            "Expected the existing deployed service; first-install is forbidden")
    STATE_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    STATE_ROOT.chmod(0o700)
    identifier = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    directory = STATE_ROOT/identifier
    directory.mkdir(mode=0o700)
    log = directory/"release.log"
    receipt = checked_backup(args, directory, log)
    before = boundaries()
    files, ledger, _pending = migration_plan(source, log)
    api_release = BASE/"api-releases"/identifier
    pi_release = BASE/"pi-client/releases"/identifier
    public_directory(api_release.parent)
    public_directory(BASE/"pi-client")
    public_directory(pi_release.parent)
    require(not api_release.exists() and not pi_release.exists(), "Release directory already exists")
    copy_release(source, api_release, ["backend/app", "backend/pyproject.toml", "backend/uv.lock",
                                     "database/compose.yaml", "database/pg_hba.conf", "database/migrations"])
    shutil.copytree(dist, pi_release)
    for item in [pi_release, *pi_release.rglob("*")]:
        item.chmod(0o755 if item.is_dir() else 0o644)
    selected_backend = (BASE/"api-current" if (BASE/"api-current").is_symlink() else BASE/"current").resolve(strict=True)/"backend"
    offline_artifacts = build_backend(args, api_release, selected_backend, directory, log)
    for item in [api_release, *api_release.rglob("*")]:
        if not item.is_symlink():
            item.chmod(0o755 if item.is_dir() or item.stat().st_mode & 0o111 else 0o644)
    state_path = directory/"state.json"
    state = {"formatVersion": 1, "id": identifier, "phase": "staged", "backup": receipt,
             "pointers": {"api": pointer(BASE/"api-current"), "pi": pointer(BASE/"pi-client/current")},
             "preservation": before, "apiRelease": str(api_release), "piClientRelease": str(pi_release),
             "sourceMigrationChecksums": {key: digest(path) for key, path in files.items()},
             "piStaticHashes": static_hashes, "offlineArtifacts": offline_artifacts,
             "state": str(state_path), "files": []}
    for path, label in [(DROPIN, "api-dropin.before"), (NGINX, "nginx.before"),
                        (DATA/"deployment.json", "deployment.before.json"),
                        (args.installed_backup_script, "backup-script.before.py")]:
        state["files"].append(file_record(path, directory, label))
    save(state_path, state)
    require(boundaries() == before, "Production changed while staging; activation refused")
    try:
        run(["systemctl", "stop", "qingjuan.service"], log)
        business_before = business_hash(log)
        state["phase"] = "service-stopped"
        save(state_path, state)
        state["migration"] = apply_008(source, log)
        require(business_hash(log) == business_before, "Migration changed existing public business rows")
        state["phase"] = "migration-applied"
        save(state_path, state)
        switch(BASE/"api-current", str(api_release))
        switch(BASE/"pi-client/current", str(pi_release))
        public_directory(DROPIN.parent)
        DROPIN.write_text("[Service]\nWorkingDirectory=/opt/qingjuan/api-current/backend\nExecStart=\n"
            "ExecStart=/opt/qingjuan/api-current/backend/.venv/bin/python -m uvicorn app.main:create_app --factory "
            "--host 127.0.0.1 --port 18081 --workers 1 --no-access-log --proxy-headers --forwarded-allow-ips=127.0.0.1\n")
        DROPIN.chmod(0o644)
        original = NGINX.read_text()
        if MARK_BEGIN in original:
            require(original.count(MARK_BEGIN) == original.count(MARK_END) == 1, "Pi nginx markers are inconsistent")
            original = original[:original.index(MARK_BEGIN)] + original[original.index(MARK_END) + len(MARK_END):]
        NGINX.write_text(original.rstrip() + "\n" + nginx_block())
        NGINX.chmod(0o644)
        state["nginxUpdated"] = True
        save(state_path, state)
        replacement_backup = source/"deploy/backup_cloud.py"
        require(replacement_backup.is_file(), "Release must include the reviewed updated complete backup script")
        shutil.copyfile(replacement_backup, args.installed_backup_script)
        args.installed_backup_script.chmod(0o700)
        metadata = json.loads((DATA/"deployment.json").read_text())
        metadata.update({"actualBackendRelease": str(api_release), "apiReleasePointer": "/opt/qingjuan/api-current",
            "piClientRelease": str(pi_release), "piClientPointer": "/opt/qingjuan/pi-client/current",
            "piReleaseState": str(state_path)})
        save(DATA/"deployment.json", metadata)
        run(["nginx", "-t"], log)
        run(["systemctl", "daemon-reload"], log)
        run(["systemctl", "start", "qingjuan.service"], log)
        ready()
        run(["systemctl", "reload", "nginx"], log)
        html, _headers = wait_for_html(args.public_origin + "/qingjuan/pi/", (dist/"index.html").read_bytes())
        require(html == (dist/"index.html").read_bytes(), "Pi HTML differs from the selected client release")
        for key, _size, checksum in static_hashes:
            if key == "index.html":
                continue
            content, _headers = request(args.public_origin + "/qingjuan/pi/" + urllib.parse.quote(key))
            require(hashlib.sha256(content).hexdigest() == checksum, "A published Pi static asset differs")
        request(args.public_origin + "/qingjuan/pi/assets/__qingjuan_missing__.js", 404)
        request(args.public_origin + "/qingjuan/pi/__qingjuan_missing__.js", 404)
        request(args.public_origin + "/qingjuan/live/login")
        require(boundaries() == before, "Protected browser, website or media files changed")
        state["phase"] = "activated"
        save(state_path, state)
        after_receipt = json.loads(run([sys.executable, args.installed_backup_script], log, capture=True))
        require(digest(after_receipt["backup"]) == after_receipt["sha256"], "New backup archive hash differs")
        with tarfile.open(after_receipt["backup"], "r:gz") as packed:
            recorded = json.load(packed.extractfile("metadata/release.json"))
            require(recorded.get("formatVersion") == 2 and recorded.get("actualBackendRelease") == str(api_release)
                and recorded["releasePointers"]["piClient"]["resolved"] == str(pi_release)
                and recorded["releasePointers"]["web"]["resolved"] == before["webRelease"],
                "New complete backup records the wrong API/Pi/browser release")
            require(any(name.startswith("metadata/code/database/migrations/008_") for name in packed.getnames()),
                    "New complete backup omitted migration 008")
        state.update({"phase": "complete", "postReleaseBackup": after_receipt,
                      "preservationVerified": True, "unifiedBackend": True})
        save(state_path, state)
        return {"ok": True, "state": str(state_path), "apiRelease": str(api_release),
                "piClientRelease": str(pi_release), "oldWebPointerChanged": False,
                "postReleaseBackup": after_receipt, "migration": state["migration"]}
    except Exception:
        state["failure"] = "Activation or acceptance failed; automatic code/config rollback attempted"
        save(state_path, state)
        rollback_state(state, state_path)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("deploy")
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--pi-dist", type=Path, required=True)
    p.add_argument("--backup-script", type=Path, required=True)
    p.add_argument("--backup-receipt", type=Path)
    p.add_argument("--installed-backup-script", type=Path, required=True)
    p.add_argument("--uv", type=Path, default=BASE/"tools/bin/uv")
    p.add_argument("--wheelhouse", type=Path)
    p.add_argument("--runtime-requirements", type=Path)
    p.add_argument("--public-origin", default="https://zhangbenchley.cn")
    p = sub.add_parser("rollback"); p.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    require(os.geteuid() == 0, "Execute as root on the existing cloud server")
    STATE_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(STATE_ROOT/".release.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.command == "deploy":
            require(re.fullmatch(r"https://[A-Za-z0-9.-]+", args.public_origin) is not None, "Expected a plain HTTPS origin")
            require(bool(args.wheelhouse) == bool(args.runtime_requirements), "--wheelhouse and --runtime-requirements must be supplied together")
            return deploy(args)
        path = args.state.resolve(strict=True)
        require(path.is_relative_to(STATE_ROOT.resolve()), "Rollback state must be in the private release directory")
        return rollback_state(json.loads(path.read_text()), path)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except ReleaseError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        print("Incremental release failed; retained private state may require inspection.", file=sys.stderr)
        raise SystemExit(1)
