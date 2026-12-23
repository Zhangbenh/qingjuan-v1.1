"""Taught-grade defaults, active task filtering, and paper grade_level."""

from pathlib import Path
from uuid import uuid4

from .paper_support import create_paper, new_item, save_body
from .roster_support import read_ok, request_write
from .task_support import publish_ok
from .test_foundation_api import API, assert_contract, login

ROOT = Path(__file__).resolve().parents[2]


def test_task_list_accepts_active_status_and_teaching_grade_scope(client, records, database):
    login(client)
    paper = create_paper(client, [new_item()], title="开放任务卷")["paper"]
    open_task, _ = publish_ok(client, paper, [records["class_a"]], title="开放中任务")
    closed_paper = create_paper(client, [new_item()], title="已结束任务卷")["paper"]
    closed_task, _ = publish_ok(client, closed_paper, [records["class_a"]], title="已结束任务")
    closed = request_write(client, "POST", f"/teacher/tasks/{closed_task['taskId']}/close", None)
    assert closed.status_code == 200, closed.text

    active = read_ok(client, "/teacher/tasks", "TeacherTaskPage", status="active")
    assert {item["taskId"] for item in active["items"]} == {open_task["taskId"]}
    assert all(item["availability"] == "active" for item in active["items"])

    teaching = read_ok(client, "/teacher/tasks", "TeacherTaskPage", gradeScope="teaching")
    assert {item["taskId"] for item in teaching["items"]} >= {open_task["taskId"], closed_task["taskId"]}

    other_grade = read_ok(client, "/teacher/tasks", "TeacherTaskPage", gradeLevel=6)
    assert other_grade["items"] == []
    assert_contract(client.get(API + "/teacher/tasks", params={"status": "active"}), "TeacherTaskPage")


def test_paper_grade_level_crud_filter_and_ungraded_drafts(client, records, database):
    login(client)
    graded = create_paper(client, title="五年级单元卷")
    assert graded["paper"]["gradeLevel"] is None
    saved = request_write(
        client,
        "PUT",
        f"/teacher/papers/{graded['paper']['id']}",
        save_body(graded["paper"], gradeLevel=5),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["paper"]["gradeLevel"] == 5

    draft = create_paper(client, title="未标注草稿")["paper"]
    listed = read_ok(client, "/teacher/papers", "PaperPage", gradeScope="teaching")
    ids = {item["id"] for item in listed["items"]}
    assert saved.json()["paper"]["id"] in ids
    assert draft["id"] in ids

    only_five = read_ok(client, "/teacher/papers", "PaperPage", gradeLevel=5)
    assert {item["id"] for item in only_five["items"]} == {saved.json()["paper"]["id"]}
    assert draft["id"] not in {item["id"] for item in only_five["items"]}

    copied = request_write(
        client,
        "POST",
        f"/teacher/papers/{saved.json()['paper']['id']}/copy",
        {"expectedUpdatedAt": saved.json()["paper"]["updatedAt"]},
    )
    assert copied.status_code == 201, copied.text
    assert copied.json()["gradeLevel"] == 5


def test_paper_grade_level_migration_backfill_from_tasks_and_title(client, records, database):
    login(client)
    paper = create_paper(client, [new_item()], title="十二年级期末")["paper"]
    publish_ok(client, paper, [records["class_a"]], title="五年级任务")
    with database.connect() as connection:
        connection.execute("ALTER TABLE public.papers DISABLE TRIGGER papers_guard")
        connection.execute("UPDATE public.papers SET grade_level=NULL WHERE id=%s", (paper["id"],))
        connection.execute("ALTER TABLE public.papers ENABLE TRIGGER papers_guard")
        connection.execute(
            "INSERT INTO public.papers(id,title,subject,created_by) VALUES(%s,'初一科学练习','科学',%s)",
            (uuid4(), records["teacher_a"]),
        )
        sql = (ROOT / "database/migrations/015_paper_grade_level.sql").read_text()
        connection.execute(sql)
        task_grade = connection.execute(
            "SELECT grade_level FROM public.papers WHERE id=%s", (paper["id"],)
        ).fetchone()["grade_level"]
        title_grade = connection.execute(
            "SELECT grade_level FROM public.papers WHERE title='初一科学练习'"
        ).fetchone()["grade_level"]
    assert task_grade == 5
    assert title_grade == 7


def test_student_analysis_filters_classes_by_grade_and_teaching_scope(client, records):
    login(client)
    teaching = read_ok(
        client, "/teacher/learning/students", "LearningStudentClassPage", view="classes", gradeScope="teaching"
    )
    assert teaching["classes"]
    assert all(item["gradeLevel"] == 5 for item in teaching["classes"])
    empty = read_ok(
        client, "/teacher/learning/students", "LearningStudentClassPage", view="classes", gradeLevel=8
    )
    assert empty["groups"] == []
    assert empty["classes"] == []


def test_leaderboards_prefer_taught_class_before_first_visible(client, records, database, settings):
    login(client)
    with database.connect() as connection:
        connection.execute(
            """INSERT INTO public.classes(id,name,school_year,grade_level,class_number,managed_by,status)
            VALUES(%s,'更早可见班','2026-2027',4,1,%s,'active')""",
            (uuid4(), records["teacher_b"]),
        )
    body = client.get(API + "/teacher/learning/leaderboards").json()
    assert body["scope"]["classId"] == str(records["class_a"])
    grades = client.get(API + "/teacher/learning/leaderboards", params={"scope": "grade"}).json()
    assert grades["scope"]["gradeLevel"] == 5


def test_regular_teacher_task_list_teaching_scope_uses_own_grades(client, records, database):
    with database.connect() as connection:
        connection.execute("UPDATE public.users SET is_admin=true WHERE id=%s", (records["teacher_empty"],))
        connection.execute("UPDATE public.users SET is_admin=false WHERE id=%s", (records["teacher_a"],))
    login(client)
    paper = create_paper(client, [new_item()], title="普通教师任务卷")["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]], title="普通教师开放任务")
    teaching = read_ok(client, "/teacher/tasks", "TeacherTaskPage", gradeScope="teaching", status="active")
    assert {item["taskId"] for item in teaching["items"]} == {task["taskId"]}
    papers = read_ok(client, "/teacher/papers", "PaperPage", gradeScope="teaching")
    assert paper["id"] in {item["id"] for item in papers["items"]}


def test_admin_without_taught_classes_falls_back_to_visible_leaderboard_class(
    client, records, database
):
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=true WHERE login_name='fixture.teacher.empty'"
        )
    login(client, "fixture.teacher.empty")
    body = client.get(API + "/teacher/learning/leaderboards")
    assert body.status_code == 200, body.text
    assert body.json()["scope"]["classId"] in {str(records["class_a"]), str(records["class_b"]), str(records["class_private"])}
