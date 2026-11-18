"""Personal deadlines and finalization verified in separate disposable DB sessions."""

from __future__ import annotations

import os
import selectors
import subprocess
import time


def verify(database, sql, sql_command, redact):
    if not database.startswith("qingjuan_verify_"):
        raise RuntimeError("Student attempt concurrency checks require a disposable database")

    def aid(number):
        return f"61000000-0000-4000-8000-{number:012d}"

    teacher, student, classroom, paper, item = [aid(number) for number in range(1, 6)]
    sql(f"""
BEGIN;
INSERT INTO users(id,name,login_name,password_hash,role,identity_number) VALUES
 ('{teacher}','计时并发教师（虚构）','attempt_race_teacher','test-only-not-a-login-secret','teacher',NULL),
 ('{student}','计时并发学生（虚构）','attempt_race_student','test-only-not-a-login-secret','student','ATTEMPT-RACE001');
INSERT INTO classes(id,name,school_year,grade_level,class_number,managed_by)
 VALUES('{classroom}','计时并发班','2026-2027',5,61,'{teacher}');
INSERT INTO papers(id,title,subject,created_by) VALUES('{paper}','计时并发卷','科学','{teacher}');
INSERT INTO paper_items(id,paper_id,sort_order,score,question_snapshot)
 VALUES('{item}','{paper}',1,5,
 '{{"question_type":"essay","subject":"科学","stem":[{{"type":"text","text":"虚构并发题"}}],
 "options":[],"blank_count":0,"reference_answer":"参考答案","rubric":"满分5分","knowledge_tags":[]}}');
UPDATE papers SET status='locked' WHERE id='{paper}';
COMMIT;
""", database, capture=True)

    for base in (100, 200, 300):
        task, recipient = aid(base), aid(base + 1)
        sql(f"""
BEGIN;
INSERT INTO tasks(id,paper_id,title,published_by,published_at,time_limit_minutes)
 VALUES('{task}','{paper}','计时并发任务{base}','{teacher}',clock_timestamp()-interval '1 hour',1);
INSERT INTO task_students(id,task_id,student_id,student_name_snapshot,student_number_snapshot,
 class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot)
 VALUES('{recipient}','{task}','{student}','计时并发学生（虚构）','ATTEMPT-RACE001',
 '{classroom}','计时并发班','2026-2027',5);
COMMIT;
""", database, capture=True)

    def race(first, second, label):
        process = subprocess.Popen(
            sql_command(database), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True,
        )
        process.stdin.write("SET statement_timeout='8s';\nBEGIN;\n" + first
                            + "\n\\echo QJ_ATTEMPT_LOCK_READY\nSELECT pg_sleep(0.65);\nCOMMIT;\n")
        process.stdin.close()
        process.stdin = None
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        try:
            output, deadline = "", time.monotonic() + 10
            while time.monotonic() < deadline:
                if not selector.select(timeout=0.2):
                    continue
                chunk = os.read(process.stdout.fileno(), 4096).decode()
                if not chunk:
                    break
                output += chunk
                if "QJ_ATTEMPT_LOCK_READY" in output:
                    break
            else:
                raise RuntimeError(label + ": lock holder did not become ready")
            if "QJ_ATTEMPT_LOCK_READY" not in output:
                raise RuntimeError(label + ": " + redact(process.stderr.read()))
            result = subprocess.run(
                sql_command(database), input="SET statement_timeout='8s';\nBEGIN;\n" + second + "\nCOMMIT;\n",
                text=True, capture_output=True, timeout=15,
            )
            first_output, errors = process.communicate(timeout=15)
            if process.returncode or result.returncode:
                raise RuntimeError(label + ": " + redact(errors or result.stderr or first_output or result.stdout))
            print("PASS " + label, flush=True)
        finally:
            selector.close()
            if process.poll() is None:
                process.kill()
                process.communicate()

    task, recipient = aid(100), aid(101)
    start = f"""
SELECT id FROM tasks WHERE id='{task}' FOR UPDATE;
WITH moment AS MATERIALIZED (SELECT clock_timestamp() AS started)
UPDATE task_students s SET status='draft',started_at=m.started,
 effective_deadline_at=m.started+interval '1 minute'
FROM moment m WHERE s.id='{recipient}' AND s.status='not_started';
"""
    race(start, start, "concurrent starts fix the first deadline without extending it")
    if sql(f"SELECT status='draft' AND effective_deadline_at=started_at+interval '1 minute' "
           f"AND updated_at<clock_timestamp()-interval '0.3 seconds' FROM task_students WHERE id='{recipient}';",
           database, capture=True).strip() != "t":
        raise RuntimeError("Concurrent resume changed the first start or deadline")

    def initialize_due(base):
        sql(f"""
BEGIN;
SELECT id FROM tasks WHERE id='{aid(base)}' FOR UPDATE;
WITH moment AS MATERIALIZED (SELECT clock_timestamp()-interval '10 minutes' AS started)
UPDATE task_students s SET status='draft',started_at=m.started,
 effective_deadline_at=m.started+interval '1 minute'
FROM moment m WHERE s.id='{aid(base + 1)}';
COMMIT;
""", database, capture=True)

    def finalize(base):
        return f"""
SELECT id FROM tasks WHERE id='{aid(base)}' FOR UPDATE;
SELECT id FROM task_students WHERE id='{aid(base + 1)}' FOR UPDATE;
INSERT INTO answer_records(task_student_id,paper_item_id,answer_content)
 SELECT id,'{item}','""'::jsonb FROM task_students WHERE id='{aid(base + 1)}' AND status='draft';
UPDATE task_students SET status='submitted',submitted_at=clock_timestamp(),submission_source='timeout'
 WHERE id='{aid(base + 1)}' AND status='draft';
"""

    initialize_due(200)
    race(finalize(200), finalize(200), "competing timeout finalizers create one submission and one answer")
    result = sql(f"""SELECT s.status='submitted' AND s.submission_source='timeout'
 AND s.submitted_at>s.effective_deadline_at AND count(a.id)=1 AND min(a.version)=1
 FROM task_students s LEFT JOIN answer_records a ON a.task_student_id=s.id
 WHERE s.id='{aid(201)}' GROUP BY s.id;""", database, capture=True).strip()
    if result != "t":
        raise RuntimeError("Competing timeout finalizers changed the saved result")

    initialize_due(300)
    closing = finalize(300) + f"""
UPDATE tasks SET status='closed',closed_at=clock_timestamp() WHERE id='{aid(300)}';
"""
    replay = f"""
SELECT id FROM tasks WHERE id='{aid(300)}' FOR UPDATE;
SELECT id FROM task_students WHERE id='{aid(301)}' FOR UPDATE;
DO $$ BEGIN
 IF (SELECT status FROM task_students WHERE id='{aid(301)}') <> 'submitted' THEN
  RAISE EXCEPTION 'close failed to finalize a previously expired attempt';
 END IF;
END $$;
"""
    race(closing, replay, "manual close finalizes expired work before a competing receipt read")
    if sql(f"SELECT t.status='closed' AND s.status='submitted' AND s.submission_source='timeout' "
           f"FROM tasks t JOIN task_students s ON s.task_id=t.id WHERE t.id='{aid(300)}';",
           database, capture=True).strip() != "t":
        raise RuntimeError("Manual close lost an already expired submission")
