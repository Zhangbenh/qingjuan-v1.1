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


def migrate(database: str = MAIN_DB, *, through: str | None = None) -> None:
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
    if through is not None:
        if through not in {path.stem for path in files}:
            raise RuntimeError("Unknown verification migration boundary")
        files = [path for path in files if path.stem <= through]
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
BEGIN;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE {database} FROM PUBLIC;
GRANT CONNECT ON DATABASE {database} TO {APP};
GRANT USAGE ON SCHEMA public TO {APP};
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP};
-- A successful import receipt is append-only, including permission reapplication
-- after a repeated migrate or a --no-privileges verification restore.
REVOKE ALL ON public.question_imports FROM PUBLIC;
REVOKE ALL ON public.question_imports FROM {APP};
GRANT SELECT, INSERT ON public.question_imports TO {APP};
-- Directory entries are retained permanently; associations are replaced by
-- insert/delete differences. Keep these limits on repeated grants/restores.
DO $permissions$
BEGIN
  IF to_regclass('public.knowledge_nodes') IS NOT NULL THEN
    REVOKE DELETE ON public.knowledge_nodes FROM {APP};
    REVOKE UPDATE ON public.question_knowledge_links FROM {APP};
  END IF;
  IF to_regclass('public.question_recognition_jobs') IS NOT NULL THEN
    REVOKE DELETE,TRUNCATE ON public.question_recognition_jobs FROM {APP};
  END IF;
  IF to_regclass('public.question_import_jobs') IS NOT NULL THEN
    REVOKE DELETE,TRUNCATE ON public.question_import_jobs,public.question_import_items FROM {APP};
  END IF;
  IF to_regclass('public.admin_audit_log') IS NOT NULL THEN
    REVOKE ALL ON public.admin_audit_log FROM PUBLIC;
    REVOKE UPDATE, DELETE, TRUNCATE ON public.admin_audit_log FROM {APP};
    GRANT SELECT, INSERT ON public.admin_audit_log TO {APP};
  END IF;
  IF to_regclass('public.ai_import_keys') IS NOT NULL THEN
    REVOKE ALL ON public.ai_import_keys, public.ai_import_batches, public.ai_import_items FROM PUBLIC;
    REVOKE DELETE, TRUNCATE ON public.ai_import_keys, public.ai_import_batches, public.ai_import_items FROM {APP};
    GRANT SELECT, INSERT, UPDATE ON public.ai_import_keys, public.ai_import_batches, public.ai_import_items TO {APP};
  END IF;
  IF to_regclass('public.qj_question_import_sources') IS NOT NULL THEN
    REVOKE ALL ON public.qj_question_import_sources FROM PUBLIC, {APP};
    GRANT SELECT ON public.qj_question_import_sources TO {APP};
  END IF;
END $permissions$;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;
GRANT USAGE ON SCHEMA auth TO {APP};
GRANT SELECT, INSERT, UPDATE, DELETE ON auth.sessions TO {APP};
REVOKE ALL ON SCHEMA infra FROM {APP};
COMMIT;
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
      has_table_privilege(current_user,'auth.sessions','TRUNCATE'),
      has_table_privilege(current_user,'public.question_imports','SELECT'),
      has_table_privilege(current_user,'public.question_imports','INSERT'),
      has_table_privilege(current_user,'public.question_imports','UPDATE'),
      has_table_privilege(current_user,'public.question_imports','DELETE'),
      has_table_privilege(current_user,'public.question_imports','TRUNCATE');
      SELECT count(*) FROM auth.sessions;
      SELECT count(*) FROM public.question_imports;
      SELECT CASE WHEN to_regclass('public.knowledge_nodes') IS NULL THEN true ELSE
        has_table_privilege(current_user,'public.knowledge_nodes','SELECT')
        AND has_table_privilege(current_user,'public.knowledge_nodes','INSERT')
        AND has_table_privilege(current_user,'public.knowledge_nodes','UPDATE')
        AND NOT has_table_privilege(current_user,'public.knowledge_nodes','DELETE')
        AND NOT has_table_privilege(current_user,'public.knowledge_nodes','TRUNCATE')
        AND has_table_privilege(current_user,'public.question_knowledge_links','SELECT')
        AND has_table_privilege(current_user,'public.question_knowledge_links','INSERT')
        AND has_table_privilege(current_user,'public.question_knowledge_links','DELETE')
        AND NOT has_table_privilege(current_user,'public.question_knowledge_links','UPDATE')
        AND NOT has_table_privilege(current_user,'public.question_knowledge_links','TRUNCATE') END;
      SELECT CASE WHEN to_regclass('public.question_recognition_jobs') IS NULL THEN true ELSE
        has_table_privilege(current_user,'public.question_recognition_jobs','SELECT')
        AND has_table_privilege(current_user,'public.question_recognition_jobs','INSERT')
        AND has_table_privilege(current_user,'public.question_recognition_jobs','UPDATE')
        AND NOT has_table_privilege(current_user,'public.question_recognition_jobs','DELETE')
        AND NOT has_table_privilege(current_user,'public.question_recognition_jobs','TRUNCATE') END;
      SELECT CASE WHEN to_regclass('public.question_import_jobs') IS NULL THEN true ELSE
        has_table_privilege(current_user,'public.question_import_jobs','SELECT')
        AND has_table_privilege(current_user,'public.question_import_jobs','INSERT')
        AND has_table_privilege(current_user,'public.question_import_jobs','UPDATE')
        AND NOT has_table_privilege(current_user,'public.question_import_jobs','DELETE')
        AND NOT has_table_privilege(current_user,'public.question_import_jobs','TRUNCATE')
        AND has_table_privilege(current_user,'public.question_import_items','SELECT')
        AND has_table_privilege(current_user,'public.question_import_items','INSERT')
        AND has_table_privilege(current_user,'public.question_import_items','UPDATE')
        AND NOT has_table_privilege(current_user,'public.question_import_items','DELETE')
        AND NOT has_table_privilege(current_user,'public.question_import_items','TRUNCATE') END;
      SELECT CASE WHEN to_regclass('public.admin_audit_log') IS NULL THEN true ELSE
        has_table_privilege(current_user,'public.admin_audit_log','SELECT')
        AND has_table_privilege(current_user,'public.admin_audit_log','INSERT')
        AND NOT has_table_privilege(current_user,'public.admin_audit_log','UPDATE')
        AND NOT has_table_privilege(current_user,'public.admin_audit_log','DELETE')
        AND NOT has_table_privilege(current_user,'public.admin_audit_log','TRUNCATE') END;
      SELECT CASE WHEN to_regclass('public.ai_import_keys') IS NULL THEN true ELSE
        has_table_privilege(current_user,'public.ai_import_keys','SELECT')
        AND has_table_privilege(current_user,'public.ai_import_keys','INSERT')
        AND has_table_privilege(current_user,'public.ai_import_keys','UPDATE')
        AND NOT has_table_privilege(current_user,'public.ai_import_keys','DELETE')
        AND NOT has_table_privilege(current_user,'public.ai_import_keys','TRUNCATE')
        AND has_table_privilege(current_user,'public.ai_import_batches','SELECT')
        AND has_table_privilege(current_user,'public.ai_import_batches','INSERT')
        AND has_table_privilege(current_user,'public.ai_import_batches','UPDATE')
        AND NOT has_table_privilege(current_user,'public.ai_import_batches','DELETE')
        AND NOT has_table_privilege(current_user,'public.ai_import_batches','TRUNCATE')
        AND has_table_privilege(current_user,'public.ai_import_items','SELECT')
        AND has_table_privilege(current_user,'public.ai_import_items','INSERT')
        AND has_table_privilege(current_user,'public.ai_import_items','UPDATE')
        AND NOT has_table_privilege(current_user,'public.ai_import_items','DELETE')
        AND NOT has_table_privilege(current_user,'public.ai_import_items','TRUNCATE') END;
"""
    output = run(COMPOSE + ["exec", "-T", "postgres", "sh", "-c", 'PGPASSWORD="$QINGJUAN_APP_PASSWORD" exec psql -X -qAt -v ON_ERROR_STOP=1 -h 127.0.0.1 -U qingjuan_app -d "$1"', "sh", database], data=query, capture=True)
    lines = output.strip().splitlines()
    parts = lines[0].split("|") if lines else []
    expected = ["f", "f", "f", "t", "f", "t", "t", "t", "t", "f", "t", "t", "f", "f", "f"]
    if len(lines) != 8 or len(parts) != 17 or parts[0] != APP or parts[2:] != expected or not all(line.isdigit() for line in lines[1:3]) or lines[3:] != ['t','t','t','t','t']:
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
            query = f"SELECT md5(coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text)::text, '[]')) FROM {table} t;"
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
        print("PASS backup restore preserves all business/session/import-receipt records and migration history, then revokes restored credentials", flush=True)
    finally:
        sql(f"DROP DATABASE {restored} WITH (FORCE);", "postgres", capture=True)


def verify_student_attempt_upgrade_rejection(database: str) -> None:
    """An inconsistent historic timed start must abort only its disposable clone."""
    if not database.startswith("qingjuan_verify_"):
        raise RuntimeError("Student attempt upgrade checks require a disposable database")
    rejected = database + "_invalid_attempt"
    sql(f"CREATE DATABASE {rejected} WITH TEMPLATE {database};", "postgres", capture=True)
    try:
        # 005 allowed this shape because real student opening was not implemented.
        # 006 must report it instead of inventing a different historical start.
        sql("""UPDATE public.task_students SET status='draft',started_at='2030-12-31T23:59:59Z'
          WHERE id='60000000-0000-4000-8000-000000000901';""", rejected, capture=True)
        before = sql("SELECT md5(jsonb_agg(to_jsonb(s) ORDER BY id)::text) FROM public.task_students s;", rejected, capture=True)
        try:
            migrate(rejected)
        except RuntimeError as error:
            if "historic timed attempt is inconsistent" not in str(error):
                raise
        else:
            raise RuntimeError("Student attempt upgrade accepted an inconsistent historic start")
        state = sql("""SELECT
          (SELECT count(*) FROM information_schema.columns WHERE table_schema='public'
            AND table_name='task_students' AND column_name IN('effective_deadline_at','submission_source')),
          (SELECT count(*) FROM infra.schema_migrations WHERE version='006_student_attempts'),
          (SELECT count(*) FROM pg_trigger WHERE tgrelid='public.task_students'::regclass
            AND tgname IN('task_students_guard','z_touch') AND tgenabled='O');""", rejected, capture=True).strip()
        after = sql("SELECT md5(jsonb_agg(to_jsonb(s) ORDER BY id)::text) FROM public.task_students s;", rejected, capture=True)
        if state != "0|0|2" or after != before:
            raise RuntimeError("Rejected student attempt upgrade did not roll back atomically")
        print("PASS 006 rejects inconsistent history and rolls back columns, rows, guards and migration record", flush=True)
    finally:
        sql(f"DROP DATABASE {rejected} WITH (FORCE);", "postgres", capture=True)


def test() -> None:
    name = "qingjuan_verify_" + uuid.uuid4().hex[:12]
    test_files = sorted((BASE / "tests").glob("[0-9]*.sql"))
    if not test_files:
        raise RuntimeError("No contract tests found")
    sql(f"CREATE DATABASE {name};", "postgres", capture=True)
    try:
        print(f"Isolated verification database: {name}", flush=True)
        # Populate real pre-timing records, then prove the additive upgrade does
        # not rewrite any publication, recipient, answer or profile timestamp.
        # This boundary is used only in the randomly named verification database.
        migrate(name, through="003_question_imports")
        legacy_files = [path for path in test_files if path.stem < "004_task_timing"]
        for path in legacy_files:
            print(f"Running {path.name} before timing upgrade", flush=True)
            sql(path.read_text(), name)
        tables = sql("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ('public','auth') ORDER BY schemaname,tablename;", name, capture=True).splitlines()
        before = {}
        for table in tables:
            if not re.fullmatch(r"(?:public|auth)\.[a-z_]+", table):
                raise RuntimeError("Unexpected verification table name")
            before[table] = sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY id),'[]') FROM {table} t;", name, capture=True)
        migrate(name, through="004_task_timing")
        for table, previous in before.items():
            value = "to_jsonb(t)-ARRAY['opens_at','closes_at','time_limit_minutes']" if table == "public.tasks" else "to_jsonb(t)"
            current = sql(f"SELECT coalesce(jsonb_agg({value} ORDER BY id),'[]') FROM {table} t;", name, capture=True)
            if current != previous:
                raise RuntimeError(f"Timing upgrade changed pre-existing records: {table}")
        if sql("SELECT count(*) FROM public.tasks WHERE opens_at IS NOT NULL OR closes_at IS NOT NULL OR time_limit_minutes IS NOT NULL;", name, capture=True).strip() != "0":
            raise RuntimeError("Timing upgrade changed legacy manual timing")
        print("PASS 004 preserves all pre-existing records and timestamps; legacy timing remains NULL", flush=True)
        for path in test_files:
            if path in legacy_files or path.stem >= "005_knowledge":
                continue
            print(f"Running {path.name}", flush=True)
            sql(path.read_text(), name)
        # The legacy fixtures intentionally precede the new mandatory links.
        # Prove 005 is additive before its test file backfills those fixtures.
        before_knowledge = {
            table: sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY id),'[]') FROM {table} t;", name, capture=True)
            for table in tables
        }
        migrate(name, through="005_knowledge")
        for table, previous in before_knowledge.items():
            if sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY id),'[]') FROM {table} t;", name, capture=True) != previous:
                raise RuntimeError(f"Knowledge upgrade changed pre-existing records: {table}")
        print("PASS 005 preserves all pre-existing business data and historical snapshots", flush=True)
        for path in test_files:
            if path.stem < "005_knowledge" or path.stem >= "006_student_attempts":
                continue
            print(f"Running {path.name}", flush=True)
            sql(path.read_text(), name)
        attempt_tests = BASE / "tests" / "006_student_attempts.sql"
        print("Preparing historic student attempts before 006", flush=True)
        sql("\\set student_attempts_prepare 1\n" + attempt_tests.read_text(), name)
        verify_student_attempt_upgrade_rejection(name)
        attempt_tables = sql("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ('public','auth') ORDER BY schemaname,tablename;", name, capture=True).splitlines()
        before_attempts = {}
        for table in attempt_tables:
            if not re.fullmatch(r"(?:public|auth)\.[a-z_]+", table):
                raise RuntimeError("Unexpected student attempt verification table name")
            before_attempts[table] = sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]') FROM {table} t;", name, capture=True)
        migrate(name, through="006_student_attempts")
        for table, previous in before_attempts.items():
            value = "to_jsonb(t)-ARRAY['effective_deadline_at','submission_source']" if table == "public.task_students" else "to_jsonb(t)"
            current = sql(f"SELECT coalesce(jsonb_agg({value} ORDER BY ({value})::text),'[]') FROM {table} t;", name, capture=True)
            if current != previous:
                raise RuntimeError(f"Student attempt upgrade changed historic fields or timestamps: {table}")
        print("PASS 006 preserves every pre-existing field and timestamp while fixing only timed draft deadlines", flush=True)
        for path in test_files:
            if path.stem < "006_student_attempts" or path.stem >= "007_question_drafts_recognition":
                continue
            print(f"Running {path.name}", flush=True)
            sql(path.read_text(), name)
        before_drafts = {
            table: sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]') FROM {table} t;", name, capture=True)
            for table in attempt_tables
        }
        migrate(name, through="007_question_drafts_recognition")
        for table, previous in before_drafts.items():
            value = "to_jsonb(t)-ARRAY['recognition_job_id','source_item_key','confirmed_by','confirmed_at']" if table == "public.questions" else "to_jsonb(t)"
            current = sql(f"SELECT coalesce(jsonb_agg({value} ORDER BY ({value})::text),'[]') FROM {table} t;", name, capture=True)
            if current != previous:
                raise RuntimeError(f"Question draft upgrade changed historic fields or timestamps: {table}")
        print("PASS 007 preserves all original business fields, timestamps and paper snapshots", flush=True)
        for path in test_files:
            if path.stem < "007_question_drafts_recognition" or path.stem >= "008_pi_sessions":
                continue
            print(f"Running {path.name}", flush=True)
            sql(path.read_text(), name)
        # Each preservation assertion must apply only its own migration. 008 adds
        # a web policy to historic sessions; that addition must not be mistaken
        # for a 007 rewrite, nor may it hide changes to any existing session field.
        pi_tables = sql("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ('public','auth') ORDER BY schemaname,tablename;", name, capture=True).splitlines()
        before_pi = {}
        for table in pi_tables:
            if not re.fullmatch(r"(?:public|auth)\.[a-z_]+", table):
                raise RuntimeError("Unexpected Pi session verification table name")
            before_pi[table] = sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]') FROM {table} t;", name, capture=True)
        migrate(name, through="008_pi_sessions")
        for table, previous in before_pi.items():
            value = "to_jsonb(t)-'policy'" if table == "auth.sessions" else "to_jsonb(t)"
            current = sql(f"SELECT coalesce(jsonb_agg({value} ORDER BY ({value})::text),'[]') FROM {table} t;", name, capture=True)
            if current != previous:
                raise RuntimeError(f"Pi session upgrade changed historic fields or timestamps: {table}")
        if sql("SELECT count(*) FROM auth.sessions WHERE policy IS DISTINCT FROM 'web';", name, capture=True).strip() != "0":
            raise RuntimeError("Pi session upgrade changed a historic session to a non-web policy")
        print("PASS 008 adds only web policy while preserving all historic session fields, deadlines and business records", flush=True)
        for path in test_files:
            if path.stem < "008_pi_sessions" or path.stem >= "009_recognition_quality":
                continue
            print(f"Running {path.name}", flush=True)
            sql(path.read_text(), name)
        # 009 only widens the recognition run-kind check. Prove it does not
        # rewrite any business/session row or timestamp before running fixtures.
        quality_tables = sql("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ('public','auth') ORDER BY schemaname,tablename;", name, capture=True).splitlines()
        before_quality = {}
        for table in quality_tables:
            if not re.fullmatch(r"(?:public|auth)\.[a-z_]+", table):
                raise RuntimeError("Unexpected recognition quality verification table name")
            before_quality[table] = sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]') FROM {table} t;", name, capture=True)
        migrate(name, through="009_recognition_quality")
        for table, previous in before_quality.items():
            current = sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]') FROM {table} t;", name, capture=True)
            if current != previous:
                raise RuntimeError(f"Recognition quality upgrade changed historic fields or timestamps: {table}")
        print("PASS 009 widens only recognition run kind while preserving every historic business/session row and timestamp", flush=True)
        for path in test_files:
            if path.stem < "009_recognition_quality" or path.stem >= "010_question_import_matching":
                continue
            print(f"Running {path.name}", flush=True)
            sql(path.read_text(), name)
        # 010 adds only ZIP matching tables, preserving every existing field and timestamp.
        matching_tables = sql("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ('public','auth') ORDER BY schemaname,tablename;", name, capture=True).splitlines()
        before_matching = {}
        for table in matching_tables:
            if not re.fullmatch(r"(?:public|auth)\.[a-z_]+", table):
                raise RuntimeError("Unexpected import matching verification table name")
            before_matching[table] = sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]') FROM {table} t;", name, capture=True)
        migrate(name, through="010_question_import_matching")
        for table, previous in before_matching.items():
            current = sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]') FROM {table} t;", name, capture=True)
            if current != previous:
                raise RuntimeError(f"Import matching upgrade changed historic fields or timestamps: {table}")
        print("PASS 010 preserves all historic business/session records and timestamps", flush=True)
        for path in test_files:
            if path.stem < "010_question_import_matching" or path.stem >= "013_question_explanation":
                continue
            print(f"Running {path.name}", flush=True)
            sql(path.read_text(), name)
        verify_app_login(name)
        # Re-running migrate must not broaden append-only receipt privileges or
        # replay an already applied schema change. 013 only adds an empty column.
        def relation_columns(table):
            if table not in {"questions", "paper_items"}:
                raise RuntimeError("Unexpected explanation verification table")
            columns = sql(
                "SELECT column_name FROM information_schema.columns "
                f"WHERE table_schema='public' AND table_name='{table}' ORDER BY ordinal_position;",
                name,
                capture=True,
            ).splitlines()
            if not columns or any(not re.fullmatch(r"[a-z_]+", column) for column in columns):
                raise RuntimeError(f"Unexpected columns for {table}")
            return columns

        def relation_snapshot(table, columns):
            listed = ", ".join(columns)
            return sql(
                "SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY id::text),'[]') "
                f"FROM (SELECT {listed} FROM public.{table}) t;",
                name,
                capture=True,
            )

        question_columns = relation_columns("questions")
        item_columns = relation_columns("paper_items")
        before_questions = relation_snapshot("questions", question_columns)
        before_items = relation_snapshot("paper_items", item_columns)
        user_columns = sql(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='users' ORDER BY ordinal_position;",
            name,
            capture=True,
        ).splitlines()
        if not user_columns or any(not re.fullmatch(r"[a-z_]+", column) for column in user_columns):
            raise RuntimeError("Unexpected columns for users")
        listed_users = ", ".join(user_columns)
        before_users = sql(
            "SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY id::text),'[]') "
            f"FROM (SELECT {listed_users} FROM public.users) t;",
            name,
            capture=True,
        )
        migrate(name)
        if relation_snapshot("questions", question_columns) != before_questions:
            raise RuntimeError("Question explanation upgrade rewrote historic question rows")
        if relation_snapshot("paper_items", item_columns) != before_items:
            raise RuntimeError("Question explanation upgrade rewrote paper snapshots")
        blank = sql(
            "SELECT count(*) FROM public.questions WHERE explanation IS DISTINCT FROM '';",
            name,
            capture=True,
        ).strip()
        if blank != "0":
            raise RuntimeError("Question explanation upgrade backfilled historic questions")
        print("PASS 013 adds an empty explanation without rewriting historic questions or snapshots", flush=True)
        after_users = sql(
            "SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY id::text),'[]') "
            f"FROM (SELECT {listed_users} FROM public.users) t;",
            name,
            capture=True,
        )
        if after_users != before_users:
            raise RuntimeError("Administrator upgrade rewrote historic user rows")
        if sql("SELECT count(*) FROM public.users WHERE is_admin;", name, capture=True).strip() != "0":
            raise RuntimeError("Administrator upgrade granted is_admin to an existing user")
        if sql("SELECT count(*) FROM public.admin_audit_log;", name, capture=True).strip() != "0":
            raise RuntimeError("Administrator upgrade inserted audit rows")
        print("PASS 014 adds is_admin=false and an empty audit log without rewriting users", flush=True)
        for path in test_files:
            if path.stem < "013_question_explanation":
                continue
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
        knowledge_spec = importlib.util.spec_from_file_location("qingjuan_knowledge_concurrency", BASE / "knowledge_concurrency_checks.py")
        knowledge_module = importlib.util.module_from_spec(knowledge_spec)
        knowledge_spec.loader.exec_module(knowledge_module)
        knowledge_module.verify(name, sql, sql_command, redact)
        attempt_spec = importlib.util.spec_from_file_location("qingjuan_attempt_concurrency", BASE / "student_attempt_concurrency_checks.py")
        attempt_module = importlib.util.module_from_spec(attempt_spec)
        attempt_spec.loader.exec_module(attempt_module)
        attempt_module.verify(name, sql, sql_command, redact)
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
