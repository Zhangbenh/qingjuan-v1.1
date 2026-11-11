#!/usr/bin/env python3
"""Manage the isolated Qingjuan database using Python's standard library."""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import uuid

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
STATE = ROOT / ".local-database"
ENV_FILE = STATE / "credentials.env"
MAIN_DB = "qingjuan"
ADMIN = "qingjuan_admin"
APP = "qingjuan_app"
COMPOSE = ["docker", "compose", "--env-file", str(ENV_FILE), "-f", str(BASE / "compose.yaml")]


def config() -> dict[str, str]:
    if not ENV_FILE.exists():
        return {}
    return dict(line.split("=", 1) for line in ENV_FILE.read_text().splitlines() if line and not line.startswith("#"))


def redact(text: str) -> str:
    for key, value in config().items():
        if "PASSWORD" in key and value:
            text = text.replace(value, "[redacted]")
    return text


def run(command: list[str], *, data: str | None = None, capture: bool = False, env: dict | None = None) -> str:
    result = subprocess.run(command, input=data, text=True, capture_output=True, env=env)
    if result.returncode:
        raise RuntimeError(redact((result.stderr or result.stdout).strip()) or f"Command failed ({result.returncode})")
    if not capture:
        if result.stdout.strip():
            print(redact(result.stdout.strip()), flush=True)
        if result.stderr.strip():
            print(redact(result.stderr.strip()), file=sys.stderr, flush=True)
    return result.stdout


def ensure_config() -> None:
    STATE.mkdir(mode=0o700, exist_ok=True)
    STATE.chmod(0o700)
    if not ENV_FILE.exists():
        existing_volume = subprocess.run(["docker", "volume", "inspect", "qingjuan-database_database-data"], capture_output=True)
        if existing_volume.returncode == 0:
            raise RuntimeError("The database volume already exists but its credentials file is missing. Restore the original credentials; new passwords were not generated.")
        values = {
            "QINGJUAN_DB_PORT": "15433",
            "QINGJUAN_ADMIN_PASSWORD": secrets.token_urlsafe(32),
            "QINGJUAN_APP_PASSWORD": secrets.token_urlsafe(32),
        }
        descriptor = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            handle.write("# Local credentials. Do not commit or share.\n")
            handle.write("".join(f"{key}={value}\n" for key, value in values.items()))
    ENV_FILE.chmod(0o600)
    if not all(config().get(key) for key in ("QINGJUAN_ADMIN_PASSWORD", "QINGJUAN_APP_PASSWORD")):
        raise RuntimeError("Local credentials are incomplete; existing credentials were not overwritten.")


def sql_command(database: str) -> list[str]:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", database):
        raise ValueError("Invalid database identifier")
    return COMPOSE + ["exec", "-T", "postgres", "psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-U", ADMIN, "-d", database]


def sql(text: str, database: str = MAIN_DB, *, capture: bool = False) -> str:
    return run(sql_command(database), data="\\set VERBOSITY terse\n" + text, capture=capture)


def ensure_image() -> None:
    import json

    # compose.yaml itself is the reproducible source of the pinned image.
    image = next(line.split("image:", 1)[1].strip() for line in (BASE / "compose.yaml").read_text().splitlines() if "image:" in line)
    present = subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0
    if present:
        return
    print("Pulling the pinned public PostgreSQL image…", flush=True)
    endpoint = run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture=True).strip()
    if not endpoint.startswith("unix://"):
        raise RuntimeError("This setup expects a local Docker engine (unix socket).")
    # A separate public-pull configuration avoids modifying the user's Docker
    # credentials and avoids a stalled desktop credential helper.
    with tempfile.TemporaryDirectory(prefix="qingjuan-public-pull-") as directory:
        Path(directory, "config.json").write_text(json.dumps({"auths": {}}))
        env = dict(os.environ, DOCKER_CONFIG=directory, DOCKER_HOST=endpoint)
        run(["docker", "pull", image], env=env)


def bootstrap_role() -> None:
    sql("""
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'qingjuan_app') THEN
    CREATE ROLE qingjuan_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
END $$;
\\getenv app_password QINGJUAN_APP_PASSWORD
ALTER ROLE qingjuan_app PASSWORD :'app_password';
""", "postgres", capture=True)


def migrate(database: str = MAIN_DB) -> None:
    sql("""
BEGIN;
CREATE SCHEMA IF NOT EXISTS infra;
REVOKE ALL ON SCHEMA infra FROM PUBLIC;
CREATE TABLE IF NOT EXISTS infra.schema_migrations (
  version text PRIMARY KEY,
  checksum char(64) NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
);
COMMIT;
""", database, capture=True)
    applied = dict(line.split("|", 1) for line in sql("SELECT version, checksum FROM infra.schema_migrations ORDER BY version;", database, capture=True).splitlines() if line)
    files = sorted((BASE / "migrations").glob("[0-9]*.sql"))
    if not files:
        raise RuntimeError("No migrations found; database schema was not created.")
    for path in files:
        version = path.stem
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if version in applied:
            if applied[version] != digest:
                raise RuntimeError(f"Migration checksum mismatch: {path.name}. Never edit an applied migration; add a new migration instead.")
            print(f"Already applied: {path.name}", flush=True)
            continue
        if not re.fullmatch(r"[a-zA-Z0-9_]+", version):
            raise RuntimeError("Unsafe migration filename")
        sql("BEGIN;\nSELECT pg_advisory_xact_lock(175033, 1);\n" + path.read_text() + f"\nINSERT INTO infra.schema_migrations(version, checksum) VALUES ('{version}', '{digest}');\nCOMMIT;\n", database, capture=True)
        print(f"Applied: {path.name}", flush=True)
    sql(f"""
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE {database} FROM PUBLIC;
GRANT CONNECT ON DATABASE {database} TO {APP};
GRANT USAGE ON SCHEMA public TO {APP};
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP};
REVOKE ALL ON SCHEMA auth FROM PUBLIC;
GRANT USAGE ON SCHEMA auth TO {APP};
GRANT SELECT, INSERT, UPDATE, DELETE ON auth.sessions TO {APP};
REVOKE ALL ON SCHEMA infra FROM {APP};
""", database, capture=True)


def status() -> None:
    run(COMPOSE + ["ps", "--format", "table"])
    print("\nDatabase: qingjuan; application role: qingjuan_app", flush=True)
    print("Local endpoint: 127.0.0.1:" + config().get("QINGJUAN_DB_PORT", "15433"), flush=True)
    print(sql("SELECT version();\nSELECT 'migration=' || version FROM infra.schema_migrations;\nSELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name;", capture=True).strip())
    tables = sql("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename;", capture=True).splitlines()
    for name in tables:
        if not re.fullmatch(r"[a-z_]+", name):
            raise RuntimeError("Unexpected table name")
        print(f"{name}: {sql(f'SELECT count(*) FROM public.{name};', capture=True).strip()} rows")
    print(f"auth.sessions: {sql('SELECT count(*) FROM auth.sessions;', capture=True).strip()} technical rows")


def verify_app_login(database: str) -> None:
    query = """SELECT current_user, (SELECT count(*) FROM public.users),
      (SELECT rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname=current_user),
      has_schema_privilege(current_user,'infra','USAGE'),
      has_schema_privilege(current_user,'public','CREATE'),
      has_schema_privilege(current_user,'auth','USAGE'),
      has_schema_privilege(current_user,'auth','CREATE'),
      has_table_privilege(current_user,'auth.sessions','SELECT'),
      has_table_privilege(current_user,'auth.sessions','INSERT'),
      has_table_privilege(current_user,'auth.sessions','UPDATE'),
      has_table_privilege(current_user,'auth.sessions','DELETE'),
      has_table_privilege(current_user,'auth.sessions','TRUNCATE');
      SELECT count(*) FROM auth.sessions;
"""
    output = run(COMPOSE + ["exec", "-T", "postgres", "sh", "-c", 'PGPASSWORD="$QINGJUAN_APP_PASSWORD" exec psql -X -qAt -v ON_ERROR_STOP=1 -h 127.0.0.1 -U qingjuan_app -d "$1"', "sh", database], data=query, capture=True)
    lines = output.strip().splitlines()
    parts = lines[0].split("|") if lines else []
    expected = ["f", "f", "f", "t", "f", "t", "t", "t", "t", "f"]
    if len(lines) != 2 or len(parts) != 12 or parts[0] != APP or parts[2:] != expected or not lines[1].isdigit():
        raise RuntimeError("Application login or privilege verification failed")
    negative = subprocess.run(COMPOSE + ["exec", "-T", "postgres", "sh", "-c", 'PGPASSWORD="intentional-invalid-test-password" exec psql -X -qAt -h 127.0.0.1 -U qingjuan_app -d "$1" -c "SELECT 1"', "sh", database], capture_output=True, text=True)
    if negative.returncode == 0 or "password authentication failed" not in negative.stderr:
        raise RuntimeError("TCP connections did not reject an incorrect database password")
    print("PASS application password authentication and restricted database privileges", flush=True)


def revoke_restored_sessions(database: str = MAIN_DB) -> None:
    """Invalidate restored credentials before the recovered service is opened."""
    output = sql("""
WITH revoked AS (
  UPDATE auth.sessions
  SET revoked_at = greatest(clock_timestamp(), created_at), revoked_reason = 'restored'
  WHERE revoked_at IS NULL
  RETURNING id
)
SELECT count(*) FROM revoked;
""", database, capture=True).strip()
    print(f"Revoked {output} previously unrevoked restored sessions", flush=True)


def verify_dump_restore(database: str) -> None:
    """Restore nonempty test data into another disposable database."""
    restored = database + "_restore"
    if not database.startswith("qingjuan_verify_"):
        raise RuntimeError("Backup verification is limited to disposable databases")
    archive = subprocess.run(COMPOSE + ["exec", "-T", "postgres", "pg_dump", "-U", ADMIN, "-d", database, "-Fc"], capture_output=True)
    if archive.returncode:
        raise RuntimeError(redact(archive.stderr.decode()))
    sql(f"CREATE DATABASE {restored};", "postgres", capture=True)
    try:
        result = subprocess.run(COMPOSE + ["exec", "-T", "postgres", "pg_restore", "--exit-on-error", "--single-transaction", "--no-owner", "--no-privileges", "-U", ADMIN, "-d", restored], input=archive.stdout, capture_output=True)
        if result.returncode:
            raise RuntimeError(redact(result.stderr.decode()))
        tables = sql("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ('public','auth') ORDER BY schemaname,tablename;", database, capture=True).splitlines()
        for table in tables:
            if not re.fullmatch(r"(?:public|auth)\.[a-z_]+", table):
                raise RuntimeError("Unexpected test table name")
            query = f"SELECT md5(coalesce(jsonb_agg(to_jsonb(t) ORDER BY id)::text, '[]')) FROM {table} t;"
            if sql(query, database, capture=True) != sql(query, restored, capture=True):
                raise RuntimeError(f"Restored records differ: {table}")
        if sql("SELECT version,checksum FROM infra.schema_migrations ORDER BY version;", database, capture=True) != sql("SELECT version,checksum FROM infra.schema_migrations ORDER BY version;", restored, capture=True):
            raise RuntimeError("Restored migration history differs")
        # Reapply permissions after a no-ACL verification restore; existing
        # migration checksums must still match, with no schema replay.
        migrate(restored)
        verify_app_login(restored)
        if int(sql("SELECT count(*) FROM auth.sessions WHERE revoked_at IS NULL;", restored, capture=True)) == 0:
            raise RuntimeError("Restore verification requires unrevoked session fixtures")
        existing_revoked = sql("SELECT id,revoked_at,revoked_reason FROM auth.sessions WHERE revoked_at IS NOT NULL ORDER BY id;", restored, capture=True)
        existing_ids = {line.split("|", 1)[0] for line in existing_revoked.splitlines()}
        revoke_restored_sessions(restored)
        if sql("SELECT count(*) FROM auth.sessions WHERE revoked_at IS NULL;", restored, capture=True).strip() != "0":
            raise RuntimeError("Recovered credentials were not all revoked")
        all_revoked = sql("SELECT id,revoked_at,revoked_reason FROM auth.sessions ORDER BY id;", restored, capture=True)
        preserved = [line for line in all_revoked.splitlines() if line.split("|", 1)[0] in existing_ids]
        if existing_revoked.splitlines() != preserved:
            raise RuntimeError("Restore invalidation changed existing revocation history")
        first_revocation = sql("SELECT id,revoked_at,revoked_reason FROM auth.sessions ORDER BY id;", restored, capture=True)
        revoke_restored_sessions(restored)
        if first_revocation != sql("SELECT id,revoked_at,revoked_reason FROM auth.sessions ORDER BY id;", restored, capture=True):
            raise RuntimeError("Repeated restore invalidation was not idempotent")
        print("PASS backup restore preserves all business/session records and migration history, then revokes restored credentials", flush=True)
    finally:
        sql(f"DROP DATABASE {restored} WITH (FORCE);", "postgres", capture=True)


def test() -> None:
    name = "qingjuan_verify_" + uuid.uuid4().hex[:12]
    test_files = sorted((BASE / "tests").glob("[0-9]*.sql"))
    if not test_files:
        raise RuntimeError("No contract tests found")
    sql(f"CREATE DATABASE {name};", "postgres", capture=True)
    try:
        print(f"Isolated verification database: {name}", flush=True)
        migrate(name)
        for path in test_files:
            print(f"Running {path.name}", flush=True)
            sql(path.read_text(), name)
        verify_app_login(name)
        import importlib.util
        concurrency_path = BASE / "concurrency_checks.py"
        if not concurrency_path.exists():
            raise RuntimeError("Concurrency verification script is missing")
        spec = importlib.util.spec_from_file_location("qingjuan_concurrency", concurrency_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.verify(name, sql, sql_command, redact)
        verify_dump_restore(name)
        print("PASS all database verification checks", flush=True)
    finally:
        # Only the randomly generated test database is disposable. The main
        # database and its persistent volume have no reset/drop command here.
        if not name.startswith("qingjuan_verify_"):
            raise RuntimeError("Refusing to drop a non-test database")
        sql(f"DROP DATABASE {name} WITH (FORCE);", "postgres", capture=True)
        print("Removed isolated verification database", flush=True)


def backup() -> None:
    directory = STATE / "backups"
    directory.mkdir(mode=0o700, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = directory / f"qingjuan-{stamp}-{uuid.uuid4().hex[:6]}.dump"
    with target.open("xb") as handle:
        target.chmod(0o600)
        result = subprocess.run(COMPOSE + ["exec", "-T", "postgres", "pg_dump", "-U", ADMIN, "-d", MAIN_DB, "-Fc"], stdout=handle, stderr=subprocess.PIPE)
    if result.returncode:
        target.unlink(missing_ok=True)
        raise RuntimeError(redact(result.stderr.decode()))
    print(f"Created database backup: {target}", flush=True)
    print("Image/object files are not included in this database-only backup.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="青卷 PostgreSQL 本地管理（不会删除主库或数据卷）")
    parser.add_argument("command", choices=["up", "migrate", "status", "psql", "test", "stop", "backup", "revoke-restored-sessions"])
    args = parser.parse_args()
    if args.command == "up":
        ensure_config()
    elif not ENV_FILE.exists():
        raise RuntimeError("Database is not initialized. Run: python3 database/manage.py up")
    if args.command == "psql":
        # Interactive terminal only; never print connection passwords.
        raise SystemExit(subprocess.call(COMPOSE + ["exec", "postgres", "psql", "-X", "-U", ADMIN, "-d", MAIN_DB]))
    with (STATE / "manage.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == "up":
            ensure_image()
            run(COMPOSE + ["up", "-d", "--wait", "--wait-timeout", "60"])
            bootstrap_role()
            migrate()
            verify_app_login(MAIN_DB)
            with socket.create_connection(("127.0.0.1", int(config().get("QINGJUAN_DB_PORT", "15433"))), timeout=3):
                pass
            print("Ready: qingjuan at 127.0.0.1:" + config().get("QINGJUAN_DB_PORT", "15433"), flush=True)
        elif args.command == "migrate":
            bootstrap_role()
            migrate()
        elif args.command == "status":
            status()
        elif args.command == "test":
            test()
        elif args.command == "stop":
            run(COMPOSE + ["stop"])
        elif args.command == "backup":
            backup()
        elif args.command == "revoke-restored-sessions":
            revoke_restored_sessions()


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as exc:
        print("ERROR: " + redact(str(exc)), file=sys.stderr)
        raise SystemExit(1)
