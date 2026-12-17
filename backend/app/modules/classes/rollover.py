"""One-click school-year rollover and grade-6 graduation.

Source year is the latest school year that still has an active class with a
current student. A later year of empty classes stays available as a reuse
target instead of becoming the source. When several years still have current
students, the latest one is used and named in the preview. No new tables:
the change list lives in admin_audit_log.detail.
"""

import json
from datetime import datetime, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo

from psycopg.errors import UniqueViolation

from ...errors import ApiError
from ..admin_accounts.audit import write_audit
from ..auth.service import timestamp
from .policies import unique_error

ACTION = "class.rollover"
UNDO_ACTION = "class.rollover.undo"
UNDO_LIMIT = timedelta(days=30)
TASK_BLOCK = "新班已有任务，无法一键撤回，请联系管理员用备份恢复"
SHANGHAI = ZoneInfo("Asia/Shanghai")
WINDOW_MESSAGE = "升年级只能在每年 7 月 1 日至 9 月 30 日确认。"
REMINDER_TEXT = "今年还没有升年级，建议尽快处理"
REMINDER_DEADLINE = "9 月 30 日"


def rollover_now():
    """Server clock in Asia/Shanghai. Tests replace this function."""
    return datetime.now(SHANGHAI)


def shanghai_now(moment=None):
    return (moment or rollover_now()).astimezone(SHANGHAI)


def window_contains(now):
    """1 July through 30 September inclusive, on an Asia/Shanghai clock."""
    return (7, 1) <= (now.month, now.day) <= (9, 30)


def calendar_years(now):
    """Source and target years confirm would accept for this Shanghai calendar year.

    Year Y can only confirm (Y-1)-Y into Y-(Y+1). The reminder uses the same pair.
    """
    source = f"{now.year - 1}-{now.year}"
    target = f"{now.year}-{now.year + 1}"
    return source, target


def _canonical_name(grade, class_number):
    return str(grade * 100 + class_number)


def _name_style(name, grade, class_number):
    """plain for 501, ban for 501班. Surrounding whitespace is ignored."""
    stripped = name.strip()
    base = _canonical_name(grade, class_number)
    if stripped == base:
        return "plain"
    if stripped == f"{base}班":
        return "ban"
    return None


def _styled_name(style, grade, class_number):
    base = _canonical_name(grade, class_number)
    return f"{base}班" if style == "ban" else base


def confirm_refusal(source_year, moment=None):
    """None when confirm is allowed. Undo does not use this gate.

    The calendar window is 1 July through 30 September inclusive. The source
    year YYYY-(YYYY+1) is allowed only when the Shanghai calendar year is YYYY+1.
    """
    now = shanghai_now(moment)
    if not window_contains(now):
        return "ROLLOVER_OUTSIDE_WINDOW", WINDOW_MESSAGE
    expected, target = calendar_years(now)
    start = None
    nxt = None
    if source_year and len(source_year) >= 9 and source_year[4] == "-":
        try:
            start = int(source_year[:4])
            nxt = _next_year(source_year)
        except (TypeError, ValueError):
            start = None
            nxt = None
    if start is None or nxt is None or now.year != start + 1:
        message = f"当前是{now.year}年，只能把刚结束的学年 {expected} 升到 {target}。"
        if source_year:
            message += f"来源学年 {source_year} 不符合。"
        else:
            message += "当前没有可确认的来源学年。"
        return "ROLLOVER_YEAR_MISMATCH", message
    return None


def _conflict(code, message):
    raise ApiError(
        code,
        fields=[{"field": "rollover", "code": "rollover", "message": message}],
    )


def _iso(value):
    return None if value is None else timestamp(value)


def _next_year(year):
    start = int(year[:4]) + 1
    if int(year[5:]) != int(year[:4]) + 1:
        return None
    return f"{start}-{start + 1}"


def _digest(payload):
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode()).hexdigest()


def _source_years(conn):
    return conn.execute(
        """
        SELECT c.school_year AS year,
          EXISTS (
            SELECT 1 FROM public.class_members m
            JOIN public.users u ON u.id=m.user_id
            JOIN public.classes c2 ON c2.id=m.class_id
            WHERE c2.school_year=c.school_year AND c2.status='active'
              AND m.left_at IS NULL AND u.role='student'
          ) AS has_students
        FROM public.classes c
        WHERE c.status='active'
        GROUP BY c.school_year
        ORDER BY c.school_year DESC
        """
    ).fetchall()


def _effective_operation(conn, source_year, target_year=None):
    """Latest class.rollover for this source year that has not been undone.

    target_year narrows the match to one source→target pair. Confirm still
    treats any effective rollover of the source year as already applied.
    """
    row = conn.execute(
        """
        SELECT l.id::text AS id
        FROM public.admin_audit_log l
        WHERE l.action=%s AND l.detail->>'sourceYear'=%s
          AND (%s::text IS NULL OR l.detail->>'targetYear'=%s)
          AND NOT EXISTS (
            SELECT 1 FROM public.admin_audit_log u
            WHERE u.action=%s AND u.detail->>'operationId'=l.id::text
          )
        ORDER BY l.created_at DESC, l.id DESC
        LIMIT 1
        """,
        (ACTION, source_year, target_year, target_year, UNDO_ACTION),
    ).fetchone()
    return None if row is None else row["id"]


def _applied_operation(conn, source_year):
    return _effective_operation(conn, source_year)


def reminder_payload(conn):
    """Read-only. Due only inside the confirm window, and only if this summer's pair is not applied."""
    now = shanghai_now()
    source, target = calendar_years(now)
    payload = {
        "reminderDue": False,
        "reason": "outside_window",
        "text": None,
        "sourceYear": source,
        "targetYear": target,
        "deadline": REMINDER_DEADLINE,
    }
    if not window_contains(now):
        return payload
    if _effective_operation(conn, source, target):
        payload["reason"] = "already_done"
        return payload
    payload["reminderDue"] = True
    payload["reason"] = "not_done"
    payload["text"] = REMINDER_TEXT
    return payload


def _load_classes(conn, year):
    return conn.execute(
        """SELECT * FROM public.classes
           WHERE status='active' AND school_year=%s
           ORDER BY grade_level, class_number, id""",
        (year,),
    ).fetchall()


def _load_students(conn, class_ids):
    if not class_ids:
        return []
    return conn.execute(
        """SELECT m.id, m.class_id, m.user_id, m.joined_at, m.left_at,
                  u.status, u.updated_at AS user_updated_at, u.name
           FROM public.class_members m
           JOIN public.users u ON u.id=m.user_id
           WHERE m.class_id=ANY(%s) AND u.role='student'
           ORDER BY m.class_id, m.id""",
        (list(class_ids),),
    ).fetchall()


def _load_year_classes(conn, year):
    return conn.execute(
        "SELECT * FROM public.classes WHERE school_year=%s ORDER BY id",
        (year,),
    ).fetchall()


def _target_memberships(conn, user_ids, year, now):
    if not user_ids:
        return []
    return conn.execute(
        """SELECT m.user_id, m.class_id, m.joined_at, c.grade_level, c.class_number, c.status
           FROM public.class_members m
           JOIN public.classes c ON c.id=m.class_id
           WHERE m.user_id=ANY(%s) AND m.left_at IS NULL AND c.school_year=%s
             AND c.status='active' AND m.joined_at<=%s""",
        (list(user_ids), year, now),
    ).fetchall()


def _lock_rows(conn, class_ids, user_ids, membership_ids):
    if class_ids:
        conn.execute(
            "SELECT id FROM public.classes WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
            (list(class_ids),),
        )
    if user_ids:
        conn.execute(
            "SELECT id FROM public.users WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
            (list(user_ids),),
        )
    if membership_ids:
        conn.execute(
            "SELECT id FROM public.class_members WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
            (list(membership_ids),),
        )


def _empty_plan(note):
    summary = _summary([])
    return {
        "sourceYear": None,
        "targetYear": None,
        "ambiguous": False,
        "yearsWithStudents": [],
        "note": note,
        "appliedOperationId": None,
        "promotions": [],
        "graduations": [],
        "exceptions": [],
        "blockingReasons": [note],
        "moves": [],
        "taskWarnings": [],
        "summary": summary,
        "fingerprint": {},
    }


def _summary(moves, *, created=0, reused=0):
    return {
        "promotedClasses": sum(1 for item in moves if item["kind"] == "promote"),
        "graduatedClasses": sum(1 for item in moves if item["kind"] == "graduate"),
        "createdClasses": created,
        "reusedClasses": reused,
        "archivedClasses": len(moves),
        "movingStudents": sum(
            1 for item in moves for step in item["steps"] if step["op"] == "move"
        ),
        "membershipsEnded": sum(len(item["steps"]) for item in moves),
        "accountsDisabled": sum(
            1 for item in moves for step in item["steps"] if step["op"] == "disable"
        ),
        "skipped": 0,
    }


def build_plan(conn, *, lock=False):
    now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    years = _source_years(conn)
    if not years:
        return _empty_plan("没有在用班级，不能升年级。")
    with_students = [row["year"] for row in years if row["has_students"]]
    source_year = with_students[0] if with_students else years[0]["year"]
    target_year = _next_year(source_year)
    classes = _load_classes(conn, source_year)
    students = _load_students(conn, [row["id"] for row in classes])
    by_class = {}
    for row in students:
        by_class.setdefault(row["class_id"], []).append(row)
    target_rows = _load_year_classes(conn, target_year) if target_year else []
    targets = {(row["grade_level"], row["class_number"]): row for row in target_rows}
    active_user_ids = [
        row["user_id"] for row in students if row["left_at"] is None and row["status"] == "active"
    ]
    occupied = {}
    if target_year:
        for row in _target_memberships(conn, active_user_ids, target_year, now):
            occupied.setdefault(row["user_id"], []).append(row)
    if lock:
        membership_ids = [row["id"] for row in students]
        user_ids = {row["user_id"] for row in students}
        class_ids = {row["id"] for row in classes}
        class_ids.update(row["id"] for row in target_rows)
        _lock_rows(conn, class_ids, user_ids, membership_ids)
        return build_plan(conn, lock=False)

    applied = _applied_operation(conn, source_year)
    exceptions = []
    blocking = []
    moves = []
    if target_year is None:
        blocking.append("来源学年不是连续的两个年份，不能自动加一。")
    if applied:
        blocking.append(f"{source_year} 的升年级已经执行且尚未撤回。")
    ambiguous = len(with_students) > 1
    if ambiguous:
        listed = "、".join(with_students)
        note = (
            f"同时有多个学年存在在籍学生（{listed}）。"
            f"本次按最晚学年 {source_year} 处理，目标学年 {target_year or '无法推算'}。"
            "尚未写入任何数据。"
        )
    elif target_year:
        note = (
            f"本次处理学年 {source_year}，目标学年 {target_year}。"
            "这是仍有在籍学生的最晚学年；更晚且没有在籍学生的班级会作为目标班沿用。"
            "尚未写入任何数据。"
        )
    else:
        note = f"本次处理学年 {source_year}。来源学年不是连续学年。尚未写入任何数据。"

    for classroom in classes:
        grade = classroom["grade_level"]
        number = classroom["class_number"]
        style = _name_style(classroom["name"], grade, number)
        members = by_class.get(classroom["id"], [])
        if style is None or grade > 6:
            expected = _canonical_name(grade, number)
            reason = (
                f"「{classroom['name']}」不匹配{grade}年级{number}班的名称"
                f"（应为{expected}或{expected}班），已跳过。"
                if grade <= 6
                else f"{grade}年级不在一至六年级的升年级规则内，已跳过。"
            )
            exceptions.append(
                {
                    "kind": "odd_class",
                    "classId": str(classroom["id"]),
                    "className": classroom["name"],
                    "studentId": None,
                    "studentName": None,
                    "reason": reason,
                }
            )
            continue
        kind = "promote" if grade <= 5 else "graduate"
        target = None
        if kind == "promote" and target_year:
            target = targets.get((grade + 1, number))
            if target is not None and target["status"] != "active":
                blocking.append(
                    f"目标班 {target_year} {target['name']} 已归档，不能复用，也不能再建同学年同班号。"
                )
        steps = []
        current = [row for row in members if row["left_at"] is None]
        for row in members:
            if row["left_at"] is None:
                continue
            exceptions.append(
                {
                    "kind": "already_left",
                    "classId": str(classroom["id"]),
                    "className": classroom["name"],
                    "studentId": str(row["user_id"]),
                    "studentName": row["name"],
                    "reason": "已经离班，不重复处理。",
                }
            )
        for row in current:
            if row["joined_at"] > now:
                blocking.append(f"{row['name']} 有尚未生效的在班关系，不能安全升年级。")
                continue
            if row["status"] != "active":
                exceptions.append(
                    {
                        "kind": "disabled_student",
                        "classId": str(classroom["id"]),
                        "className": classroom["name"],
                        "studentId": str(row["user_id"]),
                        "studentName": row["name"],
                        "reason": "账号已停用，只结束在班关系，不升入新班，也不再次停用。",
                    }
                )
                steps.append({"op": "end", "membership": row, "userId": row["user_id"]})
                continue
            if kind == "promote":
                places = occupied.get(row["user_id"], [])
                same = [
                    place
                    for place in places
                    if place["grade_level"] == grade + 1 and place["class_number"] == number
                ]
                other = [place for place in places if place not in same]
                if other:
                    blocking.append(f"{row['name']} 在目标学年已有其他班级，不能自动升入。")
                    continue
                if same:
                    exceptions.append(
                        {
                            "kind": "already_in_target",
                            "classId": str(classroom["id"]),
                            "className": classroom["name"],
                            "studentId": str(row["user_id"]),
                            "studentName": row["name"],
                            "reason": "已在目标班，只结束原班关系。",
                        }
                    )
                    steps.append({"op": "end", "membership": row, "userId": row["user_id"]})
                    continue
                steps.append(
                    {
                        "op": "move",
                        "membership": row,
                        "userId": row["user_id"],
                        "targetGrade": grade + 1,
                        "targetNumber": number,
                    }
                )
            else:
                steps.append({"op": "disable", "membership": row, "userId": row["user_id"]})
        moves.append(
            {
                "kind": kind,
                "classroom": classroom,
                "target": target,
                "steps": steps,
                "studentCount": len(current),
                "movingCount": sum(1 for step in steps if step["op"] == "move"),
                "disableCount": sum(1 for step in steps if step["op"] == "disable"),
                "nameStyle": style,
            }
        )

    if not moves and not any(reason.endswith("尚未撤回。") for reason in blocking):
        blocking.append("没有符合规则的班级可以升年级或毕业。")
    created = sum(1 for item in moves if item["kind"] == "promote" and item["target"] is None)
    reused = sum(
        1
        for item in moves
        if item["kind"] == "promote"
        and item["target"] is not None
        and item["target"]["status"] == "active"
    )
    summary = _summary(moves, created=created, reused=reused)
    summary["skipped"] = len(exceptions)
    task_warnings = _open_task_warnings(conn, moves)
    fingerprint = {
        "sourceYear": source_year,
        "targetYear": target_year,
        "applied": applied,
        "classes": [
            {
                "id": str(row["id"]),
                "name": row["name"],
                "grade": row["grade_level"],
                "number": row["class_number"],
                "status": row["status"],
                "updatedAt": _iso(row["updated_at"]),
            }
            for row in classes
        ],
        "memberships": [
            {
                "id": str(row["id"]),
                "classId": str(row["class_id"]),
                "userId": str(row["user_id"]),
                "joinedAt": _iso(row["joined_at"]),
                "leftAt": _iso(row["left_at"]),
                "status": row["status"],
                "userUpdatedAt": _iso(row["user_updated_at"]),
            }
            for row in students
        ],
        "targets": [
            {
                "id": str(row["id"]),
                "name": row["name"],
                "grade": row["grade_level"],
                "number": row["class_number"],
                "status": row["status"],
                "updatedAt": _iso(row["updated_at"]),
            }
            for row in target_rows
        ],
        "actions": [
            {
                "classId": str(item["classroom"]["id"]),
                "kind": item["kind"],
                "targetId": None if item["target"] is None else str(item["target"]["id"]),
                "steps": [
                    {"op": step["op"], "membershipId": str(step["membership"]["id"])}
                    for step in item["steps"]
                ],
            }
            for item in moves
        ],
        "blocking": blocking,
        "taskWarnings": task_warnings,
    }
    return {
        "sourceYear": source_year,
        "targetYear": target_year,
        "ambiguous": ambiguous,
        "yearsWithStudents": with_students,
        "note": note,
        "appliedOperationId": applied,
        "promotions": [item for item in moves if item["kind"] == "promote"],
        "graduations": [item for item in moves if item["kind"] == "graduate"],
        "exceptions": exceptions,
        "blockingReasons": blocking,
        "moves": moves,
        "taskWarnings": task_warnings,
        "summary": summary,
        "fingerprint": fingerprint,
        "now": now,
    }


def preview_payload(plan):
    refusal = confirm_refusal(plan["sourceYear"])

    def promotion(item):
        classroom = item["classroom"]
        target = item["target"]
        grade = classroom["grade_level"] + 1
        number = classroom["class_number"]
        planned = _styled_name(item["nameStyle"], grade, number)
        return {
            "sourceClassId": str(classroom["id"]),
            "sourceName": classroom["name"],
            "sourceGradeLevel": classroom["grade_level"],
            "sourceClassNumber": number,
            "schoolYear": classroom["school_year"],
            "studentCount": item["studentCount"],
            "movingCount": item["movingCount"],
            "targetClassId": None if target is None else str(target["id"]),
            "targetName": planned if target is None else target["name"],
            "targetGradeLevel": grade,
            "targetClassNumber": number,
            "targetYear": plan["targetYear"],
            "targetAction": "create"
            if target is None
            else "reuse"
            if target["status"] == "active"
            else "blocked",
        }

    def graduation(item):
        classroom = item["classroom"]
        return {
            "sourceClassId": str(classroom["id"]),
            "sourceName": classroom["name"],
            "gradeLevel": classroom["grade_level"],
            "classNumber": classroom["class_number"],
            "schoolYear": classroom["school_year"],
            "studentCount": item["studentCount"],
            "disableCount": item["disableCount"],
        }

    return {
        "sourceYear": plan["sourceYear"],
        "targetYear": plan["targetYear"],
        "previewToken": _digest(plan["fingerprint"]),
        "nothingChanged": True,
        "ambiguous": plan["ambiguous"],
        "note": plan["note"],
        "promotions": [promotion(item) for item in plan["promotions"]],
        "graduations": [graduation(item) for item in plan["graduations"]],
        "exceptions": plan["exceptions"],
        "blocking": bool(plan["blockingReasons"]),
        "blockingReasons": plan["blockingReasons"],
        "taskWarnings": plan["taskWarnings"],
        "summary": plan["summary"],
        "confirmAllowed": refusal is None,
        "confirmBlockReason": None if refusal is None else refusal[1],
    }


def _open_task_warnings(conn, moves):
    """Open tasks stay on the original class. Warn, and do not block."""
    class_ids = [item["classroom"]["id"] for item in moves]
    if not class_ids:
        return []
    rows = conn.execute(
        """SELECT ts.class_id, t.id AS task_id, t.title,
                  count(*) FILTER (WHERE ts.status <> 'submitted')::int AS unsubmitted
           FROM public.task_students ts
           JOIN public.tasks t ON t.id=ts.task_id
           WHERE ts.class_id=ANY(%s) AND t.status='open'
           GROUP BY ts.class_id, t.id, t.title
           HAVING count(*) FILTER (WHERE ts.status <> 'submitted') > 0
           ORDER BY t.title, t.id""",
        (class_ids,),
    ).fetchall()
    grouped = {}
    for row in rows:
        grouped.setdefault(row["class_id"], []).append(row)
    warnings = []
    for item in moves:
        tasks = grouped.get(item["classroom"]["id"], [])
        if not tasks:
            continue
        classroom = item["classroom"]
        titles = "、".join(task["title"] for task in tasks)
        count = len(tasks)
        if item["kind"] == "graduate":
            message = (
                f"「{classroom['name']}」还有 {count} 个未结束的任务：{titles}。"
                "这不阻止升年级。毕业后仍在班的学生账号会停用，停用后不能再完成这些任务。"
            )
            kind = "graduate_open_tasks"
        else:
            message = (
                f"「{classroom['name']}」还有 {count} 个未结束的任务：{titles}。"
                "这不阻止升年级。原班归档后，学生账号不变，仍可完成这些任务。"
            )
            kind = "open_tasks"
        warnings.append(
            {
                "classId": str(classroom["id"]),
                "className": classroom["name"],
                "gradeLevel": classroom["grade_level"],
                "kind": kind,
                "openTaskCount": count,
                "message": message,
                "tasks": [
                    {
                        "taskId": str(task["task_id"]),
                        "title": task["title"],
                        "unsubmittedCount": task["unsubmitted"],
                    }
                    for task in tasks
                ],
            }
        )
    return warnings


def _ids(rows, key="id"):
    return [row[key] for row in rows]


def apply_plan(conn, actor, plan):
    """Move memberships only. task_students and answer_records stay on the old class."""
    if plan["blockingReasons"]:
        _conflict("STATE_CONFLICT", plan["blockingReasons"][0])
    now = plan["now"]
    created_rows = []
    target_by_key = {}
    for item in plan["promotions"]:
        if item["target"] is not None:
            target_by_key[(item["target"]["grade_level"], item["target"]["class_number"])] = item[
                "target"
            ]
            continue
        classroom = item["classroom"]
        grade = classroom["grade_level"] + 1
        number = classroom["class_number"]
        name = _styled_name(item["nameStyle"], grade, number)
        created_rows.append((name, plan["targetYear"], grade, number))
    created = []
    if created_rows:
        created = conn.execute(
            """INSERT INTO public.classes(name,school_year,grade_level,class_number,managed_by)
               SELECT x.name,x.school_year,x.grade_level,x.class_number,%s
               FROM unnest(%s::text[],%s::text[],%s::int[],%s::int[])
                 AS x(name,school_year,grade_level,class_number)
               RETURNING *""",
            (
                actor["id"],
                [row[0] for row in created_rows],
                [row[1] for row in created_rows],
                [row[2] for row in created_rows],
                [row[3] for row in created_rows],
            ),
        ).fetchall()
        for row in created:
            target_by_key[(row["grade_level"], row["class_number"])] = row

    end_ids = []
    create_pairs = []
    disable_ids = []
    for item in plan["moves"]:
        for step in item["steps"]:
            end_ids.append(step["membership"]["id"])
            if step["op"] == "move":
                target = target_by_key[(step["targetGrade"], step["targetNumber"])]
                create_pairs.append((target["id"], step["userId"]))
            elif step["op"] == "disable":
                disable_ids.append(step["userId"])
    ended = []
    if end_ids:
        ended = conn.execute(
            """UPDATE public.class_members SET left_at=%s
               WHERE id=ANY(%s) AND left_at IS NULL
               RETURNING id,class_id,user_id,left_at""",
            (now, end_ids),
        ).fetchall()
        if len(ended) != len(end_ids):
            _conflict("UPDATE_CONFLICT", "预览之后在班关系已变化，请重新预览。")
    created_members = []
    if create_pairs:
        created_members = conn.execute(
            """INSERT INTO public.class_members(class_id,user_id,joined_at)
               SELECT x.class_id,x.user_id,%s
               FROM unnest(%s::uuid[],%s::uuid[]) AS x(class_id,user_id)
               RETURNING id,class_id,user_id,joined_at""",
            (now, [pair[0] for pair in create_pairs], [pair[1] for pair in create_pairs]),
        ).fetchall()
    disabled = []
    if disable_ids:
        conn.execute(
            "SELECT id FROM auth.sessions WHERE user_id=ANY(%s) ORDER BY id FOR UPDATE",
            (disable_ids,),
        )
        conn.execute(
            """UPDATE auth.sessions SET revoked_at=%s,revoked_reason='disabled'
               WHERE user_id=ANY(%s) AND revoked_at IS NULL""",
            (now, disable_ids),
        )
        disabled = conn.execute(
            """UPDATE public.users SET status='disabled'
               WHERE id=ANY(%s) AND role='student' AND status='active'
               RETURNING id""",
            (disable_ids,),
        ).fetchall()
        if len(disabled) != len(set(disable_ids)):
            _conflict("UPDATE_CONFLICT", "预览之后学生状态已变化，请重新预览。")
    archive_ids = [item["classroom"]["id"] for item in plan["moves"]]
    archived = []
    if archive_ids:
        archived = conn.execute(
            """UPDATE public.classes SET status='archived'
               WHERE id=ANY(%s) AND status='active'
               RETURNING id,name,school_year,grade_level,class_number""",
            (archive_ids,),
        ).fetchall()
        if len(archived) != len(archive_ids):
            _conflict("UPDATE_CONFLICT", "预览之后班级状态已变化，请重新预览。")

    affected_class_ids = [row["id"] for row in created]
    affected_class_ids.extend(
        item["target"]["id"] for item in plan["promotions"] if item["target"] is not None
    )
    affected_class_ids.extend(row["id"] for row in archived)
    member_sets = _active_member_sets(conn, affected_class_ids)
    touched_users = [row["user_id"] for row in ended]
    statuses = _statuses(conn, touched_users)
    detail = {
        "sourceYear": plan["sourceYear"],
        "targetYear": plan["targetYear"],
        "executedAt": _iso(now),
        "summary": plan["summary"],
        "createdClasses": [
            {
                "id": str(row["id"]),
                "name": row["name"],
                "schoolYear": row["school_year"],
                "gradeLevel": row["grade_level"],
                "classNumber": row["class_number"],
                "managedBy": str(row["managed_by"]),
            }
            for row in created
        ],
        "reusedClasses": [
            {
                "id": str(item["target"]["id"]),
                "name": item["target"]["name"],
                "schoolYear": item["target"]["school_year"],
                "gradeLevel": item["target"]["grade_level"],
                "classNumber": item["target"]["class_number"],
            }
            for item in plan["promotions"]
            if item["target"] is not None
        ],
        "archivedClasses": [
            {
                "id": str(row["id"]),
                "priorStatus": "active",
                "name": row["name"],
                "schoolYear": row["school_year"],
                "gradeLevel": row["grade_level"],
                "classNumber": row["class_number"],
            }
            for row in archived
        ],
        "membershipsEnded": [
            {
                "id": str(row["id"]),
                "classId": str(row["class_id"]),
                "userId": str(row["user_id"]),
                "priorLeftAt": None,
                "endedAt": _iso(row["left_at"]),
            }
            for row in ended
        ],
        "membershipsCreated": [
            {
                "id": str(row["id"]),
                "classId": str(row["class_id"]),
                "userId": str(row["user_id"]),
                "joinedAt": _iso(row["joined_at"]),
            }
            for row in created_members
        ],
        "accountsDisabled": [{"id": str(row["id"]), "priorStatus": "active"} for row in disabled],
        "classMembersAfter": [
            {"classId": class_id, "membershipIds": sorted(member_ids)}
            for class_id, member_ids in sorted(member_sets.items())
        ],
        "studentStatusAfter": [
            {"id": user_id, "status": status} for user_id, status in sorted(statuses.items())
        ],
        "skipped": plan["exceptions"],
    }
    operation_id = write_audit(conn, actor["id"], ACTION, "rollover", None, detail)
    return {
        "operationId": str(operation_id),
        "sourceYear": plan["sourceYear"],
        "targetYear": plan["targetYear"],
        "summary": plan["summary"],
        "nothingChanged": False,
    }


def _active_member_sets(conn, class_ids):
    sets = {str(class_id): [] for class_id in class_ids}
    if not class_ids:
        return sets
    rows = conn.execute(
        """SELECT id,class_id FROM public.class_members
           WHERE class_id=ANY(%s) AND left_at IS NULL ORDER BY id""",
        (list(class_ids),),
    ).fetchall()
    for row in rows:
        sets.setdefault(str(row["class_id"]), []).append(str(row["id"]))
    return sets


def _statuses(conn, user_ids):
    if not user_ids:
        return {}
    rows = conn.execute(
        "SELECT id,status FROM public.users WHERE id=ANY(%s)",
        (list(set(user_ids)),),
    ).fetchall()
    return {str(row["id"]): row["status"] for row in rows}


def _detail_classes(detail, key):
    return detail.get(key) or []


def undo_block_reason(conn, row, *, undone_ids):
    operation_id = str(row["id"])
    if operation_id in undone_ids:
        return "已经撤回。"
    created_at = row["created_at"]
    now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    if created_at + UNDO_LIMIT < now:
        return "已超过30天，无法一键撤回。"
    detail = row["detail"] or {}
    if not isinstance(detail, dict) or "membershipsCreated" not in detail:
        return "记录不完整，无法一键撤回。"
    target_ids = [item["id"] for item in _detail_classes(detail, "createdClasses")]
    target_ids.extend(item["id"] for item in _detail_classes(detail, "reusedClasses"))
    if target_ids and _targets_received_work(conn, target_ids, detail.get("executedAt")):
        return TASK_BLOCK
    reason = _state_changed(conn, detail)
    if reason:
        return reason
    return None


def _targets_received_work(conn, class_ids, executed_at):
    if not executed_at:
        return True
    row = conn.execute(
        """SELECT EXISTS (
             SELECT 1 FROM public.task_students ts
             WHERE ts.class_id=ANY(%s::uuid[]) AND ts.created_at>=%s::timestamptz
           ) OR EXISTS (
             SELECT 1 FROM public.answer_records a
             JOIN public.task_students ts ON ts.id=a.task_student_id
             WHERE ts.class_id=ANY(%s::uuid[])
               AND (a.created_at>=%s::timestamptz OR a.updated_at>=%s::timestamptz)
           ) AS blocked""",
        (class_ids, executed_at, class_ids, executed_at, executed_at),
    ).fetchone()
    return row["blocked"]


def _state_changed(conn, detail):
    created_ids = [item["id"] for item in _detail_classes(detail, "createdClasses")]
    reused = _detail_classes(detail, "reusedClasses")
    archived = _detail_classes(detail, "archivedClasses")
    wanted = {
        item["classId"]: set(item["membershipIds"]) for item in detail.get("classMembersAfter", [])
    }
    live_sets = _active_member_sets(
        conn, created_ids + [item["id"] for item in reused] + [item["id"] for item in archived]
    )
    for class_id, expected in wanted.items():
        if set(live_sets.get(class_id, [])) != expected:
            return "升年级之后又有名单或班级变更，无法一键撤回。"
    watched = created_ids + [item["id"] for item in reused]
    if watched:
        rows = conn.execute(
            "SELECT * FROM public.classes WHERE id=ANY(%s::uuid[])",
            (watched,),
        ).fetchall()
        found = {str(row["id"]): row for row in rows}
        for item in _detail_classes(detail, "createdClasses") + reused:
            row = found.get(item["id"])
            if row is None or row["status"] != "active" or row["name"] != item["name"]:
                return "升年级之后又有名单或班级变更，无法一键撤回。"
            if (
                row["school_year"] != item["schoolYear"]
                or row["grade_level"] != item["gradeLevel"]
                or row["class_number"] != item["classNumber"]
            ):
                return "升年级之后又有名单或班级变更，无法一键撤回。"
    if archived:
        rows = conn.execute(
            "SELECT id,status,name FROM public.classes WHERE id=ANY(%s::uuid[])",
            ([item["id"] for item in archived],),
        ).fetchall()
        found = {str(row["id"]): row for row in rows}
        for item in archived:
            row = found.get(item["id"])
            if row is None or row["status"] != "archived" or row["name"] != item["name"]:
                return "升年级之后又有名单或班级变更，无法一键撤回。"
    ended = detail.get("membershipsEnded") or []
    if ended:
        rows = conn.execute(
            "SELECT id,left_at FROM public.class_members WHERE id=ANY(%s::uuid[])",
            ([item["id"] for item in ended],),
        ).fetchall()
        found = {str(row["id"]): row for row in rows}
        for item in ended:
            row = found.get(item["id"])
            if row is None or _iso(row["left_at"]) != item["endedAt"]:
                return "升年级之后又有名单或班级变更，无法一键撤回。"
    created_members = detail.get("membershipsCreated") or []
    if created_members:
        rows = conn.execute(
            "SELECT id,left_at,joined_at,class_id,user_id FROM public.class_members WHERE id=ANY(%s::uuid[])",
            ([item["id"] for item in created_members],),
        ).fetchall()
        found = {str(row["id"]): row for row in rows}
        for item in created_members:
            row = found.get(item["id"])
            if (
                row is None
                or row["left_at"] is not None
                or _iso(row["joined_at"]) != item["joinedAt"]
                or str(row["class_id"]) != item["classId"]
                or str(row["user_id"]) != item["userId"]
            ):
                return "升年级之后又有名单或班级变更，无法一键撤回。"
    expected_status = {item["id"]: item["status"] for item in detail.get("studentStatusAfter", [])}
    if expected_status:
        live = _statuses(conn, list(expected_status))
        if live != expected_status:
            return "升年级之后又有名单或班级变更，无法一键撤回。"
    return None


def restore_plan(conn, actor, row):
    detail = row["detail"]
    created_members = detail.get("membershipsCreated") or []
    if created_members:
        conn.execute(
            "DELETE FROM public.class_members WHERE id=ANY(%s::uuid[])",
            ([item["id"] for item in created_members],),
        )
    ended = detail.get("membershipsEnded") or []
    if ended:
        restored = conn.execute(
            """UPDATE public.class_members SET left_at=NULL
               WHERE id=ANY(%s::uuid[]) AND left_at IS NOT NULL
               RETURNING id""",
            ([item["id"] for item in ended],),
        ).fetchall()
        if len(restored) != len(ended):
            _conflict("STATE_CONFLICT", "升年级之后又有名单或班级变更，无法一键撤回。")
    disabled = detail.get("accountsDisabled") or []
    if disabled:
        enabled = conn.execute(
            """UPDATE public.users SET status='active'
               WHERE id=ANY(%s::uuid[]) AND role='student' AND status='disabled'
               RETURNING id""",
            ([item["id"] for item in disabled],),
        ).fetchall()
        if len(enabled) != len(disabled):
            _conflict("STATE_CONFLICT", "升年级之后又有名单或班级变更，无法一键撤回。")
    archived = detail.get("archivedClasses") or []
    if archived:
        conn.execute(
            """UPDATE public.classes SET status='active'
               WHERE id=ANY(%s::uuid[]) AND status='archived'""",
            ([item["id"] for item in archived],),
        )
    created = detail.get("createdClasses") or []
    if created:
        conn.execute(
            "DELETE FROM public.classes WHERE id=ANY(%s::uuid[])",
            ([item["id"] for item in created],),
        )
    undo_id = write_audit(
        conn,
        actor["id"],
        UNDO_ACTION,
        "rollover",
        row["id"],
        {
            "operationId": str(row["id"]),
            "sourceYear": detail.get("sourceYear"),
            "targetYear": detail.get("targetYear"),
            "summary": detail.get("summary") or {},
        },
    )
    return {
        "operationId": str(row["id"]),
        "undoOperationId": str(undo_id),
        "sourceYear": detail.get("sourceYear"),
        "targetYear": detail.get("targetYear"),
        "summary": detail.get("summary") or {},
    }


def _operation_item(conn, row, undone_ids):
    detail = row["detail"] or {}
    reason = undo_block_reason(conn, row, undone_ids=undone_ids)
    return {
        "id": str(row["id"]),
        "createdAt": _iso(row["created_at"]),
        "actorId": str(row["actor_id"]),
        "actorName": row["actor_name"],
        "sourceYear": detail.get("sourceYear"),
        "targetYear": detail.get("targetYear"),
        "summary": detail.get("summary") or {},
        "status": "undone" if str(row["id"]) in undone_ids else "applied",
        "undo": {"allowed": reason is None, "reason": reason},
    }


class RolloverService:
    def __init__(self, auth):
        self.auth = auth

    def reminder(self, raw):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, _, _):
            return reminder_payload(conn)

    def preview(self, raw, csrf=None, *, write=False):
        kwargs = {"teacher": True, "admin": True}
        if write:
            kwargs.update(csrf=csrf, check_write=True)
        with self.auth.authorized(raw, **kwargs) as (conn, _, _):
            return preview_payload(build_plan(conn))

    def confirm(self, raw, csrf, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, actor, _):
                conn.execute("SET LOCAL statement_timeout = '30s'")
                plan = build_plan(conn, lock=True)
                refusal = confirm_refusal(plan["sourceYear"])
                if refusal:
                    _conflict(*refusal)
                if _digest(plan["fingerprint"]) != model.previewToken:
                    _conflict("UPDATE_CONFLICT", "预览之后数据已变化，请重新预览。")
                return apply_plan(conn, actor, plan)
        except UniqueViolation as error:
            raise unique_error(error) from None

    def operations(self, raw, filters):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, _, _):
            total = conn.execute(
                "SELECT count(*) AS total FROM public.admin_audit_log WHERE action=%s",
                (ACTION,),
            ).fetchone()["total"]
            offset = min((filters.page - 1) * filters.pageSize, 2**63 - 1)
            rows = conn.execute(
                """SELECT l.*, u.name AS actor_name
                   FROM public.admin_audit_log l
                   JOIN public.users u ON u.id=l.actor_id
                   WHERE l.action=%s
                   ORDER BY l.created_at DESC, l.id DESC
                   LIMIT %s OFFSET %s""",
                (ACTION, filters.pageSize, offset),
            ).fetchall()
            undone = {
                row["operation_id"]
                for row in conn.execute(
                    """SELECT detail->>'operationId' AS operation_id
                       FROM public.admin_audit_log WHERE action=%s""",
                    (UNDO_ACTION,),
                ).fetchall()
                if row["operation_id"]
            }
            return {
                "items": [_operation_item(conn, row, undone) for row in rows],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def undo(self, raw, csrf, operation_id):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, actor, _):
                conn.execute("SET LOCAL statement_timeout = '30s'")
                row = conn.execute(
                    """SELECT l.*, u.name AS actor_name
                       FROM public.admin_audit_log l
                       JOIN public.users u ON u.id=l.actor_id
                       WHERE l.id=%s AND l.action=%s""",
                    (operation_id, ACTION),
                ).fetchone()
                if row is None:
                    raise ApiError("RESOURCE_NOT_FOUND")
                undone = {
                    item["operation_id"]
                    for item in conn.execute(
                        """SELECT detail->>'operationId' AS operation_id
                           FROM public.admin_audit_log WHERE action=%s""",
                        (UNDO_ACTION,),
                    ).fetchall()
                    if item["operation_id"]
                }
                reason = undo_block_reason(conn, row, undone_ids=undone)
                if reason:
                    _conflict("STATE_CONFLICT", reason)
                detail = row["detail"]
                class_ids = [
                    item["id"]
                    for key in ("createdClasses", "reusedClasses", "archivedClasses")
                    for item in _detail_classes(detail, key)
                ]
                member_ids = [
                    item["id"]
                    for key in ("membershipsCreated", "membershipsEnded")
                    for item in (detail.get(key) or [])
                ]
                user_ids = [item["userId"] for item in (detail.get("membershipsEnded") or [])]
                user_ids.extend(item["id"] for item in (detail.get("accountsDisabled") or []))
                _lock_rows(conn, class_ids, user_ids, member_ids)
                reason = undo_block_reason(conn, row, undone_ids=undone)
                if reason:
                    _conflict("STATE_CONFLICT", reason)
                return restore_plan(conn, actor, row)
        except UniqueViolation as error:
            raise unique_error(error) from None
