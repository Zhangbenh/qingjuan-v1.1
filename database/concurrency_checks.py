"""Integration checks using separate PostgreSQL sessions, not mocked requests."""

from __future__ import annotations

import json
import os
import selectors
import subprocess
import time


def identifier(number: int) -> str:
    return f"10000000-0000-4000-8000-{number:012d}"


def literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def verify(database, sql, sql_command, redact):
    teacher, student, classroom, paper, item = [identifier(n) for n in range(1, 6)]
    content = literal(json.dumps({
        "question_type": "essay", "subject": "科学",
        "stem": [{"type": "text", "text": "并发验证用虚构简答题"}],
        "options": [], "blank_count": 0, "reference_answer": "说明实验依据",
        "rubric": "满分5分", "knowledge_tags": ["实验记录"],
    }, ensure_ascii=False))
    setup = f"""
BEGIN;
INSERT INTO users(id,name,login_name,password_hash,role,identity_number) VALUES
('{teacher}','并发教师（虚构）','concurrency_teacher','test-only-not-a-login-secret','teacher',NULL),
('{student}','并发学生（虚构）','concurrency_student','test-only-not-a-login-secret','student','CONCURRENCY001');
INSERT INTO classes(id,name,school_year,grade_level,class_number,managed_by)
VALUES('{classroom}','并发验证班','2026-2027',6,1,'{teacher}');
INSERT INTO papers(id,title,subject,created_by) VALUES('{paper}','并发验证卷','科学','{teacher}');
INSERT INTO paper_items(id,paper_id,sort_order,score,question_snapshot)
VALUES('{item}','{paper}',1,5,{content}::jsonb);
UPDATE papers SET status='locked' WHERE id='{paper}';
"""
    for base in (10, 20, 30):
        task, recipient, answer = [identifier(base + n) for n in range(3)]
        setup += f"""
INSERT INTO tasks(id,paper_id,title,published_by) VALUES('{task}','{paper}','并发任务{base}','{teacher}');
INSERT INTO task_students(id,task_id,student_id,student_name_snapshot,student_number_snapshot,
class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot)
VALUES('{recipient}','{task}','{student}','并发学生（虚构）','CONCURRENCY001','{classroom}','并发验证班','2026-2027',6);
UPDATE task_students SET status='draft',started_at=now(),saved_at=now() WHERE id='{recipient}';
INSERT INTO answer_records(id,task_student_id,paper_item_id,answer_content)
VALUES('{answer}','{recipient}','{item}','"initial answer"');
"""
    setup += f"UPDATE task_students SET status='submitted',submitted_at=now(),submission_source='student' WHERE id='{identifier(31)}';\nCOMMIT;"
    sql(setup, database, capture=True)

    def guarded_process(text):
        process = subprocess.Popen(sql_command(database), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        process.stdin.write("SET statement_timeout='8s';\n" + text)
        process.stdin.close()
        process.stdin = None
        return process

    def await_lock(process):
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        output = ""
        deadline = time.monotonic() + 10
        try:
            while time.monotonic() < deadline:
                if not selector.select(timeout=0.2):
                    continue
                chunk = os.read(process.stdout.fileno(), 4096).decode()
                if not chunk:
                    break
                output += chunk
                if "QJ_LOCK_READY" in output:
                    return
            raise RuntimeError("Concurrent session did not acquire its lock: " + redact(output))
        finally:
            selector.close()

    def finish(process):
        output, errors = process.communicate(timeout=15)
        if process.returncode:
            raise RuntimeError(redact(errors or output))
        return output.strip()

    def race_rejection(base, first_update, label):
        task, recipient, answer = [identifier(base + n) for n in range(3)]
        holder = guarded_process(f"""
BEGIN;
SELECT id FROM tasks WHERE id='{task}' FOR UPDATE;
\\echo QJ_LOCK_READY
SELECT pg_sleep(0.65);
{first_update}
COMMIT;
""")
        try:
            await_lock(holder)
            saver = subprocess.run(sql_command(database), input=f"""
\\set VERBOSITY verbose
SET statement_timeout='8s';
BEGIN;
SELECT id FROM tasks WHERE id='{task}' FOR UPDATE;
UPDATE answer_records SET answer_content='"late answer"',version=version+1 WHERE id='{answer}';
COMMIT;
""", text=True, capture_output=True, timeout=15)
            finish(holder)
            if saver.returncode == 0 or "23514" not in saver.stderr:
                raise RuntimeError(label + ": expected a business rejection, got " + redact(saver.stderr or saver.stdout))
            unchanged = sql(f"SELECT answer_content='\"initial answer\"'::jsonb AND version=1 FROM answer_records WHERE id='{answer}';", database, capture=True).strip()
            if unchanged != "t":
                raise RuntimeError(label + ": rejected save changed the answer")
            print("PASS " + label, flush=True)
        finally:
            if holder.poll() is None:
                holder.kill()
                holder.communicate()

    race_rejection(10, f"UPDATE tasks SET status='closed',closed_at=clock_timestamp() WHERE id='{identifier(10)}';",
                   "concurrent close rejects delayed autosave")
    race_rejection(20, f"UPDATE task_students SET status='submitted',submitted_at=clock_timestamp(),submission_source='student' WHERE id='{identifier(21)}';",
                   "concurrent submission rejects delayed autosave")

    task, answer = identifier(30), identifier(32)
    first = guarded_process(f"""
BEGIN;
SELECT id FROM tasks WHERE id='{task}' FOR UPDATE;
\\echo QJ_LOCK_READY
SELECT pg_sleep(0.65);
WITH changed AS (
 UPDATE answer_records SET score=3,comment='first confirmation',graded_by='{teacher}',graded_at=clock_timestamp(),
 grading_source='teacher',version=version+1 WHERE id='{answer}' AND version=1 RETURNING id
) SELECT 'changed=' || count(*) FROM changed;
COMMIT;
""")
    try:
        await_lock(first)
        second = subprocess.run(sql_command(database), input=f"""
SET statement_timeout='8s';
BEGIN;
SELECT id FROM tasks WHERE id='{task}' FOR UPDATE;
WITH changed AS (
 UPDATE answer_records SET score=4,comment='stale confirmation',graded_by='{teacher}',graded_at=clock_timestamp(),
 grading_source='teacher',version=version+1 WHERE id='{answer}' AND version=1 RETURNING id
) SELECT 'changed=' || count(*) FROM changed;
COMMIT;
""", text=True, capture_output=True, timeout=15)
        first_output = finish(first)
        if second.returncode or "changed=1" not in first_output or "changed=0" not in second.stdout:
            raise RuntimeError("Concurrent version check failed: " + redact(second.stderr or second.stdout))
        result = sql(f"SELECT score=3 AND version=2 FROM answer_records WHERE id='{answer}';", database, capture=True).strip()
        if result != "t":
            raise RuntimeError("Old confirmation overwrote the accepted grade")
        print("PASS concurrent grading preserves newer confirmed result", flush=True)
    finally:
        if first.poll() is None:
            first.kill()
            first.communicate()
