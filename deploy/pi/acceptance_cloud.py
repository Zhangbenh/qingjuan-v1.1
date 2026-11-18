#!/usr/bin/env python3
"""Isolated Pi cloud acceptance environment; never deploy or restore production.

Only root on the cloud server executes public commands. All application writes
use a guarded qingjuan_verify_pi_* clone restored from a hash-verified full dump.
No password is read from users or printed. The production service stays running.
"""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import socket
import subprocess
import sys
import tarfile
from uuid import UUID, uuid4

BASE = Path("/opt/qingjuan")
PRIVATE = Path("/root/.cache/qingjuan-pi-acceptance")
SOURCES = BASE/"pi-acceptance"
RUNTIMES = Path("/var/lib/qingjuan/pi-acceptance")
NGINX = Path("/etc/nginx/qingjuan.locations.conf")
DB_PATTERN = re.compile(r"qingjuan_verify_pi_[a-z0-9_]{8,50}")
SERVICE_PATTERN = re.compile(r"qingjuan-pi-acceptance-[a-z0-9_-]+\.service")
CONTAINER = "qingjuan-database-postgres-1"


def cloud_helpers():
    spec = importlib.util.spec_from_file_location("qingjuan_pi_cloud_helpers", Path(__file__).with_name("cloud_release.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CLOUD = cloud_helpers()
require, digest, save, run = CLOUD.require, CLOUD.digest, CLOUD.save, CLOUD.run


def clone_sql(statement, database, log):
    require(DB_PATTERN.fullmatch(database) is not None and database != "qingjuan", "Clone database write boundary rejected")
    return run(["docker", "exec", "-i", CONTAINER, "psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1",
                "-U", "qingjuan_admin", "-d", database], log, input=statement, capture=True).strip()


def clone_guard(database, log):
    require(clone_sql("SELECT current_database();", database, log) == database, "Connected clone identity differs")


def admin_database(statement, log):
    # Only CREATE DATABASE and existence queries are issued here, always against
    # the postgres administration DB, never a production application DSN.
    return run(["docker", "exec", "-i", CONTAINER, "psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1",
                "-U", "qingjuan_admin", "-d", "postgres"], log, input=statement, capture=True).strip()


def production_baseline(log):
    return {"protectedFiles": CLOUD.boundaries(), "business": CLOUD.business_hash(log),
            "serviceUnitSha256": digest("/etc/systemd/system/qingjuan.service"),
            "serviceDropins": CLOUD.tree_hash("/etc/systemd/system/qingjuan.service.d")
                if Path("/etc/systemd/system/qingjuan.service.d").is_dir() else [],
            "apiPointer": CLOUD.pointer(BASE/"api-current")}


def load_state(path):
    path = path.resolve(strict=True)
    require(path.is_relative_to(PRIVATE.resolve()), "Acceptance state is outside the private run root")
    state = json.loads(path.read_text())
    require(DB_PATTERN.fullmatch(state["database"]) is not None and SERVICE_PATTERN.fullmatch(state["service"]),
            "Acceptance database/service state is invalid")
    require(Path(state["source"]).resolve().is_relative_to(SOURCES.resolve())
            and Path(state["runtime"]).resolve().is_relative_to(RUNTIMES.resolve()), "Acceptance path boundary differs")
    return state, path


def read_environment(path):
    result = {}
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        result[key] = json.loads(value) if value.startswith('"') else value
    return result


def restore_backup_media(archive, destination, actor):
    destination.mkdir(mode=0o700)
    count = 0
    with tarfile.open(archive, "r:gz") as packed:
        for item in packed.getmembers():
            if not item.name.startswith("data/media/"):
                continue
            relative = Path(item.name.removeprefix("data/media/"))
            require(not relative.is_absolute() and ".." not in relative.parts and (item.isfile() or item.isdir()),
                    "Unsafe media archive member")
            target = destination/relative
            if item.isdir():
                target.mkdir(parents=True, exist_ok=True, mode=0o700)
            else:
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                with packed.extractfile(item) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
                count += 1
    for path in [destination, *destination.rglob("*")]:
        os.chown(path, actor.pw_uid, actor.pw_gid)
        path.chmod(0o700 if path.is_dir() else 0o600)
    require(count > 0, "Verified backup contains no media files")
    return count


def nginx_text(state):
    prefix = state["prefix"]
    escaped = re.escape(prefix)
    root = state["source"] + "/frontend-pi/dist"
    port = state["port"]
    named = "@qingjuan_pi_acceptance_" + state["token"]
    return f'''# Isolated Pi acceptance; no production backend or static pointer is selected.
location = {prefix} {{ return 308 {prefix}/pi/; }}
location = {prefix}/api/v1 {{ return 404; }}
location ^~ {prefix}/api/v1/ {{
 proxy_pass http://127.0.0.1:{port}/api/v1/;
 proxy_http_version 1.1;
 proxy_set_header Connection "";
 proxy_set_header Host $host;
 proxy_set_header X-Real-IP $remote_addr;
 proxy_set_header X-Forwarded-For $remote_addr;
 proxy_set_header X-Forwarded-Proto $scheme;
 proxy_set_header Forwarded "";
 proxy_set_header X-Forwarded-Host "";
 proxy_set_header X-Forwarded-Prefix "";
 proxy_next_upstream off;
 proxy_connect_timeout 5s;
 proxy_read_timeout 190s;
 client_max_body_size 51m;
}}
location = {prefix}/pi {{ return 308 {prefix}/pi/; }}
location = {prefix}/pi/ {{
 root {root};
 try_files /index.html =404;
 add_header Cache-Control "no-store" always;
}}
location ~ ^{escaped}/pi/(?:.*/)?\. {{ return 404; }}
location ^~ {prefix}/pi/assets/ {{
 root {root};
 rewrite ^{escaped}/pi/(.*)$ /$1 break;
 try_files $uri =404;
 add_header Cache-Control "no-store" always;
 add_header X-Content-Type-Options "nosniff" always;
}}
location ~ ^{escaped}/pi/.*\.(?:js|mjs|css|json|webmanifest|svg|png|jpg|jpeg|webp|ico|woff|woff2)$ {{
 root {root};
 rewrite ^{escaped}/pi/(.*)$ /$1 break;
 try_files $uri =404;
 add_header Cache-Control "no-store" always;
 add_header X-Content-Type-Options "nosniff" always;
 add_header Service-Worker-Allowed "{prefix}/pi/" always;
}}
location {prefix}/pi/ {{
 root {root};
 rewrite ^{escaped}/pi/(.*)$ /$1 break;
 try_files $uri {named};
 add_header Cache-Control "no-store" always;
}}
location {named} {{
 root {root};
 try_files /index.html =404;
 add_header Cache-Control "no-store" always;
}}
'''


def apply_clone_migration(source, database, log):
    clone_guard(database, log)
    # Reuse the reviewed checksum/only-008 transaction helper, but explicitly
    # replace its sole SQL entry point with the clone-only guarded function.
    helper = cloud_helpers()
    helper.sql = lambda statement, private_log: clone_sql(statement, database, private_log)
    result = helper.apply_008(source, log)
    clone_guard(database, log)
    clone_sql("""BEGIN;
REVOKE ALL ON DATABASE """ + database + """ FROM PUBLIC;
GRANT CONNECT ON DATABASE """ + database + """ TO qingjuan_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public,auth TO qingjuan_app;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO qingjuan_app;
REVOKE ALL ON public.question_imports FROM qingjuan_app;
GRANT SELECT,INSERT ON public.question_imports TO qingjuan_app;
REVOKE DELETE ON public.knowledge_nodes FROM qingjuan_app;
REVOKE UPDATE ON public.question_knowledge_links FROM qingjuan_app;
REVOKE DELETE,TRUNCATE ON public.question_recognition_jobs FROM qingjuan_app;
GRANT SELECT,INSERT,UPDATE,DELETE ON auth.sessions TO qingjuan_app;
REVOKE ALL ON SCHEMA infra FROM qingjuan_app;
UPDATE auth.sessions SET revoked_at=greatest(clock_timestamp(),created_at),revoked_reason='restored' WHERE revoked_at IS NULL;
COMMIT;""", database, log)
    return result


def prepare(args):
    require(re.fullmatch(r"/qingjuan/__pi_acceptance_[A-Za-z0-9_]+", args.prefix), "Dedicated acceptance prefix is required")
    require(re.fullmatch(r"https://[A-Za-z0-9.-]+", args.public_origin), "Plain HTTPS origin is required")
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.student_login), "Student login format is invalid")
    require(1024 <= args.port <= 65535 and args.port not in {18080, 18081}, "Temporary loopback port is unsafe")
    source, dist = args.source.resolve(strict=True), args.pi_dist.resolve(strict=True)
    require(source.is_dir() and dist.is_dir(), "Source and acceptance client dist must exist")
    require(args.prefix + "/pi/" in (dist/"index.html").read_text(), "Client base must use this acceptance prefix")
    javascript = "\n".join(path.read_text() for path in dist.rglob("*.js"))
    require(args.prefix + "/api/v1" in javascript, "Client API must target the acceptance API prefix")
    static_hashes = CLOUD.tree_hash(dist)
    require(not any(any(part.startswith(".") for part in Path(row[0]).parts) for row in static_hashes), "Hidden files are forbidden in acceptance dist")
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700); PRIVATE.chmod(0o700)
    for existing in PRIVATE.glob("*/state.json"):
        prior = json.loads(existing.read_text())
        require(prior.get("prefix") != args.prefix or prior.get("phase") == "cleaned", "An uncleared acceptance run already owns this prefix")
    require(args.prefix not in NGINX.read_text(), "The acceptance prefix is already configured")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", args.port))
    old = (BASE/"current").resolve(strict=True)
    require(old.is_relative_to((BASE/"releases").resolve(strict=True)), "Old dependency release boundary differs")
    for relative in ("backend/uv.lock", "backend/pyproject.toml"):
        require(digest(source/relative) == digest(old/relative), "New and installed dependency definitions differ")
    interpreter = old/"backend/.venv/bin/python"
    require(interpreter.is_file(), "Reviewed installed Python environment is unavailable")
    token = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + uuid4().hex[:8]
    database = "qingjuan_verify_pi_" + token
    require(DB_PATTERN.fullmatch(database), "Generated clone name is invalid")
    directory = PRIVATE/token; directory.mkdir(mode=0o700)
    log = directory/"acceptance.log"
    receipt = CLOUD.checked_backup(args, directory, log)
    state_path = directory/"state.json"
    runtime, staged = RUNTIMES/token, SOURCES/token/"source"
    state = {"formatVersion": 1, "token": token, "database": database,
        "service": "qingjuan-pi-acceptance-" + token + ".service", "phase": "backed-up",
        "source": str(staged), "runtime": str(runtime), "state": str(state_path), "stateDir": str(directory),
        "prefix": args.prefix, "publicOrigin": args.public_origin, "port": args.port,
        "publicUrl": args.public_origin + args.prefix + "/pi/", "apiBaseUrl": args.public_origin + args.prefix + "/api/v1",
        "studentLogin": args.student_login, "backup": receipt, "oldDependencyRelease": str(old),
        "cookieNames": {"web": "__Host-qj_pa_web_" + token, "pi": "__Host-qj_pa_pi_" + token},
        "nginxInclude": "/etc/nginx/qingjuan.pi-acceptance-" + token + ".conf"}
    save(state_path, state)
    baseline = production_baseline(log)
    save(directory/"production-before.json", baseline)
    try:
        for path in (SOURCES, SOURCES/token, RUNTIMES, runtime):
            CLOUD.public_directory(path)
        CLOUD.copy_release(source, staged, ["backend/app", "backend/pyproject.toml", "backend/uv.lock",
            "database/compose.yaml", "database/pg_hba.conf", "database/migrations"])
        (staged/"backend/.venv").symlink_to(old/"backend/.venv")
        CLOUD.public_directory(staged/"frontend-pi")
        shutil.copytree(dist, staged/"frontend-pi/dist")
        for path in [staged/"frontend-pi/dist", *(staged/"frontend-pi/dist").rglob("*")]:
            path.chmod(0o755 if path.is_dir() else 0o644)
        require(admin_database("SELECT count(*) FROM pg_database WHERE datname='" + database + "';", log) == "0", "Clone database already exists")
        dump = directory/"production-snapshot.dump"
        with tarfile.open(receipt["backup"], "r:gz") as packed, packed.extractfile("database/qingjuan.dump") as incoming, dump.open("xb") as output:
            shutil.copyfileobj(incoming, output)
        dump.chmod(0o600)
        admin_database("CREATE DATABASE " + database + ";", log)
        state["phase"] = "clone-created"; save(state_path, state)
        with dump.open("rb") as input_file, log.open("ab") as output:
            restored = subprocess.run(["docker", "exec", "-i", CONTAINER, "pg_restore", "--exit-on-error", "--single-transaction",
                "--no-owner", "--no-privileges", "-U", "qingjuan_admin", "-d", database], stdin=input_file, stdout=output, stderr=output, timeout=1200)
        require(restored.returncode == 0, "Clone restore failed; production was not selected")
        clone_guard(database, log)
        state["migration"] = apply_clone_migration(staged, database, log)
        actor = pwd.getpwnam("qingjuan")
        state["copiedMediaFiles"] = restore_backup_media(receipt["backup"], runtime/"media", actor)
        recognition = runtime/"recognitions"; recognition.mkdir(mode=0o700)
        os.chown(recognition, actor.pw_uid, actor.pw_gid)
        source_env = read_environment("/etc/qingjuan/backend.env")
        require(source_env.get("QINGJUAN_DB_NAME") == "qingjuan" and source_env.get("QINGJUAN_APP_PASSWORD"), "Production environment has an unexpected form")
        environment = {key: source_env[key] for key in ("QINGJUAN_DB_HOST", "QINGJUAN_DB_PORT", "QINGJUAN_APP_PASSWORD")}
        environment.update({"QINGJUAN_DATABASE_URL": "", "QINGJUAN_DB_NAME": database,
            "QINGJUAN_ALLOWED_ORIGINS": args.public_origin, "QINGJUAN_COOKIE_SECURE": "true",
            "QINGJUAN_EXTERNAL_PATH_PREFIX": args.prefix, "QINGJUAN_MEDIA_ROOT": str(runtime/"media"),
            "QINGJUAN_RECOGNITION_ROOT": str(recognition), "QINGJUAN_RECOGNITION_ENABLED": "false", "QINGJUAN_AI_API_KEY": "",
            "QINGJUAN_KNOWLEDGE_MAINTAINER_IDS": "", "QINGJUAN_RATE_IP_LIMIT": "150", "QINGJUAN_RATE_ACCOUNT_LIMIT": "5",
            "QINGJUAN_RATE_WINDOW_SECONDS": "300", "QINGJUAN_AUTO_SUBMIT_ENABLED": "true",
            "QINGJUAN_AUTO_SUBMIT_INTERVAL_SECONDS": "5", "QINGJUAN_AUTO_SUBMIT_BATCH_SIZE": "50", "PYTHONDONTWRITEBYTECODE": "1"})
        envfile = directory/"backend.env"
        envfile.write_text("".join(key + "=" + json.dumps(value) + "\n" for key, value in environment.items())); envfile.chmod(0o600)
        state["phase"] = "restored"; save(state_path, state)
        # Root seeding uses the old interpreter only for dependencies. sys.path
        # inside _seed is pinned to the newly staged application source.
        with log.open("ab") as output:
            seeded = subprocess.run([str(interpreter), str(Path(__file__).resolve()), "_seed", "--state", str(state_path)],
                env=dict(os.environ, **environment), stdout=output, stderr=output, timeout=180)
        require(seeded.returncode == 0, "Clone fixture preparation failed; inspect private evidence")
        state = json.loads(state_path.read_text())
        runner = runtime/"runner.py"
        runner.write_text("from dataclasses import replace\nimport sys\n"
            + "sys.path.insert(0," + repr(str(staged/"backend")) + ")\n"
            + "import uvicorn\nfrom psycopg.conninfo import conninfo_to_dict\nfrom app.config import Settings\nfrom app.main import create_app\n"
            + "class AcceptanceSettings(Settings):\n @property\n def cookie_name(self): return " + repr(state["cookieNames"]["web"]) + "\n"
            + " @property\n def pi_cookie_name(self): return " + repr(state["cookieNames"]["pi"]) + "\n"
            + "settings=replace(AcceptanceSettings.from_env(),pool_min_size=1,pool_max_size=5,recognition_enabled=False,ai_api_key='')\n"
            + "if conninfo_to_dict(settings.db_dsn).get('dbname')!=" + repr(database) + ": raise RuntimeError('Clone DSN rejected')\n"
            + "uvicorn.run(create_app(settings),host='127.0.0.1',port=" + str(args.port)
            + ",workers=1,access_log=False,proxy_headers=True,forwarded_allow_ips='127.0.0.1')\n")
        runner.chmod(0o644)
        unit = Path("/etc/systemd/system")/state["service"]
        require(not unit.exists(), "Acceptance service already exists")
        unit.write_text("[Unit]\nDescription=Isolated Qingjuan Pi acceptance\nAfter=docker.service\nRequires=docker.service\n"
            "[Service]\nType=simple\nUser=qingjuan\nGroup=qingjuan\nWorkingDirectory=" + str(staged/"backend") + "\n"
            "EnvironmentFile=" + str(envfile) + "\nExecStart=" + str(interpreter) + " " + str(runner) + "\n"
            "Restart=on-failure\nRestartSec=3\nUMask=0077\nNoNewPrivileges=true\nPrivateTmp=true\nProtectHome=true\nProtectSystem=strict\n"
            "ReadOnlyPaths=" + str(runtime/"media") + " " + str(recognition) + "\n")
        unit.chmod(0o644)
        run(["systemctl", "daemon-reload"], log); run(["systemctl", "start", state["service"]], log)
        state["phase"] = "service-started"; save(state_path, state)
        for attempt in range(45):
            try:
                CLOUD.request("http://127.0.0.1:" + str(args.port) + "/health/ready")
                break
            except Exception:
                if attempt == 44:
                    raise
                import time
                time.sleep(1)
        include = Path(state["nginxInclude"])
        require(not include.exists(), "Acceptance nginx include already exists")
        include.write_text(nginx_text(state)); include.chmod(0o644)
        line = "include " + str(include) + "; # qingjuan-pi-acceptance:" + token
        NGINX.write_text(NGINX.read_text().rstrip() + "\n" + line + "\n")
        state["nginxLine"] = line; state["phase"] = "nginx-staged"; save(state_path, state)
        run(["nginx", "-t"], log); run(["systemctl", "reload", "nginx"], log)
        html, _ = CLOUD.wait_for_html(state["publicUrl"], (dist/"index.html").read_bytes())
        require(html == (dist/"index.html").read_bytes(), "Acceptance HTML differs")
        CLOUD.request(state["publicUrl"] + "assets/__missing__.js", 404)
        require(production_baseline(log) == baseline, "Production service, business or protected files changed")
        state["phase"] = "ready"; state["productionPreserved"] = True; save(state_path, state)
        return {"ok": True, "state": str(state_path), "fixture": str(directory/"fixture.json"), "publicUrl": state["publicUrl"],
            "apiBaseUrl": state["apiBaseUrl"], "service": state["service"], "studentId": state["studentId"],
            "manualTaskId": state["manualTaskId"], "autoTaskId": state["autoTaskId"],
            "copiedMediaFiles": state["copiedMediaFiles"], "productionPreserved": True}
    except Exception:
        state = json.loads(state_path.read_text())
        state["failedPhase"] = state["phase"]; state["phase"] = "failed"; save(state_path, state)
        with contextlib.suppress(Exception):
            cleanup_state(state, state_path)
        raise


def seed(args):
    state, path = load_state(args.state)
    log = path.parent/"seed.log"
    clone_guard(state["database"], log)
    sys.path.insert(0, str(Path(state["source"])/"backend"))
    from psycopg.conninfo import conninfo_to_dict
    from app.config import Settings
    from app.db import Database
    from app.security import new_token
    from app.modules.auth import repository as auth_repo
    from app.modules.auth.service import AuthService, utcnow
    from app.modules.papers.schemas import PaperCreateRequest
    from app.modules.papers.service import PaperService
    from app.modules.tasks.schemas import PublishTaskRequest
    from app.modules.tasks.service import TaskService
    settings = Settings.from_env()
    require(conninfo_to_dict(settings.db_dsn).get("dbname") == state["database"], "Fixture DSN is not the clone")
    db = Database(settings); db.pool.open(wait=True)
    auth = AuthService(db, settings)
    raw, csrf = new_token(), new_token()
    try:
        with db.transaction() as connection:
            require(connection.execute("SELECT current_database() AS name").fetchone()["name"] == state["database"], "Fixture connection escaped clone")
            students = connection.execute("SELECT id FROM public.users WHERE identity_number=%s AND role='student' AND status='active'", (state["studentLogin"],)).fetchall()
            require(len(students) == 1, "Expected one active target student")
            student = students[0]["id"]
            classes = connection.execute("""SELECT c.id,c.managed_by FROM public.classes c JOIN public.class_members m ON m.class_id=c.id
                WHERE m.user_id=%s AND m.left_at IS NULL AND m.joined_at<=clock_timestamp() AND c.status='active'""", (student,)).fetchall()
            require(len(classes) == 1, "Expected one current frozen classroom")
            classroom, teacher = classes[0]["id"], classes[0]["managed_by"]
            subject = connection.execute("""SELECT cm.subject FROM public.class_members cm WHERE cm.class_id=%s AND cm.user_id=%s
                AND cm.left_at IS NULL AND cm.joined_at<=clock_timestamp() AND cm.subject IS NOT NULL
                AND EXISTS(SELECT 1 FROM public.questions q WHERE q.created_by=cm.user_id AND q.subject=cm.subject AND q.status='active')
                ORDER BY cm.subject LIMIT 1""", (classroom, teacher)).fetchone()
            require(subject is not None, "Class manager has no teachable subject")
            subject = subject["subject"]
            point = connection.execute("""SELECT l.point_id FROM public.question_knowledge_links l JOIN public.questions q ON q.id=l.question_id
                JOIN public.knowledge_nodes p ON p.id=l.point_id JOIN public.knowledge_nodes lesson ON lesson.id=p.parent_id
                JOIN public.knowledge_nodes unit ON unit.id=lesson.parent_id JOIN public.knowledge_nodes book ON book.id=unit.parent_id
                WHERE q.created_by=%s AND q.subject=%s AND q.status='active' AND p.status='active' AND lesson.status='active'
                AND unit.status='active' AND book.status='active' ORDER BY l.point_id LIMIT 1""", (teacher, subject)).fetchone()
            require(point is not None, "A valid teacher knowledge point is required")
            media = connection.execute("SELECT id,storage_key,size_bytes,mime_type FROM public.media_files WHERE uploaded_by=%s ORDER BY created_at,id LIMIT 5", (teacher,)).fetchall()
            require(media, "Teacher-owned source images are required")
            for image in media:
                file = settings.media_root/image["storage_key"]
                require(file.is_file() and file.stat().st_size == image["size_bytes"], "Frozen fixture image is unavailable")
            now = utcnow()
            auth_repo.insert_session(connection, raw, csrf, teacher, now, now + timedelta(minutes=30), now + timedelta(hours=1))
        papers, tasks = PaperService(auth), TaskService(auth)
        fixture = {"formatVersion": 1, "isolated": True, "studentId": str(student), "classId": str(classroom),
                   "publicUrl": state["publicUrl"], "apiBaseUrl": state["apiBaseUrl"], "cookieNames": state["cookieNames"], "scenarios": {}}
        kinds = [("single", "单选题"), ("multiple", "多选题"), ("judge", "判断题"), ("blank", "填空题"), ("essay", "简答题")]
        for scenario, minutes in [("manual", None), ("auto", 1)]:
            items = []
            for index, (kind, label) in enumerate(kinds):
                image = media[index % len(media)]
                content = {"questionType": kind, "subject": subject,
                    "stem": [{"type": "text", "text": "Pi隔离验收 · " + label + "。请阅读题图后作答。"},
                             {"type": "image", "mediaId": str(image["id"]), "alt": "隔离环境复用原题配图"}],
                    "options": [{"id": letter, "content": [{"type": "text", "text": "验收选项" + letter}]} for letter in "ABCD"] if kind in {"single", "multiple"} else [],
                    "blankCount": 2 if kind == "blank" else 0, "rubric": "仅用于隔离触屏验收", "knowledgePointIds": [str(point["point_id"])],
                    "referenceAnswer": {"single": "A", "multiple": ["A", "B"], "judge": "true", "blank": ["第一空", "第二空"], "essay": "隔离验收参考答案"}[kind]}
                items.append({"paperItemId": None, "clientItemKey": scenario + "-" + str(index + 1), "sourceQuestionId": None,
                              "order": index + 1, "score": Decimal("2"), "content": content})
            paper = papers.create(raw, csrf, PaperCreateRequest.model_validate({"title": "Pi隔离验收 " + scenario + " " + state["token"],
                "subject": subject, "description": "独立验证库，不属于正式课堂", "items": items}))["paper"]
            current = papers.read(raw, UUID(paper["id"]))
            task = tasks.publish(raw, csrf, PublishTaskRequest.model_validate({"requestId": str(uuid4()), "paperId": paper["id"],
                "classIds": [str(classroom)], "title": "Pi隔离验收 " + scenario, "instructions": "仅限隔离环境",
                "expectedPaperUpdatedAt": current["updatedAt"], "timeLimitMinutes": minutes}))["task"]
            with db.transaction() as connection:
                attempt = connection.execute("SELECT id,class_id FROM public.task_students WHERE task_id=%s AND student_id=%s", (UUID(task["taskId"]), student)).fetchone()
            require(attempt is not None and attempt["class_id"] == classroom, "Task recipient freeze differs")
            fixture["scenarios"][scenario] = {"paperId": paper["id"], "taskId": task["taskId"], "taskStudentId": str(attempt["id"]),
                "timeLimitMinutes": minutes, "questionCount": 5, "items": [{"paperItemId": item["paperItemId"],
                "questionType": item["content"]["questionType"], "order": item["order"]} for item in paper["items"]]}
            state[scenario + "TaskId"] = task["taskId"]
        state.update({"studentId": str(student), "classId": str(classroom), "phase": "seeded"})
        save(path.parent/"fixture.json", fixture); save(path, state)
    finally:
        with contextlib.suppress(Exception):
            auth.logout(raw, csrf)
        db.pool.close()


def cleanup_state(state, path):
    log = path.parent/"cleanup.log"
    # Only the recorded temporary service is stopped. The production service is
    # never referenced by any mutating systemctl command in this script.
    unit = Path("/etc/systemd/system")/state["service"]
    if unit.exists():
        run(["systemctl", "stop", state["service"]], log)
        unit.unlink(); run(["systemctl", "daemon-reload"], log)
    line = state.get("nginxLine", "include " + state["nginxInclude"] + "; # qingjuan-pi-acceptance:" + state["token"])
    content = NGINX.read_text()
    if line in content.splitlines():
        NGINX.write_text("\n".join(value for value in content.splitlines() if value != line) + "\n")
        run(["nginx", "-t"], log); run(["systemctl", "reload", "nginx"], log)
    include = Path(state["nginxInclude"])
    require(include.parent == Path("/etc/nginx") and include.name == "qingjuan.pi-acceptance-" + state["token"] + ".conf", "Temporary nginx include boundary rejected")
    if include.exists():
        include.unlink()
    exists = admin_database("SELECT count(*) FROM pg_database WHERE datname='" + state["database"] + "';", log)
    if exists == "1":
        clone_guard(state["database"], log)
        has_sessions = clone_sql("SELECT to_regclass('auth.sessions') IS NOT NULL;", state["database"], log)
        if has_sessions == "t":
            clone_sql("UPDATE auth.sessions SET revoked_at=greatest(clock_timestamp(),created_at),revoked_reason='restored' WHERE revoked_at IS NULL;", state["database"], log)
    state.update({"phase": "cleaned", "databaseRetained": True, "privateEvidenceRetained": True})
    save(path, state)
    return {"ok": True, "state": str(path), "phase": "cleaned", "databaseRetained": True, "productionServiceChanged": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--source", type=Path, required=True); p.add_argument("--pi-dist", type=Path, required=True)
    p.add_argument("--backup-receipt", type=Path, required=True); p.add_argument("--student-login", required=True)
    p.add_argument("--port", type=int, default=18105); p.add_argument("--prefix", required=True)
    p.add_argument("--public-origin", default="https://zhangbenchley.cn")
    p = sub.add_parser("cleanup"); p.add_argument("--state", type=Path, required=True)
    p = sub.add_parser("_seed"); p.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    require(os.geteuid() == 0, "Execute acceptance preparation as cloud administrator")
    if args.command == "_seed":
        seed(args)
        return {"ok": True, "fixturePrepared": True}
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    PRIVATE.chmod(0o700)
    descriptor = os.open(PRIVATE/".prepare.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.command == "prepare":
            return prepare(args)
        state, path = load_state(args.state)
        return cleanup_state(state, path)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except CLOUD.ReleaseError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        print("Isolated Pi acceptance operation failed; inspect private retained state.", file=sys.stderr)
        raise SystemExit(1)
