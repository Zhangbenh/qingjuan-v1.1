"""Leaderboards count only graded whole-class work and keep student decline and lagging private."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.leaderboards.stats import (
    competition_ranks,
    lagging_board,
    recent_delta,
    recent_window,
)

from .paper_support import create_paper, new_item
from .support import ORIGIN
from .task_support import add_students, publish_ok, seed_recipient_answers
from .test_foundation_api import API, assert_error, login
from .test_student_tasks import student_client

TEACHER = "/teacher/learning/leaderboards"
STUDENT = "/student/leaderboards"


@pytest.fixture(autouse=True)
def teacher_a_reads_as_an_ordinary_teacher(database, records):
    with database.connect() as connection:
        connection.execute("UPDATE public.users SET is_admin=true WHERE id=%s", (records["teacher_empty"],))
        connection.execute("UPDATE public.users SET is_admin=false WHERE id=%s", (records["teacher_a"],))


def read_teacher(client, **params):
    response = client.get(API + TEACHER, params={"classId": params.pop("classId"), **params} if "classId" in params else params)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def publish_class_task(client, database, records, title, scores, *, subject="科学", student_ids=None):
    paper = create_paper(client, [new_item(score=10, subject=subject)], title=title, subject=subject)["paper"]
    extra = {}
    if student_ids is not None:
        extra["studentIds"] = [str(value) for value in student_ids]
    task, _ = publish_ok(client, paper, [records["class_a"]], title=title, **extra)
    seed_recipient_answers(database, task, paper, submitted_scores=scores)
    return task, paper


def names(board):
    return [row["studentName"] for row in board]


def test_recent_delta_formulas_and_window():
    assert recent_delta([50, 70, 90]) == 30
    assert recent_delta([40, 80]) == 40
    assert recent_delta([90]) is None
    rows = [
        {"publishedAt": "2026-01-01T00:00:00Z", "taskId": "a"},
        {"publishedAt": "2026-01-02T00:00:00Z", "taskId": "b"},
        {"publishedAt": "2026-01-03T00:00:00Z", "taskId": "c"},
        {"publishedAt": "2026-01-04T00:00:00Z", "taskId": "d"},
    ]
    assert [row["taskId"] for row in recent_window(rows)] == ["b", "c", "d"]
    ranked = competition_ranks(
        [{"avgScoreRate": 90}, {"avgScoreRate": 80}, {"avgScoreRate": 80}, {"avgScoreRate": 70}],
        "avgScoreRate",
    )
    assert [row["rank"] for row in ranked] == [1, 2, 2, 4]


def test_three_and_two_task_boards_exclude_short_histories(client, records, database):
    login(client)
    first, second, third, once = add_students(database, records["class_a"], count=4, prefix="榜单")
    publish_class_task(client, database, records, "第一次", {first: [5], second: [8], third: [9], once: [7]})
    publish_class_task(client, database, records, "第二次", {first: [7], second: [6], third: [9]})
    publish_class_task(client, database, records, "第三次", {first: [9], second: [4], third: [9]})

    body = read_teacher(client, classId=records["class_a"], days="all")
    excellence = {row["studentName"]: row for row in body["excellence"]}
    assert excellence["榜单1"]["avgScoreRate"] == 70
    assert excellence["榜单1"]["delta"] is None
    assert excellence["榜单4"]["avgScoreRate"] == 70
    assert excellence["榜单4"]["gradedCount"] == 1
    progress = {row["studentName"]: row for row in body["progress"]}
    decline = {row["studentName"]: row for row in body["decline"]}
    assert progress["榜单1"]["delta"] == 30
    assert progress["榜单1"]["previousAvgScoreRate"] == 60
    assert "榜单4" not in progress and "榜单4" not in decline
    assert decline["榜单2"]["delta"] == -30
    assert decline["榜单2"]["latestScoreRate"] == 40
    assert "榜单3" not in progress and "榜单3" not in decline
    lagging = {row["studentName"]: row for row in body["lagging"]}
    assert lagging["榜单2"]["avgScoreRate"] == 60
    assert lagging["榜单4"]["avgScoreRate"] == 70
    assert lagging["榜单4"]["gradedCount"] == 1
    assert lagging["榜单1"]["avgScoreRate"] == 70
    assert [row["studentName"] for row in body["lagging"] if row["studentName"].startswith("榜单")] == [
        "榜单2",
        "榜单4",
        "榜单1",
        "榜单3",
    ]
    assert body["rule"].startswith("仅统计发给全班的已阅任务")


def test_specified_students_and_ungraded_work_are_excluded(client, records, database):
    login(client)
    graded, pending, _missing = add_students(database, records["class_a"], count=3, prefix="口径")
    publish_class_task(
        client,
        database,
        records,
        "整班已阅",
        {graded: [8], pending: [None]},
    )
    publish_class_task(
        client,
        database,
        records,
        "指定补测",
        {graded: [10]},
        student_ids=[graded],
    )
    body = read_teacher(client, classId=records["class_a"], days="all")
    found = {row["studentName"]: row for row in body["excellence"]}
    assert found["口径1"]["avgScoreRate"] == 80
    assert found["口径1"]["gradedCount"] == 1
    assert "口径2" not in found
    assert "口径3" not in found
    assert all(row["studentName"] != "口径1" or row["recentScores"][0]["title"] == "整班已阅" for row in body["excellence"])
    lagging = {row["studentName"]: row for row in body["lagging"]}
    assert lagging["口径1"]["avgScoreRate"] == 80
    assert lagging["口径1"]["gradedCount"] == 1
    assert "口径2" not in lagging
    assert "口径3" not in lagging
    assert all(row["studentName"] != "口径1" or row["recentScores"][0]["title"] == "整班已阅" for row in body["lagging"])


def test_competition_ties_share_rank(client, records, database):
    login(client)
    first, second, third = add_students(database, records["class_a"], count=3, prefix="并列")
    publish_class_task(client, database, records, "并列卷", {first: [9], second: [9], third: [6]})
    body = read_teacher(client, classId=records["class_a"], days="all")
    ranks = {row["studentName"]: row["rank"] for row in body["excellence"] if row["studentName"].startswith("并列")}
    assert ranks["并列1"] == ranks["并列2"] == 1
    assert ranks["并列3"] == 3


def test_student_privacy_and_own_class_scope(client, records, database, settings):
    login(client)
    peer, faller = add_students(database, records["class_a"], count=2, prefix="同伴")
    outsider = add_students(database, records["class_b"], prefix="外班")[0]
    publish_class_task(client, database, records, "班内一", {records["student"]: [5], peer: [9], faller: [9]})
    publish_class_task(client, database, records, "班内二", {records["student"]: [4], peer: [9], faller: [5]})
    paper = create_paper(client, [new_item(score=10)], title="二班卷")["paper"]
    task, _ = publish_ok(client, paper, [records["class_b"]], title="二班卷")
    seed_recipient_answers(database, task, paper, submitted_scores={outsider: [10], records["student_b"]: [10]})

    with student_client(settings) as student:
        body = student.get(API + STUDENT, params={"days": "all"}).json()
        assert student.get(API + STUDENT, params={"days": "all"}).status_code == 200
        assert "decline" not in body
        assert "lagging" not in body
        assert body["className"] == "验证一班"
        assert all("studentNo" not in row and "classId" not in row for row in body["excellence"] + body["progress"])
        assert all(row["studentName"] != "外班1" for row in body["excellence"])
        assert body["mySummary"]["delta"] == -10
        assert body["mySummary"]["gentleReminder"]["message"]
        assert body["mySummary"]["excellenceRank"] is not None
        peer_row = next(row for row in body["excellence"] if row["studentName"] == "同伴1")
        assert peer_row["isSelf"] is False
        self_row = next(row for row in body["excellence"] if row["isSelf"])
        assert self_row["studentName"] == "验证学生"
        assert "decline" not in body
        assert "lagging" not in body
        assert all("decline" not in row and "lagging" not in row for row in body["excellence"] + body["progress"])
        assert_error(student.get(API + TEACHER), 403, "FORBIDDEN")
        assert_error(student.get(API + STUDENT, params={"classId": str(records["class_b"])}), 422, "VALIDATION_ERROR")

    with student_client(settings, name="fixture.student.b") as other:
        other_body = other.get(API + STUDENT, params={"days": "all"}).json()
        assert other_body["className"] == "验证二班"
        assert all(row["studentName"] != "验证学生" for row in other_body["excellence"])
        assert other_body["mySummary"]["gentleReminder"] is None


def test_student_default_limit_is_five_and_teacher_stays_ten(client, records, database, settings):
    login(client)
    extras = add_students(database, records["class_a"], count=11, prefix="限额")
    publish_class_task(
        client,
        database,
        records,
        "限额一",
        {student_id: [4 + index % 6] for index, student_id in enumerate(extras)},
    )
    publish_class_task(
        client,
        database,
        records,
        "限额二",
        {student_id: [5 + (index % 5)] for index, student_id in enumerate(extras)},
    )
    teacher = read_teacher(client, classId=records["class_a"], days="all")
    assert teacher["scope"]["limit"] == 10
    assert len(teacher["excellence"]) == 10
    assert len(teacher["lagging"]) == 10
    with student_client(settings) as student:
        defaulted = student.get(API + STUDENT, params={"days": "all"})
        assert defaulted.status_code == 200, defaulted.text
        body = defaulted.json()
        assert len(body["excellence"]) == 5
        explicit = student.get(API + STUDENT, params={"days": "all", "limit": "5"}).json()
        assert len(explicit["excellence"]) == 5
        wider = student.get(API + STUDENT, params={"days": "all", "limit": "10"}).json()
        assert len(wider["excellence"]) == 10
        assert_error(student.get(API + STUDENT, params={"limit": "11"}), 422, "VALIDATION_ERROR")


def test_role_prefix_and_teacher_scope_permissions(client, records, database, settings):
    assert_error(client.get(API + TEACHER), 401, "SESSION_REQUIRED")
    login(client)
    assert_error(client.get(API + TEACHER, params={"extra": "1"}), 422, "VALIDATION_ERROR")
    assert_error(client.get(API + TEACHER, params={"classId": str(uuid4())}), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.get(API + TEACHER, params={"classId": str(records["class_private"])}), 404, "RESOURCE_NOT_FOUND")
    own = read_teacher(client, classId=records["class_a"], scope="class")
    assert own["scope"]["classId"] == str(records["class_a"])
    grade = read_teacher(client, scope="grade", gradeLevel=5, days=90)
    assert grade["scope"]["scope"] == "grade"
    assert "decline" in grade
    assert "lagging" in grade
    with TestClient(create_app(settings), base_url=ORIGIN) as teacher_b:
        login(teacher_b, "fixture.teacher.b")
        assert_error(
            teacher_b.get(API + TEACHER, params={"classId": str(records["class_a"])}),
            404,
            "RESOURCE_NOT_FOUND",
        )
        visible = teacher_b.get(API + TEACHER, params={"classId": str(records["class_b"]), "days": "all"})
        assert visible.status_code == 200
    with student_client(settings) as student:
        assert_error(student.get(API + TEACHER), 403, "FORBIDDEN")
        assert_error(client.get(API + STUDENT), 403, "FORBIDDEN")


def _metric_row(student_id, name, avg, latest, graded, student_no=""):
    return {
        "studentId": student_id,
        "studentName": name,
        "studentNo": student_no,
        "classId": "class",
        "className": "一班",
        "avgScoreRate": avg,
        "latestScoreRate": latest,
        "previousAvgScoreRate": None,
        "delta": None,
        "gradedCount": graded,
        "recentScores": [],
    }


def test_lagging_board_sorts_ascending_and_breaks_ties():
    ranked = lagging_board(
        [
            _metric_row("s-high", "高分", 90, 90, 3, "04"),
            _metric_row("s-low-latest", "低近次", 70, 50, 2, "02"),
            _metric_row("s-more-graded", "多次已阅", 70, 80, 3, "03"),
            _metric_row("s-few-graded", "一次已阅", 70, 80, 1, "01"),
            _metric_row("s-none", "未阅", None, None, 0, "00"),
        ],
        10,
    )
    assert [row["studentName"] for row in ranked] == ["低近次", "多次已阅", "一次已阅", "高分"]
    assert [row["rank"] for row in ranked] == [1, 1, 1, 4]
    assert all(row["studentName"] != "未阅" for row in ranked)


def test_lagging_ascending_sort_ties_and_competition_ranks(client, records, database):
    login(client)
    lowest, tied_a, tied_b, highest = add_students(database, records["class_a"], count=4, prefix="后进")
    publish_class_task(
        client,
        database,
        records,
        "后进卷",
        {lowest: [5], tied_a: [6], tied_b: [6], highest: [9]},
    )
    body = read_teacher(client, classId=records["class_a"], days="all")
    lagging = [row for row in body["lagging"] if row["studentName"].startswith("后进")]
    assert lagging[0]["studentName"] == "后进1"
    assert {row["studentName"] for row in lagging[1:3]} == {"后进2", "后进3"}
    assert lagging[3]["studentName"] == "后进4"
    assert [row["avgScoreRate"] for row in lagging] == [50, 60, 60, 90]
    ranks = {row["studentName"]: row["rank"] for row in lagging}
    assert ranks["后进1"] == 1
    assert ranks["后进2"] == ranks["后进3"] == 2
    assert ranks["后进4"] == 4
    sample = lagging[0]
    assert sample["latestScoreRate"] == 50
    assert sample["gradedCount"] == 1
    assert sample["delta"] is None
    assert sample["previousAvgScoreRate"] is None
    assert sample["recentScores"][0]["title"] == "后进卷"
    assert "studentNo" in sample and "classId" in sample and "className" in sample


def test_lagging_tie_breakers_prefer_lower_latest_then_higher_graded_count(client, records, database):
    login(client)
    lower_latest, more_graded, fewer_graded = add_students(database, records["class_a"], count=3, prefix="后进平")
    publish_class_task(client, database, records, "平局一", {lower_latest: [9], more_graded: [7], fewer_graded: [7]})
    publish_class_task(client, database, records, "平局二", {lower_latest: [7], more_graded: [7]})
    publish_class_task(client, database, records, "平局三", {lower_latest: [5], more_graded: [7]})
    body = read_teacher(client, classId=records["class_a"], days="all")
    lagging = [row for row in body["lagging"] if row["studentName"].startswith("后进平")]
    assert [row["studentName"] for row in lagging] == ["后进平1", "后进平2", "后进平3"]
    assert all(row["avgScoreRate"] == 70 for row in lagging)
    assert lagging[0]["latestScoreRate"] == 50
    assert lagging[1]["latestScoreRate"] == 70 and lagging[1]["gradedCount"] == 3
    assert lagging[2]["latestScoreRate"] == 70 and lagging[2]["gradedCount"] == 1
    assert [row["rank"] for row in lagging] == [1, 1, 1]
