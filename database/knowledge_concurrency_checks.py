"""Knowledge relationship constraints verified with independent DB sessions."""

from __future__ import annotations

import os
import selectors
import subprocess
import time


def verify(database, sql, sql_command, redact):
    if not database.startswith("qingjuan_verify_"):
        raise RuntimeError("Knowledge concurrency checks require a disposable database")

    def kid(number):
        return f"50000000-0000-4000-8000-{number:012d}"

    teacher = "00000000-0000-4000-8000-000000000001"

    def holder(statement):
        process = subprocess.Popen(sql_command(database), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        process.stdin.write("SET statement_timeout='8s';\nBEGIN;\n" + statement
                            + "\n\\echo QJ_KNOWLEDGE_LOCK_READY\nSELECT pg_sleep(0.8);\nCOMMIT;\n")
        process.stdin.close()
        process.stdin = None
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        try:
            deadline = time.monotonic() + 10
            output = ""
            while time.monotonic() < deadline:
                if not selector.select(timeout=0.2):
                    continue
                chunk = os.read(process.stdout.fileno(), 4096).decode()
                if not chunk:
                    break
                output += chunk
                if "QJ_KNOWLEDGE_LOCK_READY" in output:
                    return process
            raise RuntimeError("Knowledge lock was not acquired: " + redact(output))
        finally:
            selector.close()
            if process.poll() is not None and process.returncode:
                _, errors = process.communicate()
                raise RuntimeError(redact(errors))

    def race(first, second, label, rejected=True, must_wait=False):
        process = holder(first)
        try:
            started = time.monotonic()
            result = subprocess.run(sql_command(database), input="\\set VERBOSITY verbose\n"
                                    "SET statement_timeout='8s';\nBEGIN;\n" + second + "\nCOMMIT;\n",
                                    capture_output=True, text=True, timeout=15)
            elapsed = time.monotonic() - started
            output, errors = process.communicate(timeout=15)
            if process.returncode:
                raise RuntimeError(redact(errors or output))
            if rejected:
                if result.returncode == 0 or "23514" not in result.stderr:
                    raise RuntimeError(label + ": expected constraint rejection: " + redact(result.stderr or result.stdout))
            elif result.returncode:
                raise RuntimeError(label + ": " + redact(result.stderr))
            if must_wait and elapsed < 0.3:
                raise RuntimeError(label + ": ancestor update did not wait for selection")
            print("PASS " + label, flush=True)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()

    question = kid(501)
    association = (f"INSERT INTO question_knowledge_links(question_id,point_id,created_by) "
                   f"VALUES('{question}','{kid(112)}','{teacher}');")
    race(f"UPDATE knowledge_nodes SET status='inactive' WHERE id='{kid(12)}';",
         association, "concurrent ancestor deactivation rejects a delayed new selection")
    sql(f"UPDATE knowledge_nodes SET status='active' WHERE id='{kid(12)}';", database, capture=True)
    race(association, f"UPDATE knowledge_nodes SET status='inactive' WHERE id='{kid(12)}';",
         "concurrent selection holds ancestors until commit, then deactivation preserves links",
         rejected=False, must_wait=True)
    if sql(f"SELECT count(*) FROM question_knowledge_links WHERE question_id='{question}' AND point_id='{kid(112)}';", database, capture=True).strip() != "1":
        raise RuntimeError("Deactivation removed a valid pre-existing association")
    sql(f"UPDATE knowledge_nodes SET status='active' WHERE id='{kid(12)}';", database, capture=True)

    setup = "BEGIN;\n"
    for number, count in ((600, 19), (601, 2)):
        setup += f"""
INSERT INTO questions(id,question_type,subject,stem,reference_answer,default_score,created_by)
VALUES('{kid(number)}','essay','科学','[{{"type":"text","text":"虚构关联并发题"}}]','"虚构答案"',5,'{teacher}');
INSERT INTO question_knowledge_links(question_id,point_id,created_by)
SELECT '{kid(number)}',id,'{teacher}' FROM knowledge_nodes
WHERE id BETWEEN '{kid(100)}' AND '{kid(100+count-1)}';
"""
    sql(setup + "COMMIT;", database, capture=True)
    race(f"INSERT INTO question_knowledge_links(question_id,point_id,created_by) VALUES('{kid(600)}','{kid(119)}','{teacher}');",
         f"INSERT INTO question_knowledge_links(question_id,point_id,created_by) VALUES('{kid(600)}','{kid(120)}','{teacher}');",
         "concurrent additions serialize and reject the twenty-first point")
    if sql(f"SELECT count(*) FROM question_knowledge_links WHERE question_id='{kid(600)}';", database, capture=True).strip() != "20":
        raise RuntimeError("Concurrent knowledge additions violated the twenty-point maximum")
    race(f"DELETE FROM question_knowledge_links WHERE question_id='{kid(601)}' AND point_id='{kid(100)}';",
         f"DELETE FROM question_knowledge_links WHERE question_id='{kid(601)}' AND point_id='{kid(101)}';",
         "concurrent removals serialize and preserve the final required point")
    if sql(f"SELECT count(*) FROM question_knowledge_links WHERE question_id='{kid(601)}';", database, capture=True).strip() != "1":
        raise RuntimeError("Concurrent knowledge removals violated the one-point minimum")
