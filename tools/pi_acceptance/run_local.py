"""Start a disposable five-question API for the independent Pi browser tests.

Only randomly named qingjuan_verify_* databases are created or removed. The
production database, original frontend and existing development servers are
never altered. The caller owns its separately selected frontend port.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from tests.student_browser_support import seed_student_browser_fixture
from tests.support import ORIGIN, PASSWORD, seed_records, verification_database
from tests.task_support import publish_ok
from tests.test_foundation_api import API, login


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frontend-port", type=int, default=5175)
    parser.add_argument("--production", action="store_true", help="Build and preview the real Pi shell, including its offline service worker")
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    args.artifacts.mkdir(parents=True, exist_ok=True, mode=0o700)
    origin = f"http://127.0.0.1:{args.frontend_port}"
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    with verification_database() as database, tempfile.TemporaryDirectory(prefix="qj-pi-test-") as tmp:
        records = seed_records(database)
        fixture = seed_student_browser_fixture(database, records, Path(tmp))
        settings = Settings(db_dsn=database.app_dsn, allowed_origins=(ORIGIN,), media_root=Path(tmp), auto_submit_enabled=False)
        with TestClient(create_app(settings), base_url=ORIGIN) as teacher:
            login(teacher)
            tasks = {}
            for label in ["normal", "offline", "save_unknown", "submit_unknown", "timeout", "conflict"]:
                paper = teacher.get(API + f"/teacher/papers/{fixture['paperId']}").json()
                extra = {"timeLimitMinutes": 1} if label == "timeout" else {}
                task, _ = publish_ok(teacher, paper, [fixture["classId"]], title=f"Pi 验收 {label}", **extra)
                tasks[label] = task["taskId"]
        port = free_port()
        backend_url = f"http://127.0.0.1:{port}"
        public = {"origin": origin, "backendUrl": backend_url, "tasks": tasks, "fixture": fixture, "database": database.name}
        receipt = args.artifacts / "local-environment.json"
        receipt.write_text(json.dumps(public, ensure_ascii=False, indent=2))
        receipt.chmod(0o600)
        env = dict(os.environ, QINGJUAN_DATABASE_URL=database.app_dsn,
                   QINGJUAN_ALLOWED_ORIGINS=origin, QINGJUAN_EXTERNAL_PATH_PREFIX="/qingjuan",
                   QINGJUAN_MEDIA_ROOT=tmp, QINGJUAN_RECOGNITION_ROOT=tmp,
                   QINGJUAN_RECOGNITION_ENABLED="false", QINGJUAN_AUTO_SUBMIT_ENABLED="true",
                   QINGJUAN_BACKEND_URL=backend_url, QINGJUAN_PI_BASE_URL=origin + "/qingjuan/pi/",
                   QINGJUAN_PI_FIXTURE=json.dumps(public, ensure_ascii=False),
                   QINGJUAN_PI_STUDENT_LOGIN="fixture.student", QINGJUAN_PI_STUDENT_PASSWORD=PASSWORD,
                   QINGJUAN_PI_TEACHER_LOGIN="fixture.teacher.a", QINGJUAN_PI_TEACHER_PASSWORD=PASSWORD)
        processes = []
        with (args.artifacts / "local-services.log").open("w") as logs:
            try:
                api = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", str(port), "--no-access-log", "--no-proxy-headers"], cwd=ROOT / "backend", env=env, stdout=logs, stderr=subprocess.STDOUT)
                processes.append(api)
                for _ in range(150):
                    if api.poll() is not None:
                        raise RuntimeError("Disposable API exited; inspect private service log")
                    try:
                        with urlopen(backend_url + "/health/ready", timeout=1) as response:
                            if response.status == 200:
                                break
                    except (URLError, TimeoutError):
                        time.sleep(0.2)
                else:
                    raise RuntimeError("Disposable API readiness timeout")
                if args.production:
                    subprocess.run(["npm", "run", "build"], cwd=ROOT / "frontend-pi", env=env, stdout=logs, stderr=subprocess.STDOUT, check=True)
                mode = "preview" if args.production else "dev"
                # Vite preview inherits server.proxy. Verify this via /pi/me below.
                frontend = subprocess.Popen(["npm", "run", mode, "--", "--host", "127.0.0.1", "--port", str(args.frontend_port), "--strictPort"], cwd=ROOT / "frontend-pi", env=env, stdout=logs, stderr=subprocess.STDOUT)
                processes.append(frontend)
                for _ in range(150):
                    if frontend.poll() is not None:
                        raise RuntimeError("Pi frontend exited; inspect private service log")
                    try:
                        with urlopen(origin + "/qingjuan/pi/", timeout=1) as response:
                            if response.status == 200:
                                break
                    except (URLError, TimeoutError):
                        time.sleep(0.2)
                else:
                    raise RuntimeError("Pi frontend readiness timeout")
                with urlopen(origin + "/qingjuan/api/v1/pi/me", timeout=5) as response:
                    auth = json.load(response)
                    if response.status != 200 or auth.get("authenticated") is not False or not auth.get("csrfToken"):
                        raise RuntimeError("Pi same-origin API proxy verification failed")
                if args.production:
                    with urlopen(origin + "/qingjuan/pi/sw.js", timeout=5) as response:
                        if response.status != 200 or "text/html" in response.headers.get("Content-Type", ""):
                            raise RuntimeError("Pi production service worker missing")
                print(json.dumps({"piEnvironmentReady": True, "receipt": str(receipt)}, ensure_ascii=False), flush=True)
                if command:
                    return subprocess.run(command, cwd=ROOT, env=env).returncode
                while all(p.poll() is None for p in processes):
                    time.sleep(0.5)
                return 1
            finally:
                for process in reversed(processes):
                    if process.poll() is None:
                        process.terminate()
                for process in processes:
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
