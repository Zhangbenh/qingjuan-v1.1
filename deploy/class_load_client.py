#!/usr/bin/env python3
"""Bounded 27-student HTTP acceptance against an explicitly isolated cloud fixture.

Standard library only. Default is offline validation; --run explicitly starts
network activity. The workbook stays in memory: reports contain pseudonymous
slots, test answers and timing, never credentials, names, cookies or responses.

Fixture v1: isolated=true, runId, apiBaseUrl, manualTaskId, autoTaskId,
studentCount=27, students=[{slot,studentId,manualTaskStudentId,autoTaskStudentId}],
items=[{paperItemId,order,questionType,optionIds,blankCount,mediaUrls}], and
media=[{mediaId,sha256,bytes}]. Login identity determines slot, not workbook order.

The fixture builder / final database checker can import answer_value() to
reproduce every synthetic answer. Choice and judge domains cannot encode 27
distinct answers per question; blank/essay values and full-paper signatures do.
No business fixture creation, schema changes or production URLs are supported.
"""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import http.cookiejar
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from uuid import UUID
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_XLSX = ROOT / "outputs/01a1d325-6182-7021-bdcc-f613c8d2c1df/501班账号发放清单_统一账号后_20261113.xlsx"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
LOGIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
HEX = re.compile(r"^[a-f0-9]{64}$")
KINDS = {"single", "multiple", "judge", "blank", "essay"}
MISSING = object()


class CheckFailure(Exception):
    def __init__(self, code, *, unknown=False, phase=""):
        self.code, self.unknown, self.phase = code, unknown, phase


class Aborted(Exception):
    pass


def require(condition, code):
    if not condition:
        raise CheckFailure(code)


def valid_uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value.lower()
    except (ValueError, TypeError, AttributeError):
        return False


def workbook_path(explicit):
    if explicit:
        return Path(explicit)
    pointer = ROOT / ".latest501xlsx"
    if pointer.exists():
        if zipfile.is_zipfile(pointer):
            return pointer
        path = Path(pointer.read_text().strip()).expanduser()
        return path if path.is_absolute() else ROOT / path
    return DEFAULT_XLSX


def workbook_credentials(path):
    """Read cached worksheet values without third-party spreadsheet packages."""
    raw = path.read_bytes()
    found = {"teacher": [], "student": []}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = ["".join(v.itertext()) for v in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
        relationships = {v.attrib["Id"]: v.attrib["Target"]
                         for v in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))}
        for sheet in ET.fromstring(archive.read("xl/workbook.xml")).findall("m:sheets/m:sheet", NS):
            target = relationships[sheet.attrib["{" + NS["r"] + "}id"]]
            target = target.lstrip("/") if target.startswith("/") else str(PurePosixPath("xl") / target)
            require(".." not in PurePosixPath(target).parts, "WORKBOOK_UNSAFE_PATH")
            rows = []
            for row in ET.fromstring(archive.read(target)).findall("m:sheetData/m:row", NS):
                cells = {}
                for cell in row:
                    col = re.match(r"^[A-Z]+", cell.attrib.get("r", ""))
                    require(col is not None, "WORKBOOK_CELL_REFERENCE")
                    value, inline = cell.find("m:v", NS), cell.find("m:is", NS)
                    text = value.text if value is not None else "".join(inline.itertext()) if inline is not None else ""
                    cells[col.group()] = shared[int(text)] if cell.attrib.get("t") == "s" else text or ""
                rows.append(cells)
            for index, row in enumerate(rows):
                logins = [k for k, v in row.items() if v.strip() in {"登录名", "登录账号", "统一登录名", "用户名"}]
                passwords = [k for k, v in row.items() if "密码" in v and len(v) <= 30]
                if not logins or not passwords:
                    continue
                require(len(logins) == len(passwords) == 1, "WORKBOOK_AMBIGUOUS_COLUMNS")
                login_col, pass_col = logins[0], passwords[0]
                role = "student" if any(v.strip() == "学号" for v in row.values()) else "teacher"
                for candidate in rows[index + 1:]:
                    login, password = candidate.get(login_col, "").strip(), candidate.get(pass_col, "")
                    if not LOGIN.fullmatch(login) or not 1 <= len(password) <= 128:
                        continue
                    metadata = " ".join(v for k, v in candidate.items() if k not in {login_col, pass_col}).lower()
                    if role == "teacher" and any(v in metadata for v in ("停用", "禁用", "不再使用", "disabled")):
                        continue
                    found[role].append({"loginName": login, "password": password})
                break
    require(len(found["teacher"]) == 1 and len(found["student"]) == 27, "WORKBOOK_ROLE_COUNTS")
    require(len({v["loginName"].lower() for v in found["student"]}) == 27, "WORKBOOK_DUPLICATE_STUDENTS")
    return found["teacher"][0], found["student"], hashlib.sha256(raw).hexdigest()


def answer_value(run_id, slot, question, revision=3):
    """Stable synthetic answer; revision 1 inserts; revisions 2 and 3 update it."""
    order, kind = question["order"], question["questionType"]
    options = question.get("optionIds", [])
    marker = f"load:{run_id}:s{slot}:q{order}:revision{revision}"
    offset = slot + order + revision
    if kind == "single":
        return options[offset % len(options)]
    if kind == "multiple":
        selected = {offset % len(options), (offset + 1) % len(options)}
        return [option for index, option in enumerate(options) if index in selected]
    if kind == "judge":
        return "true" if offset % 2 == 0 else "false"
    if kind == "blank":
        return [f"{marker}:blank{index + 1}" for index in range(question["blankCount"])]
    return marker


def validate_fixture(fixture, api_base, workbook_sha):
    require(isinstance(fixture, dict), "FIXTURE_OBJECT")
    require(fixture.get("apiBaseUrl", "").rstrip("/") == api_base.rstrip("/"), "API_FIXTURE_URL_MISMATCH")
    fixture["apiPath"] = urllib.parse.urlsplit(api_base).path.rstrip("/")
    fixture["taskId"] = fixture.get("manualTaskId")
    fixture["questions"] = fixture.get("items", [])
    require(valid_uuid(fixture.get("autoTaskId")), "FIXTURE_AUTO_TASK_ID")
    require(fixture.get("saveRounds") == 3 and fixture.get("autoSavedQuestionCount") == 5
            and fixture.get("autoTimeLimitMinutes") == 1, "FIXTURE_SCENARIO_RULES")
    for student in fixture.get("students", []):
        student["userId"] = student.get("studentId")
        student["taskStudentId"] = student.get("manualTaskStudentId")
        require(valid_uuid(student.get("autoTaskStudentId")), "FIXTURE_AUTO_STUDENT_ID")
    require(fixture.get("schemaVersion") == 1 and fixture.get("isolated") is True, "FIXTURE_NOT_ISOLATED")
    require(isinstance(fixture.get("runId"), str) and re.fullmatch(r"[A-Za-z0-9_-]{8,64}", fixture["runId"])
            and valid_uuid(fixture.get("taskId")), "FIXTURE_IDENTIFIERS")
    parsed = urllib.parse.urlsplit(api_base)
    require(parsed.scheme == "https" or parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}, "API_REQUIRES_HTTPS")
    require(parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment, "API_URL_INVALID")
    path = parsed.path.rstrip("/")
    require(path == fixture.get("apiPath") and path.endswith("/api/v1"), "API_FIXTURE_PATH_MISMATCH")
    prefix = path[:-len("/api/v1")]
    require(len(prefix) >= 16 and prefix != "/qingjuan" and re.fullmatch(r"/[A-Za-z0-9_/-]+", prefix)
            and "//" not in prefix and all(v not in {"", ".", ".."} for v in prefix.split("/")[1:]), "API_PRODUCTION_PATH_REFUSED")
    require(fixture.get("workbookSha256", workbook_sha) == workbook_sha, "WORKBOOK_FIXTURE_MISMATCH")
    require(fixture.get("studentCount") == 27, "FIXTURE_STUDENT_COUNT")
    students, questions = fixture.get("students", []), fixture.get("questions", [])
    require(len(students) == 27 and sorted(v.get("slot", 0) for v in students) == list(range(1, 28)), "FIXTURE_SLOTS")
    for key in ("userId", "taskStudentId"):
        require(all(valid_uuid(v.get(key)) for v in students) and len({v[key] for v in students}) == 27, "FIXTURE_STUDENT_IDS")
    require(20 <= len(questions) <= 30 and [v.get("order") for v in questions] == list(range(1, len(questions) + 1)), "FIXTURE_QUESTION_COUNT_ORDER")
    require({v.get("questionType") for v in questions} == KINDS, "FIXTURE_FIVE_QUESTION_TYPES")
    require(all(valid_uuid(v.get("paperItemId")) for v in questions)
            and len({v["paperItemId"] for v in questions}) == len(questions), "FIXTURE_PAPER_ITEM_IDS")
    media = {v["mediaId"]: v for v in fixture.get("media", [])}
    require(len(media) == len(fixture.get("media", [])), "FIXTURE_DUPLICATE_MEDIA")
    for image in media.values():
        require(valid_uuid(image.get("mediaId")) and HEX.fullmatch(image.get("sha256", ""))
                and type(image.get("bytes")) is int and 0 < image["bytes"] <= 5 * 1024 * 1024, "FIXTURE_MEDIA")
    for question in questions:
        kind, options, blanks = question["questionType"], question.get("optionIds", []), question.get("blankCount", 0)
        require(isinstance(options, list) and all(isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,16}", v) for v in options)
                and len(set(options)) == len(options), "FIXTURE_OPTIONS")
        require(2 <= len(options) <= 20 if kind in {"single", "multiple"} else not options, "FIXTURE_OPTION_COUNT")
        require(type(blanks) is int and (1 <= blanks <= 20 if kind == "blank" else blanks == 0), "FIXTURE_BLANK_COUNT")
        question["media"] = []
        for url in question.get("mediaUrls", []):
            parsed_media = urllib.parse.urlsplit(url)
            require(not parsed_media.netloc or parsed_media.scheme + "://" + parsed_media.netloc == parsed.scheme + "://" + parsed.netloc, "FIXTURE_MEDIA_ORIGIN")
            match = re.fullmatch(r"(?:" + re.escape(path) + r"|/api/v1)/media/([a-fA-F0-9-]{36})/content", parsed_media.path)
            require(match is not None and match.group(1) in media and not parsed_media.query and not parsed_media.fragment, "FIXTURE_MEDIA_PATH")
            question["media"].append(media[match.group(1)])
    require(1 <= len(media) <= 12 and sum(v["bytes"] for v in media.values()) <= 25 * 1024 * 1024, "FIXTURE_MEDIA_BUDGET")
    def check_keys(value):
        if isinstance(value, dict):
            require(not any(re.search(r"password|loginname|cookie|csrf|studentname|identitynumber", k, re.I) for k in value), "FIXTURE_CONTAINS_PRIVATE_FIELDS")
            for item in value.values():
                check_keys(item)
        elif isinstance(value, list):
            for item in value:
                check_keys(item)
    check_keys(fixture)
    return parsed.scheme + "://" + parsed.netloc, sorted(media.values(), key=lambda v: v["mediaId"])


def percentile(values, fraction):
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(len(ordered) * fraction) - 1)], 2) if ordered else None


class Coordinator:
    def __init__(self, args):
        self.args, self.started = args, time.monotonic()
        self.abort_event, self.safety_event, self.stop_probe = threading.Event(), threading.Event(), threading.Event()
        self.barrier, self.lock = threading.Barrier(args.participants), threading.Lock()
        self.abort_reason, self.events, self.completed, self.answer_owners = None, [], 0, {}
        self.deadlines, self.auto_lateness = {}, []
        self.error_count = 0
        self.login_wave_active = False
        args.out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        args.out_dir.chmod(0o700)
        self.event_file = (args.out_dir / "events.jsonl").open("x")

    def abort(self, reason, *, safety=False):
        with self.lock:
            if self.abort_reason is None:
                self.abort_reason = reason
        self.abort_event.set()
        if safety:
            self.safety_event.set()
        self.barrier.abort()

    def gate(self, *, planned_login=False):
        if time.monotonic() - self.started > self.args.max_seconds:
            self.abort("MAXIMUM_DURATION", safety=True)
        if self.args.stop_file.exists():
            self.abort("EXTERNAL_STOP_FILE", safety=True)
        if self.safety_event.is_set() or self.abort_event.is_set() and not planned_login:
            raise Aborted()

    def sync(self):
        self.gate()
        try:
            self.barrier.wait(timeout=min(60, self.args.timeout + 10))
        except threading.BrokenBarrierError:
            self.abort("BARRIER_INTERRUPTED")
            raise Aborted() from None
        self.gate()

    def record(self, *, slot, phase, method, status, milliseconds, ok, error=None, size=0, order=None, unknown=False, started=None, finished=None):
        event = {"atSeconds": round((finished or time.monotonic()) - self.started, 6), "slot": slot,
                 "phase": phase, "method": method, "status": status, "milliseconds": round(milliseconds, 3),
                 "ok": ok, "errorCode": error, "responseBytes": size, "outcomeUnknown": unknown}
        if order is not None:
            event["questionOrder"] = order
        if started is not None:
            event["startedSeconds"] = round(started - self.started, 6)
        with self.lock:
            self.events.append(event)
            self.event_file.write(json.dumps(event, ensure_ascii=False) + "\n")
            self.event_file.flush()
            if not ok:
                self.error_count += 1
            failed = self.error_count >= self.args.max_errors or len(self.events) >= 50 and self.error_count / len(self.events) > self.args.max_error_rate
        if failed and not self.login_wave_active:
            self.abort("ERROR_THRESHOLD")

    def own_answer(self, answer_id, slot):
        require(valid_uuid(answer_id), "ANSWER_ID_INVALID")
        with self.lock:
            previous = self.answer_owners.setdefault(answer_id, slot)
        require(previous == slot, "ANSWER_ID_SHARED_BETWEEN_STUDENTS")

    def report(self):
        grouped = defaultdict(list)
        for event in self.events:
            grouped[event["phase"]].append(event)
        phases = {}
        for phase, events in sorted(grouped.items()):
            values = [event["milliseconds"] for event in events]
            edges = sorted([(event.get("startedSeconds", event["atSeconds"] - event["milliseconds"] / 1000), 1) for event in events if event["method"] != "CHECK"]
                           + [(event["atSeconds"], -1) for event in events if event["method"] != "CHECK"])
            active, peak = 0, 0
            for _, delta in edges:
                active += delta
                peak = max(peak, active)
            phases[phase] = {"requests": len(events), "errors": sum(not event["ok"] for event in events),
                             "p50Ms": percentile(values, .5), "p95Ms": percentile(values, .95), "maxMs": max(values),
                             "observedPeakInFlight": peak, "unknownOutcomes": sum(event["outcomeUnknown"] for event in events),
                             "errorCodes": dict(Counter(event["errorCode"] for event in events if event["errorCode"])),
                             "statuses": dict(Counter(str(event["status"]) for event in events))}
        return {"ok": not self.abort_event.is_set() and self.completed == self.args.participants, "aborted": self.abort_event.is_set(),
                "abortReason": self.abort_reason, "studentsCompleted": self.completed, "expectedStudents": self.args.participants,
                "scenario": self.args.scenario, "smokeRun": self.args.participants != 27,
                "loginMode": f"{self.args.participants}-way barrier burst" if self.args.scenario in {"login-burst", "all"} else f"batched prelogin, workers={self.args.prelogin_workers}; answering remains synchronized",
                "durationSeconds": round(time.monotonic() - self.started, 3), "errors": self.error_count,
                "requests": len(self.events), "phases": phases,
                "scope": "HTTP concurrency with independent CookieJars; not browser rendering or a capacity guarantee",
                "autoMaxSubmissionLatenessSeconds": round(max(self.auto_lateness), 3) if self.auto_lateness else None,
                "failureHandling": "Any incomplete student phase stops the cohort; unknown writes are never retried, only read back",
                "privacy": "No credentials, names, account identifiers, cookies, CSRF or response bodies in reports"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, coordinator, api_base, origin, slot):
        self.c, self.api_base, self.origin, self.slot = coordinator, api_base.rstrip("/"), origin, slot
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect())
        self.csrf = None

    def call(self, phase, method, path, body=MISSING, expected=200, *, binary=False, order=None, recovery=False, planned_login=False):
        if not recovery:
            self.c.gate(planned_login=planned_login)
        no_body = method == "GET" or path == "/auth/logout" or path.endswith("/start")
        require((body is MISSING) == no_body, "REQUEST_BODY_CONTRACT")
        headers = {"Accept": "image/png,image/jpeg,image/webp" if binary else "application/json",
                   "Origin": self.origin, "User-Agent": "Qingjuan-Isolated-Class-Acceptance/1"}
        payload = None
        if body is not MISSING:
            payload = json.dumps(body, ensure_ascii=False).encode()
            headers["Content-Type"] = "application/json"
        if method != "GET" and self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        started, status, content, error = time.monotonic(), None, b"", None
        try:
            request = urllib.request.Request(self.api_base + path, data=payload, headers=headers, method=method)
            try:
                response = self.opener.open(request, timeout=self.c.args.timeout)
            except urllib.error.HTTPError as failure:
                response = failure
            with response:
                status, content_type = response.status, response.headers.get("Content-Type", "")
                content = response.read((6 if binary else 4) * 1024 * 1024 + 1)
            require(len(content) <= (6 if binary else 4) * 1024 * 1024, "RESPONSE_TOO_LARGE")
            if status not in (expected if isinstance(expected, tuple) else (expected,)):
                try:
                    code = json.loads(content).get("error", {}).get("code", "HTTP_ERROR")
                except (ValueError, AttributeError):
                    code = "HTTP_ERROR"
                raise CheckFailure(code if isinstance(code, str) and re.fullmatch(r"[A-Z0-9_]{1,64}", code) else "HTTP_ERROR")
            if binary:
                require(content_type.split(";", 1)[0].strip() in {"image/png", "image/jpeg", "image/webp"}, "IMAGE_CONTENT_TYPE")
                result = content
            else:
                require("application/json" in content_type, "RESPONSE_CONTENT_TYPE")
                try:
                    result = json.loads(content)
                except ValueError:
                    raise CheckFailure("RESPONSE_JSON") from None
                require(isinstance(result, dict), "RESPONSE_OBJECT")
        except CheckFailure as failure:
            error = failure.code
        except Exception:
            error = "NETWORK_ERROR"
        finished = time.monotonic()
        elapsed = (finished - started) * 1000
        unknown = bool(error and method != "GET" and (status is None or status >= 500 or error in {"RESPONSE_JSON", "RESPONSE_CONTENT_TYPE", "RESPONSE_TOO_LARGE"}))
        self.c.record(slot=self.slot, phase=phase, method=method, status=status, milliseconds=elapsed,
                      ok=error is None, error=error, size=len(content), order=order, unknown=unknown,
                      started=started, finished=finished)
        if error:
            raise CheckFailure(error, unknown=unknown, phase=phase)
        return result

    def anonymous(self, phase="bootstrap"):
        result = self.call(phase, "GET", "/me")
        require(result.get("authenticated") is False and isinstance(result.get("csrfToken"), str), "ANONYMOUS_SESSION")
        self.csrf = result["csrfToken"]

    def login(self, credential, role, user_id=None, *, burst=False, phase="login"):
        result = self.call(phase, "POST", "/auth/login", credential, planned_login=burst)
        require(result.get("authenticated") is True and result.get("user", {}).get("role") == role
                and (user_id is None or result["user"].get("id") == user_id), "AUTHENTICATED_IDENTITY")
        require(isinstance(result.get("csrfToken"), str), "AUTHENTICATED_CSRF")
        self.csrf = result["csrfToken"]
        return result["user"]["id"]


def check_view(view, fixture, student, *, started):
    require(view.get("taskId") == fixture["taskId"] and view.get("taskStudentId") == student["taskStudentId"], "TASK_SCOPE_MISMATCH")
    require(view.get("answerStatus") == ("draft" if started else "not_started"), "ATTEMPT_STATE_MISMATCH")
    require(view.get("canSave") is True if started else view.get("canStart") is True, "ATTEMPT_NOT_OPEN")
    if not started:
        return
    actual = view.get("questions", [])
    require(len(actual) == len(fixture["questions"]), "QUESTION_COUNT_MISMATCH")
    for question, planned in zip(actual, fixture["questions"]):
        require(all(question.get(key) == planned[key] for key in ("paperItemId", "order", "questionType", "blankCount"))
                and [v.get("id") for v in question.get("options", [])] == planned["optionIds"], "QUESTION_PLAN_MISMATCH")
        blocks = question.get("stem", []) + [block for option in question.get("options", []) for block in option.get("content", [])]
        require({v.get("mediaId") for v in blocks if v.get("type") == "image"}
                == {v["mediaId"] for v in planned.get("media", [])}, "QUESTION_MEDIA_MISMATCH")


def task_fixture(fixture, automatic=False):
    result = dict(fixture)
    result["taskId"] = fixture["autoTaskId" if automatic else "manualTaskId"]
    return result


def task_student(student, automatic=False):
    return {**student, "taskStudentId": student["autoTaskStudentId" if automatic else "manualTaskStudentId"]}


def receipt_key(value, fixture, student, source="student"):
    require(value.get("taskId") == fixture["taskId"] and value.get("taskStudentId") == student["taskStudentId"]
            and value.get("status") == "submitted" and value.get("submissionSource") == source
            and isinstance(value.get("submittedAt"), str), "SUBMISSION_RECEIPT_MISMATCH")
    return tuple(value.get(key) for key in ("taskId", "taskStudentId", "status", "submittedAt", "submissionSource"))


def authenticate_cohort(c, args, origin, fixture, credentials):
    """Burst collects the complete planned login wave before deciding to continue."""
    clients = [Client(c, args.api_base, origin, None) for _ in credentials]
    by_user = {v["studentId"]: v for v in fixture["students"]}
    burst = args.scenario in {"login-burst", "all"}
    c.login_wave_active = burst
    def authenticate(index):
        client = clients[index]
        try:
            if burst:
                c.sync()
            client.anonymous("bootstrap" if burst else "prelogin_bootstrap")
            if burst:
                c.sync()
            user_id = client.login(credentials[index], "student", burst=burst,
                                   phase="login" if burst else "prelogin_batched")
            require(user_id in by_user, "LOGIN_STUDENT_NOT_IN_FIXTURE")
            client.student = by_user[user_id]
            client.slot = client.student["slot"]
            return True
        except Aborted:
            return False
        except CheckFailure as failure:
            if not failure.phase:
                c.record(slot=None, phase="login_validation", method="CHECK", status=None,
                         milliseconds=0, ok=False, error=failure.code)
            if not burst:
                c.abort("PRELOGIN_FAILED")
            return False
        except Exception:
            c.abort("AUTH_CLIENT_INTERNAL_ERROR")
            return False
    with ThreadPoolExecutor(max_workers=args.participants if burst else args.prelogin_workers,
                            thread_name_prefix="login") as workers:
        results = list(workers.map(authenticate, range(len(clients))))
    c.login_wave_active = False
    if not all(results):
        c.abort("LOGIN_COHORT_INCOMPLETE")
        return []
    require(len({client.slot for client in clients}) == len(clients), "LOGIN_STUDENT_DUPLICATED")
    return clients


def checkpoint(c):
    if not c.args.pause_before_repeat:
        return
    with c.lock:
        marker = c.args.out_dir / "manual-submitted.checkpoint"
        if not marker.exists():
            marker.write_text("All initial manual submissions acknowledged; no repeat sent.\n")
    continue_file = c.args.out_dir / "CONTINUE_REPEAT"
    while not continue_file.exists():
        c.gate()
        c.abort_event.wait(.2)


def student_worker(c, args, fixture, images, client, automatic=False):
    student, scoped = task_student(client.student, automatic), task_fixture(fixture, automatic)
    task = "/student/tasks/" + scoped["taskId"]
    phase_prefix, phase = ("auto_" if automatic else ""), "task_read"
    try:
        phase = phase_prefix + "task_read"; c.sync()
        check_view(client.call(phase, "GET", task), scoped, student, started=False)
        phase = phase_prefix + "start"; c.sync()
        view = client.call(phase, "POST", task + "/start")
        check_view(view, scoped, student, started=True)
        if automatic:
            require(isinstance(view.get("effectiveDeadlineAt"), str), "AUTO_DEADLINE_MISSING")
            deadline = datetime.fromisoformat(view["effectiveDeadlineAt"].replace("Z", "+00:00")).timestamp()
            server_now = datetime.fromisoformat(view["serverNow"].replace("Z", "+00:00")).timestamp()
            require(40 <= deadline - server_now <= 61, "AUTO_DEADLINE_NOT_ONE_MINUTE")
            with c.lock:
                c.deadlines[client.slot] = (time.monotonic() + deadline - server_now, deadline)
        answers = {v["paperItemId"]: v for v in view.get("answers", [])}
        require(set(answers) == {v["paperItemId"] for v in scoped["questions"]}
                and all(v.get("version") == 0 and v.get("answerId") is None for v in answers.values()), "FIXTURE_ATTEMPT_NOT_EMPTY")
        for image in images:
            phase = phase_prefix + "image"; c.sync()
            content = client.call(phase, "GET", "/media/" + image["mediaId"] + "/content", binary=True)
            require(len(content) == image["bytes"] and hashlib.sha256(content).hexdigest() == image["sha256"], "IMAGE_INTEGRITY_MISMATCH")
        selected = scoped["questions"][:5] if automatic else scoped["questions"]
        for revision in range(1, 2 if automatic else 4):
            phase = phase_prefix + "save_revision_" + str(revision)
            for question in selected:
                c.sync()
                item = question["paperItemId"]
                value = answer_value(scoped["runId"], client.slot, question, revision)
                saved = client.call(phase, "PUT", task + "/answers/" + item,
                                    {"answerContent": value, "expectedVersion": answers[item]["version"]},
                                    expected=201 if revision == 1 else 200, order=question["order"])
                require(saved.get("paperItemId") == item and saved.get("answerContent") == value
                        and saved.get("version") == answers[item]["version"] + 1, "SAVE_RESPONSE_MISMATCH")
                c.own_answer(saved.get("answerId"), client.slot)
                answers[item] = saved
        phase = phase_prefix + "reread"; c.sync()
        view = client.call(phase, "GET", task)
        check_view(view, scoped, student, started=True)
        read_back = {v["paperItemId"]: v for v in view.get("answers", [])}
        require(set(read_back) == set(answers), "REREAD_ANSWER_SET_MISMATCH")
        for item, previous in answers.items():
            require(all(read_back[item].get(k) == previous.get(k) for k in ("answerId", "answerContent", "version")), "REREAD_ANSWER_MISMATCH")
        if automatic:
            phase = "auto_wait"; c.sync()
            with c.lock:
                target = max(value[0] for value in c.deadlines.values()) + .5
            while time.monotonic() < target:
                c.gate(); c.abort_event.wait(min(.2, target - time.monotonic()))
            phase = "auto_receipt"; c.sync()
            local_deadline, deadline = c.deadlines[client.slot]
            while True:
                c.gate()
                result = client.call(phase, "GET", task + "/receipt", expected=(200, 409))
                if result.get("status") == "submitted":
                    receipt_key(result, scoped, student, "timeout")
                    submitted = datetime.fromisoformat(result["submittedAt"].replace("Z", "+00:00")).timestamp()
                    require(0 <= submitted - deadline <= 15, "AUTO_SUBMISSION_TOO_LATE")
                    with c.lock:
                        c.auto_lateness.append(submitted - deadline)
                    return True
                require(result.get("error", {}).get("code") == "NOT_SUBMITTED", "AUTO_RECEIPT_UNEXPECTED_ERROR")
                require(time.monotonic() < local_deadline + 15, "AUTO_RECEIPT_TIMEOUT")
                c.abort_event.wait(1)
        payload = {"answerVersions": [{"paperItemId": q["paperItemId"], "version": answers[q["paperItemId"]]["version"]} for q in scoped["questions"]]}
        phase = "submit"; c.sync()
        first = receipt_key(client.call(phase, "POST", task + "/submit", payload), scoped, student)
        c.sync()
        checkpoint(c)
        phase = "repeat_submit"; c.sync()
        require(receipt_key(client.call(phase, "POST", task + "/submit", payload), scoped, student) == first, "REPEATED_SUBMISSION_CHANGED")
        phase = "receipt"; c.sync()
        require(receipt_key(client.call(phase, "GET", task + "/receipt"), scoped, student) == first, "RECEIPT_CHANGED")
        return True
    except Aborted:
        return False
    except CheckFailure as failure:
        c.abort("STUDENT_PHASE_FAILED")
        if not failure.phase:
            c.record(slot=client.slot, phase=phase + "_validation", method="CHECK", status=None, milliseconds=0, ok=False, error=failure.code)
        if failure.unknown:
            recovery = task + "/receipt" if phase in {"submit", "repeat_submit"} else task
            try:
                client.call("reconcile_" + phase, "GET", recovery, recovery=True)
            except CheckFailure:
                pass
        return False
    except Exception:
        c.record(slot=client.slot, phase=phase + "_validation", method="CHECK", status=None, milliseconds=0, ok=False, error="CLIENT_INTERNAL_ERROR")
        c.abort("CLIENT_INTERNAL_ERROR")
        return False


def parallel_students(c, args, fixture, images, clients, automatic=False):
    with ThreadPoolExecutor(max_workers=args.participants, thread_name_prefix="student") as workers:
        futures = [workers.submit(student_worker, c, args, fixture, images, client, automatic) for client in clients]
        return all(future.result() for future in futures)


def logout_cohort(c, clients):
    def logout(client):
        try:
            c.sync()
            require(client.call("logout", "POST", "/auth/logout").get("authenticated") is False, "LOGOUT_MISMATCH")
            return True
        except (CheckFailure, Aborted):
            c.abort("LOGOUT_FAILED")
            return False
    with ThreadPoolExecutor(max_workers=len(clients), thread_name_prefix="logout") as workers:
        return all(workers.map(logout, clients))


def probe(c, origin, index, stage):
    path, name = ("/", "website") if index % 2 == 0 else ("/api/v1/catalog", "catalog")
    started, status, error, size = time.monotonic(), None, None, 0
    try:
        opener = urllib.request.build_opener(NoRedirect())
        request = urllib.request.Request(origin + path, headers={"User-Agent": "Qingjuan-Isolated-Class-Website-Probe/1"})
        with opener.open(request, timeout=min(c.args.timeout, 3)) as response:
            status, size = response.status, len(response.read(65536))
        if status != 200:
            error = "WEBSITE_HTTP_ERROR"
    except urllib.error.HTTPError as failure:
        status, error = failure.code, "WEBSITE_HTTP_ERROR"
    except Exception:
        error = "WEBSITE_NETWORK_ERROR"
    elapsed = (time.monotonic() - started) * 1000
    c.record(slot=None, phase="probe_" + stage + "_" + name, method="GET", status=status,
             milliseconds=elapsed, ok=error is None, error=error, size=size)
    return name, elapsed, error


def probe_loop(c, origin, baseline):
    index, bad = 0, 0
    while not c.stop_probe.is_set() and not c.abort_event.is_set():
        name, elapsed, error = probe(c, origin, index, "during")
        bad = bad + 1 if error or elapsed >= c.args.probe_slow_ms else 0
        if bad >= c.args.probe_failure_limit:
            c.abort("WEBSITE_PROBE_THRESHOLD", safety=True)
        index += 1
        c.stop_probe.wait(c.args.probe_interval)


def external_guard(c):
    while not c.stop_probe.is_set():
        if c.args.stop_file.exists():
            c.abort("EXTERNAL_STOP_FILE", safety=True)
            return
        if time.monotonic() - c.started > c.args.max_seconds:
            c.abort("MAXIMUM_DURATION", safety=True)
            return
        c.stop_probe.wait(.2)


def run(args, fixture, origin, images, teacher, credentials):
    c = Coordinator(args)
    guard = threading.Thread(target=external_guard, args=(c,), daemon=True)
    guard.start()
    thread = None
    try:
        client = Client(c, args.api_base, origin, 0)
        client.anonymous("teacher_bootstrap")
        client.login(teacher, "teacher", phase="teacher_login")
        ids = []
        if args.scenario in {"answer-burst", "all"}:
            ids.append(fixture["manualTaskId"])
        if args.scenario in {"auto-timeout", "all"}:
            ids.append(fixture["autoTaskId"])
        for task_id in ids:
            task = client.call("teacher_fixture_read", "GET", "/teacher/tasks/" + task_id)
            require(task.get("taskId") == task_id and task.get("status") == "open"
                    and task.get("progress", {}).get("expected") == 27 and task.get("progress", {}).get("submitted") == 0
                    and len(task.get("questions", [])) == len(fixture["questions"]), "TEACHER_FIXTURE_NOT_READY")
        require(client.call("teacher_logout", "POST", "/auth/logout").get("authenticated") is False, "TEACHER_LOGOUT_MISMATCH")
        if not args.smoke_students:
            baseline, index = defaultdict(list), 0
            baseline_until = time.monotonic() + args.baseline_seconds
            bad = 0
            while time.monotonic() < baseline_until:
                c.gate()
                name, elapsed, error = probe(c, origin, index, "baseline")
                bad = bad + 1 if error or elapsed >= args.probe_slow_ms else 0
                if bad >= args.probe_failure_limit:
                    c.abort("WEBSITE_BASELINE_FAILED", safety=True)
                    raise Aborted()
                baseline[name].append(elapsed)
                index += 1
                c.abort_event.wait(min(args.probe_interval, max(0, baseline_until - time.monotonic())))
            require(all(baseline[name] for name in ("website", "catalog")), "WEBSITE_BASELINE_INCOMPLETE")
            thread = threading.Thread(target=probe_loop, args=(c, origin, baseline), daemon=True)
            thread.start()
        clients = authenticate_cohort(c, args, origin, fixture, credentials[:args.participants])
        require(len(clients) == args.participants, "AUTHENTICATED_COHORT_INCOMPLETE")
        c.active_slots = {client.slot for client in clients}
        c.gate()
        success = True
        if args.scenario in {"answer-burst", "all"}:
            success = parallel_students(c, args, fixture, images, clients)
        if success and args.scenario in {"auto-timeout", "all"}:
            success = parallel_students(c, args, fixture, images, clients, automatic=True)
        if success and not c.abort_event.is_set() and logout_cohort(c, clients):
            c.completed = args.participants
    except CheckFailure as failure:
        if not c.abort_event.is_set():
            c.record(slot=0, phase="preflight_validation", method="CHECK", status=None, milliseconds=0, ok=False, error=failure.code)
            c.abort("PREFLIGHT_FAILED")
    except Aborted:
        pass
    except Exception:
        c.abort("CLIENT_INTERNAL_ERROR")
    finally:
        c.stop_probe.set()
        if thread is not None:
            thread.join(timeout=min(args.timeout, 3) + 2)
        guard.join(timeout=1)
        c.event_file.close()
    report = c.report()
    report.update(runId=fixture["runId"], questions=len(fixture["questions"]), mediaPerStudent=len(images),
                  baselineSeconds=0 if args.smoke_students else args.baseline_seconds,
                  probeIntervalSeconds=args.probe_interval,
                  websiteProbes="skipped: loopback contract smoke" if args.smoke_students else "20s minimum baseline and continuous low-frequency probes")
    (args.out_dir / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    expected = {"runId": fixture["runId"], "manualSaveRevision": 3, "autoSavedQuestionCount": 5,
                "versionNote": "Expected versions below are last-save versions. Finalization inserts unsaved blanks at 1 and objective grading increments version once.",
                "students": [{"slot": slot, "manualAnswers": [{"paperItemId": q["paperItemId"], "savedVersion": 3,
                    "answerContent": answer_value(fixture["runId"], slot, q, 3)} for q in fixture["questions"]],
                    "autoSavedAnswers": [{"paperItemId": q["paperItemId"], "savedVersion": 1,
                    "answerContent": answer_value(fixture["runId"], slot, q, 1)} for q in fixture["questions"][:5]]}
                    for slot in range(1, 28)]}
    (args.out_dir / "expected-answers.json").write_text(json.dumps(expected, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", required=True)
    parser.add_argument("--fixture", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--xlsx", type=Path, help="Private local workbook; default .latest501xlsx pointer or current class501 workbook")
    parser.add_argument("--run", action="store_true", help="Explicitly authorize this bounded isolated network run")
    parser.add_argument("--scenario", choices=["login-burst", "answer-burst", "auto-timeout", "all"], default="all")
    parser.add_argument("--prelogin-workers", type=int, default=3)
    parser.add_argument("--smoke-students", type=int, choices=[2, 3], help="Local-loopback contract smoke only; fixture still contains all 27 students")
    parser.add_argument("--stop-file", type=Path, help="External resource guard creates this file to stop new work; default OUT_DIR/STOP")
    parser.add_argument("--pause-before-repeat", action="store_true", help="Wait for OUT_DIR/CONTINUE_REPEAT after first manual submission checkpoint")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--max-seconds", type=float, default=600)
    parser.add_argument("--max-errors", type=int, default=3)
    parser.add_argument("--max-error-rate", type=float, default=.05)
    parser.add_argument("--probe-interval", type=float, default=1)
    parser.add_argument("--baseline-seconds", type=float, default=20)
    parser.add_argument("--probe-slow-ms", type=float, default=3000)
    parser.add_argument("--probe-failure-limit", type=int, default=2)
    args = parser.parse_args()
    require(1 <= args.timeout <= 60 and 30 <= args.max_seconds <= 900 and 1 <= args.max_errors <= 27
            and 0 < args.max_error_rate <= .5 and 1 <= args.probe_interval <= 10
            and 100 <= args.probe_slow_ms <= 30000 and 20 <= args.baseline_seconds <= 60
            and 1 <= args.prelogin_workers <= 5 and 1 <= args.probe_failure_limit <= 5, "CLIENT_LIMITS_INVALID")
    args.participants = args.smoke_students or 27
    args.stop_file = args.stop_file or args.out_dir / "STOP"
    if args.smoke_students:
        require(urllib.parse.urlsplit(args.api_base).hostname in {"127.0.0.1", "localhost", "::1"}, "SMOKE_ONLY_ON_LOOPBACK")
    teacher, students, workbook_sha = workbook_credentials(workbook_path(args.xlsx))
    require(args.fixture.stat().st_mode & 0o077 == 0 and args.fixture.stat().st_size <= 2 * 1024 * 1024, "FIXTURE_PRIVATE_FILE_REQUIRED")
    fixture = json.loads(args.fixture.read_text())
    origin, images = validate_fixture(fixture, args.api_base, workbook_sha)
    if not args.run:
        print(json.dumps({"ok": True, "mode": "offline_validation_only", "networkStarted": False,
                          "students": len(students), "teachers": 1, "questions": len(fixture["questions"]),
                          "uniqueImages": len(images), "runId": fixture["runId"]}))
        return 0
    return run(args, fixture, origin, images, teacher, students)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except CheckFailure as failure:
        print(json.dumps({"ok": False, "errorCode": failure.code}))
        raise SystemExit(1)
    except Exception as failure:
        print(json.dumps({"ok": False, "errorCode": "LOCAL_" + type(failure).__name__.upper()}))
        raise SystemExit(1)
