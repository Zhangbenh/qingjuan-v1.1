"""Run browser acceptance against a disposable database and temporary API server.

Usage from the project root:
  uv run --project backend python backend/tests/run_live_e2e.py
  uv run --project backend python backend/tests/run_live_e2e.py --grep 改密失败
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

from psycopg.conninfo import conninfo_to_dict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.analytics_browser_support import seed_analytics_browser_fixture
from tests.dashboard_browser_support import seed_dashboard_browser_fixture
from tests.grading_browser_support import seed_grading_browser_fixture
from tests.import_review_browser_support import seed_import_review_browser_fixture
from tests.knowledge_support import seed_legacy_browser_paper
from tests.student_analysis_browser_support import seed_student_analysis_browser_fixture
from tests.student_browser_support import seed_student_browser_fixture
from tests.support import PASSWORD, ROOT, seed_records, verification_database
from tests.task_support import seed_browser_collection_fixture


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def verify_forwarded_header_boundary(backend_url, origin):
    """Exercise Uvicorn's actual transport, after browser logins have finished."""
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    with opener.open(backend_url + "/api/v1/me", timeout=5) as response:
        anonymous = json.load(response)
    if anonymous.get("authenticated") is not False:
        raise RuntimeError("Transport check did not receive an independent anonymous session")
    for index in range(31):
        payload = json.dumps(
            {
                "loginName": f"transport.missing.{index:02}",
                "password": "Fictional transport check 2026!",
            }
        ).encode()
        request = Request(
            backend_url + "/api/v1/auth/login",
            data=payload,
            method="POST",
            headers={
                "Origin": origin,
                "Content-Type": "application/json",
                "X-CSRF-Token": anonymous["csrfToken"],
                "X-Forwarded-For": f"203.0.113.{index + 1}",
            },
        )
        try:
            with opener.open(request, timeout=5) as response:
                status, body = response.status, json.load(response)
        except HTTPError as error:
            with error:
                status, body = error.code, json.load(error)
        if status == 429 and body.get("error", {}).get("code") == "RATE_LIMITED":
            print("PASS real HTTP transport rejects spoofed forwarding headers with login IP limit")
            return
        if status != 401 or body.get("error", {}).get("code") != "INVALID_CREDENTIALS":
            raise RuntimeError("Transport check received an unexpected login result")
    raise RuntimeError("Forged forwarding headers bypassed the real HTTP login IP limit")


def run_environment(playwright_arguments):
    """Each spec gets real production limits in its own disposable API process."""
    origin = os.getenv("QINGJUAN_E2E_BASE_URL", "http://127.0.0.1:5180")
    with (
        verification_database() as database,
        tempfile.TemporaryDirectory(prefix="qingjuan-e2e-media-") as media_directory,
        tempfile.TemporaryDirectory(prefix="qingjuan-e2e-recognition-") as recognition_directory,
    ):
        records = seed_records(database)
        import_review_group = bool(playwright_arguments) and any(
            Path(value).name == "import-job-review.spec.ts" for value in playwright_arguments
        )
        import_review_fixture = (
            seed_import_review_browser_fixture(database, records, Path(media_directory))
            if import_review_group
            else None
        )
        dashboard_group = bool(playwright_arguments) and any(
            Path(value).name == "workbench.spec.ts" for value in playwright_arguments
        )
        dashboard_fixture = (
            seed_dashboard_browser_fixture(database, records, Path(media_directory))
            if dashboard_group
            else None
        )
        grading_group = bool(playwright_arguments) and any(
            Path(value).name == "grading.spec.ts" for value in playwright_arguments
        )
        grading_fixture = (
            seed_grading_browser_fixture(database, records, Path(media_directory))
            if grading_group
            else None
        )
        analytics_group = bool(playwright_arguments) and any(
            Path(value).name in {"analytics.spec.ts", "learning.spec.ts"}
            for value in playwright_arguments
        )
        analytics_fixture = (
            seed_analytics_browser_fixture(database, records, Path(media_directory))
            if analytics_group
            else None
        )
        student_analysis_group = bool(playwright_arguments) and any(
            Path(value).name == "student-analysis.spec.ts" for value in playwright_arguments
        )
        student_analysis_fixture = (
            seed_student_analysis_browser_fixture(database, records, Path(media_directory))
            if student_analysis_group
            else None
        )
        student_group = bool(playwright_arguments) and any(
            Path(value).name in {"student.spec.ts", "student-navigation.spec.ts"}
            for value in playwright_arguments
        )
        student_fixture = (
            seed_student_browser_fixture(database, records, Path(media_directory))
            if student_group
            else None
        )
        collection_fixture = None
        if playwright_arguments and (
            any(Path(value).name == "tasks.spec.ts" for value in playwright_arguments)
            or os.getenv("QINGJUAN_E2E_SEED_COLLECTION") == "1"
        ):
            collection_fixture = seed_browser_collection_fixture(
                database, records, Path(media_directory)
            )
        legacy_knowledge = None
        if playwright_arguments and any(
            Path(value).name == "knowledge.spec.ts" for value in playwright_arguments
        ):
            legacy_knowledge = seed_legacy_browser_paper(database, records)
        port = free_port()
        backend_url = f"http://127.0.0.1:{port}"
        environment = dict(
            os.environ,
            QINGJUAN_DATABASE_URL=database.app_dsn,
            QINGJUAN_KNOWLEDGE_MAINTAINER_IDS=str(records["teacher_a"]),
            QINGJUAN_ALLOWED_ORIGINS=origin,
            QINGJUAN_BACKEND_URL=backend_url,
            QINGJUAN_E2E_BASE_URL=origin,
            QINGJUAN_E2E_DISPOSABLE="1",
            QINGJUAN_E2E_PYTHON=sys.executable,
            QINGJUAN_MEDIA_ROOT=media_directory,
            QINGJUAN_RECOGNITION_ROOT=recognition_directory,
            QINGJUAN_RECOGNITION_INTERVAL_SECONDS="2",
            QINGJUAN_RECOGNITION_ENABLED="false",
            QINGJUAN_MATCHING_ENABLED="false",
            QINGJUAN_E2E_TEACHER_A_LOGIN="fixture.teacher.a",
            QINGJUAN_E2E_TEACHER_A_PASSWORD=PASSWORD,
            QINGJUAN_E2E_TEACHER_B_LOGIN="fixture.teacher.b",
            QINGJUAN_E2E_TEACHER_B_PASSWORD=PASSWORD,
            QINGJUAN_E2E_STUDENT_LOGIN="fixture.student",
            QINGJUAN_E2E_STUDENT_PASSWORD=PASSWORD,
            QINGJUAN_E2E_STUDENT_B_LOGIN="fixture.student.b",
            QINGJUAN_E2E_STUDENT_B_PASSWORD=PASSWORD,
            QINGJUAN_AUTO_SUBMIT_ENABLED="true" if student_group else "false",
        )
        if dashboard_fixture:
            environment["QINGJUAN_E2E_DASHBOARD_FIXTURE"] = json.dumps(
                dashboard_fixture, ensure_ascii=False
            )
        if import_review_fixture:
            environment["QINGJUAN_E2E_IMPORT_REVIEW_FIXTURE"] = json.dumps(
                import_review_fixture, ensure_ascii=False
            )
        if student_fixture:
            environment["QINGJUAN_E2E_STUDENT_FIXTURE"] = json.dumps(
                student_fixture, ensure_ascii=False
            )
        if grading_fixture:
            environment["QINGJUAN_E2E_GRADING_FIXTURE"] = json.dumps(
                grading_fixture, ensure_ascii=False
            )
        if analytics_fixture:
            environment["QINGJUAN_E2E_ANALYTICS_FIXTURE"] = json.dumps(
                analytics_fixture, ensure_ascii=False
            )
        if student_analysis_fixture:
            environment["QINGJUAN_E2E_STUDENT_ANALYSIS_FIXTURE"] = json.dumps(
                student_analysis_fixture, ensure_ascii=False
            )
        if legacy_knowledge:
            environment.update(
                QINGJUAN_E2E_LEGACY_PAPER_ID=legacy_knowledge["paperId"],
                QINGJUAN_E2E_LEGACY_ITEM_ID=legacy_knowledge["itemId"],
            )
        if collection_fixture:
            environment.update(
                QINGJUAN_E2E_COLLECTION_TASK_ID=collection_fixture["taskId"],
                QINGJUAN_E2E_COLLECTION_FIXTURE=json.dumps(collection_fixture, ensure_ascii=False),
            )
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as service_log:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:create_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--no-access-log",
                    "--no-proxy-headers",
                ],
                cwd=ROOT / "backend",
                env=environment,
                stdout=service_log,
                stderr=subprocess.STDOUT,
            )
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError("Temporary backend exited before readiness")
                    try:
                        with urlopen(backend_url + "/health/ready", timeout=1) as response:
                            if response.status == 200:
                                break
                    except (URLError, TimeoutError):
                        time.sleep(0.2)
                else:
                    raise RuntimeError("Temporary backend did not become ready in 30 seconds")
                if playwright_arguments is None:
                    # A separate fresh process verifies the transport independently
                    # of how many successful logins a browser spec required.
                    verify_forwarded_header_boundary(backend_url, origin)
                    return 0
                result = subprocess.run(
                    [
                        "npm",
                        "--prefix",
                        str(ROOT / "frontend"),
                        "run",
                        "test:e2e:live",
                        "--",
                        *playwright_arguments,
                    ],
                    cwd=ROOT,
                    env=environment,
                    check=False,
                )
                if result.returncode == 0 and legacy_knowledge:
                    with database.connect() as conn:
                        row = conn.execute(
                            "SELECT question_snapshot FROM public.paper_items WHERE id=%s",
                            (legacy_knowledge["itemId"],),
                        ).fetchone()
                    if row is None or row["question_snapshot"] != legacy_knowledge["snapshot"]:
                        raise RuntimeError(
                            "Legacy browser acceptance changed the frozen original snapshot"
                        )
                return result.returncode
            except Exception:
                service_log.seek(0)
                output = service_log.read()
                for value in [
                    database.app_dsn,
                    conninfo_to_dict(database.app_dsn).get("password"),
                    PASSWORD,
                ]:
                    if not value:
                        continue
                    output = output.replace(value, "[redacted]")
                print(output[-5000:], file=sys.stderr)
                raise
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def main():
    arguments = sys.argv[1:]
    if arguments:
        groups = [arguments]
    else:
        specs = sorted((ROOT / "frontend/live-e2e").glob("*.spec.ts"))
        if not specs:
            raise RuntimeError("No live browser specs were found")
        groups = [
            [spec.name, "--output", f"test-results/live/{spec.name.removesuffix('.spec.ts')}"]
            for spec in specs
        ]
    for group in groups:
        result = run_environment(group)
        if result:
            return result
    return run_environment(None)


if __name__ == "__main__":
    raise SystemExit(main())
