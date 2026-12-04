"""Specified-student publication stays inside disposable verification databases."""

from __future__ import annotations

import pytest

from .paper_support import create_paper, new_item
from .question_support import question_payload, uploaded_image
from .roster_support import create_class, read_ok, request_write, snapshot_rows
from .task_support import add_students, publication_rows, publish_body, publish_ok, teach
from .test_foundation_api import API, assert_error, bootstrap, headers, login
from .test_student_tasks import path, start, student_client


def task_rows(database):
    return snapshot_rows(database, "SELECT id, recipient_mode FROM public.tasks ORDER BY id")


def recipients(database, task_id):
    return snapshot_rows(
        database,
        "SELECT student_id, student_name_snapshot, student_number_snapshot, class_id "
        "FROM public.task_students WHERE task_id=%s ORDER BY student_number_snapshot",
        (task_id,),
    )


def test_whole_class_publish_still_freezes_only_eligible_students_and_replays(
    client, database, records
):
    login(client)
    future = add_students(database, records["class_a"], count=2, prefix="整班排除")
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE user_id=ANY(%s) AND left_at IS NULL",
            (future,),
        )
        connection.execute(
            "INSERT INTO public.class_members(class_id,user_id,joined_at) VALUES(%s,%s,clock_timestamp()+interval '1 day')",
            (records["class_a"], future[1]),
        )
    paper = create_paper(client, [new_item()])["paper"]
    task, body = publish_ok(client, paper, [records["class_a"]])
    assert task["progress"]["expected"] == 1
    assert {row["classId"]: row["expected"] for row in task["classes"]} == {
        str(records["class_a"]): 1
    }
    rows = recipients(database, task["taskId"])
    assert [row["student_id"] for row in rows] == [records["student"]]
    assert rows[0]["student_number_snapshot"] == "FIXTURE-001"
    assert [(str(row["id"]), row["recipient_mode"]) for row in task_rows(database)] == [
        (task["taskId"], "class")
    ]
    assert snapshot_rows(database, "SELECT id FROM public.answer_records") == []
    before = publication_rows(database)
    replay = request_write(client, "POST", "/teacher/tasks", body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    specified = {
        **body,
        "studentIds": [str(records["student"])],
        "studentClasses": [
            {"studentId": str(records["student"]), "classId": str(records["class_a"])}
        ],
    }
    assert_error(
        request_write(client, "POST", "/teacher/tasks", specified), 409, "PUBLISH_REQUEST_CONFLICT"
    )
    assert publication_rows(database) == before


def test_one_student_in_the_same_class_is_the_only_recipient(client, database, records, settings):
    login(client)
    extra = add_students(database, records["class_a"], count=1, prefix="未选同学")[0]
    image = uploaded_image(client)
    content = question_payload("essay")["content"]
    content["stem"].append({"type": "image", "mediaId": image["mediaId"]})
    paper = create_paper(client, [new_item(order=1, score=5, content=content)])["paper"]
    task, body = publish_ok(
        client,
        paper,
        [records["class_a"]],
        studentIds=[str(records["student"]), str(records["student"])],
    )
    rows = recipients(database, task["taskId"])
    assert len(rows) == 1
    assert rows[0]["student_id"] == records["student"]
    assert rows[0]["student_name_snapshot"] == "验证学生"
    assert rows[0]["student_number_snapshot"] == "FIXTURE-001"
    assert rows[0]["class_id"] == records["class_a"]
    assert task["progress"]["expected"] == 1
    assert task["classes"][0]["expected"] == 1
    assert [(str(row["id"]), row["recipient_mode"]) for row in task_rows(database)] == [
        (task["taskId"], "students")
    ]
    collection = read_ok(client, f"/teacher/tasks/{task['taskId']}/collection", "CollectionPage")
    assert collection["progress"]["expected"] == 1
    assert [item["student"]["studentId"] for item in collection["items"]] == [
        str(records["student"])
    ]
    analysis = read_ok(client, f"/teacher/tasks/{task['taskId']}/analysis", "TaskAnalysis")
    assert analysis["stats"]["expected"] == 1
    results = read_ok(client, f"/teacher/tasks/{task['taskId']}/results", "TaskResultsPage")
    assert results["total"] == 1
    assert results["items"][0]["student"]["studentId"] == str(records["student"])
    with student_client(settings) as student:
        listed = student.get(API + "/student/tasks").json()["items"]
        assert [item["taskId"] for item in listed] == [task["taskId"]]
        start(student, task)
        assert student.get(image["contentUrl"]).status_code == 200
    with database.connect() as connection:
        login_name = connection.execute(
            "SELECT login_name FROM public.users WHERE id=%s", (extra,)
        ).fetchone()["login_name"]
    with student_client(settings, name=login_name) as absent:
        assert absent.get(API + "/student/tasks").json()["items"] == []
        assert_error(absent.get(API + path(task)), 404, "RESOURCE_NOT_FOUND")
        assert_error(
            absent.post(
                API + path(task, "/start"), headers=headers(bootstrap(absent)["csrfToken"])
            ),
            404,
            "RESOURCE_NOT_FOUND",
        )
        assert_error(
            request_write(
                absent,
                "PUT",
                path(task, f"/answers/{paper['items'][0]['paperItemId']}"),
                {"answerContent": "不能作答", "expectedVersion": 0},
            ),
            404,
            "RESOURCE_NOT_FOUND",
        )
        assert_error(
            request_write(
                absent,
                "POST",
                path(task, "/submit"),
                {
                    "answerVersions": [
                        {"paperItemId": paper["items"][0]["paperItemId"], "version": 0}
                    ]
                },
            ),
            404,
            "RESOURCE_NOT_FOUND",
        )
        assert_error(absent.get(API + path(task, "/receipt")), 404, "RESOURCE_NOT_FOUND")
        assert_error(absent.get(image["contentUrl"]), 404, "RESOURCE_NOT_FOUND")
    before = publication_rows(database)
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET status='disabled' WHERE id=%s", (records["student"],)
        )
    replay = request_write(client, "POST", "/teacher/tasks", body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    assert recipients(database, task["taskId"]) == rows
    for changed in (
        {
            key: value
            for key, value in body.items()
            if key not in {"studentIds", "studentClasses"}
        },
        {
            **body,
            "studentIds": [str(extra)],
            "studentClasses": [{"studentId": str(extra), "classId": str(records["class_a"])}],
        },
        {
            **body,
            "studentIds": [str(records["student"]), str(extra)],
            "studentClasses": [
                {"studentId": str(records["student"]), "classId": str(records["class_a"])},
                {"studentId": str(extra), "classId": str(records["class_a"])},
            ],
        },
    ):
        assert_error(
            request_write(client, "POST", "/teacher/tasks", changed),
            409,
            "PUBLISH_REQUEST_CONFLICT",
        )
    assert publication_rows(database) == before


@pytest.mark.parametrize("change", ["disabled", "left"])
def test_roster_change_before_publish_rejects_the_whole_request(client, database, records, change):
    login(client)
    first, second = add_students(database, records["class_a"], count=2, prefix="发布前变化")
    paper = create_paper(client, [new_item()])["paper"]
    with database.connect() as connection:
        if change == "disabled":
            connection.execute("UPDATE public.users SET status='disabled' WHERE id=%s", (second,))
        else:
            connection.execute(
                "UPDATE public.class_members SET left_at=clock_timestamp() WHERE user_id=%s AND left_at IS NULL",
                (second,),
            )
    before = publication_rows(database)
    body = publish_body(paper, [records["class_a"]], studentIds=[str(first), str(second)])
    assert_error(request_write(client, "POST", "/teacher/tasks", body), 409, "SCOPE_CONFLICT")
    assert publication_rows(database) == before
    assert before["papers"][0]["status"] == "draft"
    assert (
        snapshot_rows(database, "SELECT id FROM public.tasks WHERE id=%s", (body["requestId"],))
        == []
    )


def test_invalid_student_lists_write_nothing(client, database, records):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    math = create_paper(client, [new_item(subject="数学")], subject="数学")["paper"]
    before = publication_rows(database)
    empty = publish_body(paper, [records["class_a"]], studentIds=[])
    two_classes = publish_body(
        paper,
        [records["class_a"], records["class_b"]],
        studentIds=[str(records["student"])],
        studentClasses=[
            {"studentId": str(records["student"]), "classId": str(records["class_a"])}
        ],
    )
    foreign = publish_body(paper, [records["class_a"]], studentIds=[str(records["student_b"])])
    unknown = publish_body(
        paper, [records["class_a"]], studentIds=["00000000-0000-4000-8000-000000009999"]
    )
    wrong_subject = publish_body(math, [records["class_a"]], studentIds=[str(records["student"])])
    assert_error(request_write(client, "POST", "/teacher/tasks", empty), 422, "VALIDATION_ERROR")
    rejected = request_write(client, "POST", "/teacher/tasks", two_classes)
    assert_error(rejected, 409, "SCOPE_CONFLICT")
    assert str(records["student"]) not in rejected.text
    assert_error(request_write(client, "POST", "/teacher/tasks", foreign), 409, "SCOPE_CONFLICT")
    assert_error(request_write(client, "POST", "/teacher/tasks", unknown), 409, "SCOPE_CONFLICT")
    assert_error(request_write(client, "POST", "/teacher/tasks", wrong_subject), 403, "FORBIDDEN")
    assert publication_rows(database) == before


def test_two_classes_can_each_name_their_own_students(client, database, records, settings):
    login(client)
    extras = [
        add_students(database, records["class_a"], count=1, prefix="甲班未选")[0],
        add_students(database, records["class_b"], count=1, prefix="乙班未选")[0],
    ]
    image = uploaded_image(client)
    content = question_payload("essay")["content"]
    content["stem"].append({"type": "image", "mediaId": image["mediaId"]})
    paper = create_paper(client, [new_item(order=1, score=5, content=content)])["paper"]
    task, body = publish_ok(
        client,
        paper,
        [records["class_b"], records["class_a"]],
        studentIds=[str(records["student_b"]), str(records["student"])],
        studentClasses=[
            {"studentId": str(records["student"]), "classId": str(records["class_a"])},
            {"studentId": str(records["student_b"]), "classId": str(records["class_b"])},
        ],
    )
    assert task["progress"]["expected"] == 2
    assert {row["classId"]: row["expected"] for row in task["classes"]} == {
        str(records["class_a"]): 1,
        str(records["class_b"]): 1,
    }
    rows = recipients(database, task["taskId"])
    assert {(row["student_id"], row["class_id"]) for row in rows} == {
        (records["student"], records["class_a"]),
        (records["student_b"], records["class_b"]),
    }
    assert [(str(row["id"]), row["recipient_mode"]) for row in task_rows(database)] == [
        (task["taskId"], "students")
    ]
    collection = read_ok(client, f"/teacher/tasks/{task['taskId']}/collection", "CollectionPage")
    assert collection["progress"]["expected"] == 2
    assert {item["student"]["studentId"] for item in collection["items"]} == {
        str(records["student"]),
        str(records["student_b"]),
    }
    for class_id in (records["class_a"], records["class_b"]):
        scoped = read_ok(
            client,
            f"/teacher/tasks/{task['taskId']}/collection",
            "CollectionPage",
            classId=str(class_id),
        )
        assert scoped["progress"]["expected"] == 1
        assert len(scoped["items"]) == 1
    analysis = read_ok(client, f"/teacher/tasks/{task['taskId']}/analysis", "TaskAnalysis")
    assert analysis["stats"]["expected"] == 2
    results = read_ok(client, f"/teacher/tasks/{task['taskId']}/results", "TaskResultsPage")
    assert results["total"] == 2
    with (
        student_client(settings) as student,
        student_client(settings, name="fixture.student.b") as other,
    ):
        assert [item["taskId"] for item in student.get(API + "/student/tasks").json()["items"]] == [
            task["taskId"]
        ]
        start(student, task)
        assert student.get(image["contentUrl"]).status_code == 200
        assert [item["taskId"] for item in other.get(API + "/student/tasks").json()["items"]] == [
            task["taskId"]
        ]
        assert other.get(API + path(task)).status_code == 200
    with database.connect() as connection:
        logins = []
        for extra in extras:
            row = connection.execute(
                "SELECT login_name FROM public.users WHERE id=%s", (extra,)
            ).fetchone()
            logins.append(row["login_name"])
    for login_name in logins:
        with student_client(settings, name=login_name) as absent:
            assert absent.get(API + "/student/tasks").json()["items"] == []
            assert_error(absent.get(API + path(task)), 404, "RESOURCE_NOT_FOUND")
            assert_error(
                absent.post(
                    API + path(task, "/start"), headers=headers(bootstrap(absent)["csrfToken"])
                ),
                404,
                "RESOURCE_NOT_FOUND",
            )
            assert_error(
                request_write(
                    absent,
                    "PUT",
                    path(task, f"/answers/{paper['items'][0]['paperItemId']}"),
                    {"answerContent": "不能作答", "expectedVersion": 0},
                ),
                404,
                "RESOURCE_NOT_FOUND",
            )
            assert_error(
                request_write(
                    absent,
                    "POST",
                    path(task, "/submit"),
                    {
                        "answerVersions": [
                            {"paperItemId": paper["items"][0]["paperItemId"], "version": 0}
                        ]
                    },
                ),
                404,
                "RESOURCE_NOT_FOUND",
            )
            assert_error(absent.get(API + path(task, "/receipt")), 404, "RESOURCE_NOT_FOUND")
            assert_error(absent.get(image["contentUrl"]), 404, "RESOURCE_NOT_FOUND")
    before = publication_rows(database)
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET status='disabled' WHERE id=%s", (records["student"],)
        )
    replay = request_write(client, "POST", "/teacher/tasks", body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    assert recipients(database, task["taskId"]) == rows
    for changed in (
        {
            key: value
            for key, value in body.items()
            if key not in {"studentIds", "studentClasses"}
        },
        {
            **body,
            "studentIds": [str(records["student"])],
            "studentClasses": [
                {"studentId": str(records["student"]), "classId": str(records["class_a"])}
            ],
        },
        {
            **body,
            "studentIds": [str(records["student"]), str(extras[0])],
            "studentClasses": [
                {"studentId": str(records["student"]), "classId": str(records["class_a"])},
                {"studentId": str(extras[0]), "classId": str(records["class_a"])},
            ],
        },
    ):
        assert_error(
            request_write(client, "POST", "/teacher/tasks", changed),
            409,
            "PUBLISH_REQUEST_CONFLICT",
        )
    assert publication_rows(database) == before


def test_whole_class_replay_rejects_the_same_students_named_explicitly(client, database, records):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, body = publish_ok(client, paper, [records["class_a"], records["class_b"]])
    named = {
        **body,
        "studentIds": [str(records["student"]), str(records["student_b"])],
        "studentClasses": [
            {"studentId": str(records["student"]), "classId": str(records["class_a"])},
            {"studentId": str(records["student_b"]), "classId": str(records["class_b"])},
        ],
    }
    before = publication_rows(database)
    assert_error(
        request_write(client, "POST", "/teacher/tasks", named), 409, "PUBLISH_REQUEST_CONFLICT"
    )
    assert publication_rows(database) == before
    assert [(str(row["id"]), row["recipient_mode"]) for row in task_rows(database)] == [
        (task["taskId"], "class")
    ]


def test_specified_students_cannot_cross_school_years(client, database, records):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    target = create_class(client, year="2027-2028", name="跨学年指定班")
    teach(database, records["teacher_a"], target["id"])
    student = add_students(database, target["id"], prefix="跨学年学生")[0]
    before = publication_rows(database)
    body = publish_body(
        paper,
        [records["class_a"], target["id"]],
        studentIds=[str(records["student"]), str(student)],
        studentClasses=[
            {"studentId": str(records["student"]), "classId": str(records["class_a"])},
            {"studentId": str(student), "classId": str(target["id"])},
        ],
    )
    assert_error(request_write(client, "POST", "/teacher/tasks", body), 409, "SCOPE_CONFLICT")
    assert publication_rows(database) == before


def test_one_unteaching_class_rejects_the_specified_publication(client, database, records):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() "
            "WHERE class_id=%s AND user_id=%s AND subject='科学' AND left_at IS NULL",
            (records["class_b"], records["teacher_a"]),
        )
    before = publication_rows(database)
    body = publish_body(
        paper,
        [records["class_a"], records["class_b"]],
        studentIds=[str(records["student"]), str(records["student_b"])],
        studentClasses=[
            {"studentId": str(records["student"]), "classId": str(records["class_a"])},
            {"studentId": str(records["student_b"]), "classId": str(records["class_b"])},
        ],
    )
    assert_error(request_write(client, "POST", "/teacher/tasks", body), 403, "FORBIDDEN")
    assert publication_rows(database) == before
    assert before["papers"][0]["status"] == "draft"


def test_duplicate_enrollment_still_rejects_specified_students(client, database, records):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    with database.connect() as connection:
        connection.execute("ALTER TABLE public.class_members DISABLE TRIGGER class_members_guard")
        try:
            connection.execute(
                "INSERT INTO public.class_members(class_id,user_id) VALUES(%s,%s)",
                (records["class_b"], records["student"]),
            )
        finally:
            connection.execute(
                "ALTER TABLE public.class_members ENABLE TRIGGER class_members_guard"
            )
    before = publication_rows(database)
    body = publish_body(
        paper,
        [records["class_a"], records["class_b"]],
        studentIds=[str(records["student"]), str(records["student_b"])],
        studentClasses=[
            {"studentId": str(records["student"]), "classId": str(records["class_a"])},
            {"studentId": str(records["student_b"]), "classId": str(records["class_b"])},
        ],
    )
    assert_error(request_write(client, "POST", "/teacher/tasks", body), 409, "SCOPE_CONFLICT")
    assert publication_rows(database) == before


def test_transfer_between_selected_classes_rejects_without_writing(client, database, records):
    login(client)
    moved = add_students(database, records["class_a"], count=1, prefix="转班学生")[0]
    paper = create_paper(client, [new_item()])["paper"]
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() "
            "WHERE class_id=%s AND user_id=%s AND subject IS NULL AND left_at IS NULL",
            (records["class_a"], moved),
        )
        connection.execute(
            "INSERT INTO public.class_members(class_id,user_id,joined_at) "
            "VALUES(%s,%s,clock_timestamp()-interval '1 day')",
            (records["class_b"], moved),
        )
    before = publication_rows(database)
    body = publish_body(
        paper,
        [records["class_a"], records["class_b"]],
        studentIds=[str(records["student"]), str(moved), str(records["student_b"])],
        studentClasses=[
            {"studentId": str(records["student"]), "classId": str(records["class_a"])},
            {"studentId": str(moved), "classId": str(records["class_a"])},
            {"studentId": str(records["student_b"]), "classId": str(records["class_b"])},
        ],
    )
    rejected = request_write(client, "POST", "/teacher/tasks", body)
    assert_error(rejected, 409, "SCOPE_CONFLICT")
    assert str(moved) not in rejected.text
    assert publication_rows(database) == before
    assert before["papers"][0]["status"] == "draft"
    assert (
        snapshot_rows(database, "SELECT id FROM public.tasks WHERE id=%s", (body["requestId"],))
        == []
    )
