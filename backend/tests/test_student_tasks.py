"""Real student HTTP and finalization tests, restricted to disposable fixtures."""

from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.student_tasks import service as student_service
from app.modules.student_tasks import worker as worker_module
from app.modules.student_tasks.worker import AutoSubmitWorker

from .knowledge_support import POINT_A, POINT_B, kid
from .paper_support import create_paper, new_item
from .question_support import question_payload, uploaded_image
from .roster_support import request_write, snapshot_rows
from .support import ORIGIN
from .task_support import publish_ok
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login


def prepare(client, records, *, timing=None, kinds=None, both=False, **publish_fields):
    if not bootstrap(client)["authenticated"]:
        login(client)
    kinds = kinds or ["single", "multiple", "judge", "blank", "essay"]
    paper = create_paper(
        client,
        [new_item(kind, order=index + 1, score=index + 1) for index, kind in enumerate(kinds)],
    )["paper"]
    classes = [records["class_a"], records["class_b"]] if both else [records["class_a"]]
    task, _ = publish_ok(client, paper, classes, **(timing or {}), **publish_fields)
    return task, paper


@contextmanager
def student_client(settings, *, clock=None, name="fixture.student"):
    app = create_app(settings)
    if clock is not None:
        app.state.student_tasks.clock = clock
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as client:
        login(client, name)
        yield client


def path(task, suffix=""):
    return f"/student/tasks/{task['taskId']}" + suffix


def view(client, task):
    response = client.get(API + path(task))
    assert response.status_code == 200, response.text
    assert_contract(response, "StudentTaskView")
    return response.json()


def command(client, target):
    return client.post(API + target, headers=headers(bootstrap(client)["csrfToken"]))


def start(client, task):
    response = command(client, path(task, "/start"))
    assert response.status_code == 200, response.text
    assert_contract(response, "StudentTaskView")
    return response.json()


def save(client, task, item, answer, version=0):
    return request_write(
        client,
        "PUT",
        path(task, f"/answers/{item['paperItemId']}"),
        {"answerContent": answer, "expectedVersion": version},
    )


def versions(paper, values=None):
    values = values or {}
    return {
        "answerVersions": [
            {"paperItemId": item["paperItemId"], "version": values.get(item["paperItemId"], 0)}
            for item in paper["items"]
        ]
    }


def submit(client, task, body):
    return request_write(client, "POST", path(task, "/submit"), body)


def test_student_routes_require_real_student_identity(client, settings):
    task_id = uuid4()
    target = API + f"/student/tasks/{task_id}"
    status_url = target + "/submission-status"
    response = client.get(target)
    assert_error(response, 401, "SESSION_REQUIRED")
    assert_error(client.get(status_url), 401, "SESSION_REQUIRED")
    login(client)
    assert_error(client.get(API + "/student/tasks"), 403, "FORBIDDEN")
    assert_error(client.get(status_url), 403, "FORBIDDEN")
    with student_client(settings) as student:
        assert_error(student.get(target), 404, "RESOURCE_NOT_FOUND")
        assert_error(student.get(status_url), 404, "RESOURCE_NOT_FOUND")
        assert_error(
            student.get(API + "/student/tasks", params={"studentId": str(uuid4())}),
            422,
            "VALIDATION_ERROR",
        )


def test_list_and_preview_are_student_owned_and_business_read_only(
    client, records, settings, database
):
    instructions = "  原样保留说明\n\n独立完成。  "
    task, _paper = prepare(client, records, both=True, instructions=instructions)
    before = snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id")
    with student_client(settings) as student:
        target = API + "/student/tasks"
        params = {"pageSize": 1, "keyword": task["title"]}
        response = student.get(target, params=params)
        assert response.status_code == 200
        assert_contract(response, "StudentTaskPage")
        assert response.json()["total"] == 1
        summary = response.json()["items"][0]
        assert "instructions" not in summary
        assert summary["answerStatus"] == "not_started"
        assert summary["effectiveDeadlineAt"] is None and summary["autoSubmitPending"] is False
        without = student.get(target, params={**params, "includeInstructions": "false"})
        assert without.status_code == 200
        assert without.json()["items"] == [summary]
        with_instructions = student.get(target, params={**params, "includeInstructions": "true"})
        assert with_instructions.status_code == 200
        assert_contract(with_instructions, "StudentTaskPage")
        assert with_instructions.json()["items"] == [{**summary, "instructions": instructions}]
        for invalid in ("1", "True", "yes", ""):
            assert_error(
                student.get(target, params={**params, "includeInstructions": invalid}),
                422,
                "VALIDATION_ERROR",
            )
        preview = view(student, task)
        assert preview["canStart"] and preview["readOnly"] and not preview["canSave"]
        assert len(preview["questions"]) == 5
        assert [answer["version"] for answer in preview["answers"]] == [0] * 5
        assert [answer["answerContent"] for answer in preview["answers"]] == [
            "",
            [],
            "",
            ["", ""],
            "",
        ]
        forbidden = {
            "referenceAnswer",
            "rubric",
            "knowledgeTags",
            "knowledgeGroups",
            "knowledgePointIds",
            "gradingDraft",
            "passwordHash",
            "gradedBy",
            "studentId",
            "comment",
        }

        def inspect(value):
            if isinstance(value, dict):
                assert not forbidden.intersection(value)
                for child in value.values():
                    inspect(child)
            elif isinstance(value, list):
                for child in value:
                    inspect(child)

        inspect(preview)
        assert_error(student.get(API + path(task, "/receipt")), 409, "NOT_SUBMITTED")
    assert snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id") == before
    assert snapshot_rows(database, "SELECT id FROM public.answer_records") == []


def test_unassigned_task_is_hidden_even_after_class_membership_changes(
    client, records, settings, database
):
    task, _ = prepare(client, records)
    with student_client(settings, name="fixture.student.b") as other:
        assert other.get(API + "/student/tasks").json()["items"] == []
        response = other.get(API + "/student/tasks", params={"includeInstructions": "true"})
        assert response.status_code == 200
        assert response.json()["items"] == []
        assert_error(other.get(API + path(task)), 404, "RESOURCE_NOT_FOUND")
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE user_id=%s AND subject IS NULL",
            (records["student"],),
        )
    with student_client(settings) as student:
        assert view(student, task)["taskId"] == task["taskId"]


def test_start_is_idempotent_and_save_uses_actual_question_versions(
    client, records, settings, database
):
    task, paper = prepare(client, records)
    with student_client(settings) as student:
        beginning = start(student, task)
        assert beginning["answerStatus"] == "draft" and beginning["canSave"]
        assert start(student, task)["startedAt"] == beginning["startedAt"]
        item = paper["items"][4]
        response = save(student, task, item, "  保留原文\n与换行。  ")
        assert response.status_code == 201, response.text
        assert_contract(response, "SavedStudentAnswer")
        assert response.json()["version"] == 1
        conflict = save(student, task, item, "迟到内容", 0)
        assert_error(conflict, 409, "VERSION_CONFLICT")
        assert conflict.json()["error"]["currentVersion"] == 1
        read = view(student, task)
        assert read["answers"][4]["answerContent"] == "  保留原文\n与换行。  "
        updated = save(student, task, item, "", 1)
        assert updated.status_code == 200 and updated.json()["version"] == 2
        assert len(snapshot_rows(database, "SELECT * FROM public.answer_records")) == 1


def test_answer_shapes_and_unknown_write_fields_are_rejected_without_mutation(
    client, records, settings, database
):
    task, paper = prepare(client, records)
    with student_client(settings) as student:
        assert_error(save(student, task, paper["items"][0], "A"), 409, "STATE_CONFLICT")
        start(student, task)
        for index, invalid in [
            (0, "Z"),
            (1, ["A", "A"]),
            (1, ["Z"]),
            (2, "yes"),
            (3, ["单空"]),
            (4, ["数组不是简答"]),
        ]:
            assert_error(save(student, task, paper["items"][index], invalid), 422, "INVALID_ANSWER")
        wrong_kind = save(student, task, paper["items"][2], True)
        assert_error(wrong_kind, 422, "VALIDATION_ERROR")
        body = {"answerContent": "A", "expectedVersion": 0, "score": 100}
        assert_error(
            request_write(
                student, "PUT", path(task, f"/answers/{paper['items'][0]['paperItemId']}"), body
            ),
            422,
            "VALIDATION_ERROR",
        )
        assert_error(
            request_write(
                student,
                "PUT",
                path(task, f"/answers/{uuid4()}"),
                {"answerContent": "A", "expectedVersion": 0},
            ),
            404,
            "RESOURCE_NOT_FOUND",
        )
    assert snapshot_rows(database, "SELECT * FROM public.answer_records") == []


def test_submission_fills_blanks_scores_objectives_and_returns_receipt_only(
    client, records, settings, database
):
    task, paper = prepare(client, records, instructions="")
    with student_client(settings) as student:
        start(student, task)
        current = {}
        for item, answer in zip(
            paper["items"], ["A", ["B", "A"], "true", ["", "部分输入"], ""], strict=True
        ):
            response = save(student, task, item, answer)
            assert response.status_code == 201
            current[item["paperItemId"]] = response.json()["version"]
        stale = versions(paper)
        assert_error(submit(student, task, stale), 409, "VERSION_CONFLICT")
        result = submit(student, task, versions(paper, current))
        assert result.status_code == 200, result.text
        assert_contract(result, "StudentReceipt")
        original = result.json()
        assert original["submissionSource"] == "student"
        assert set(original) == {
            "taskId",
            "taskStudentId",
            "title",
            "status",
            "submittedAt",
            "submissionSource",
        }
        submitted = view(student, task)
        assert submitted["receipt"] == original
        assert "questions" not in submitted and "answers" not in submitted
        assert start(student, task)["receipt"] == original
        assert_error(save(student, task, paper["items"][0], "B", 2), 409, "STATE_CONFLICT")
        closed = command(client, f"/teacher/tasks/{task['taskId']}/close")
        assert closed.status_code == 200
        listing = student.get(
            API + "/student/tasks",
            params={"answerStatus": "submitted", "includeInstructions": "true"},
        )
        assert listing.status_code == 200
        assert_contract(listing, "StudentTaskPage")
        assert len(listing.json()["items"]) == 1
        summary = listing.json()["items"][0]
        assert summary["taskId"] == task["taskId"]
        assert summary["answerStatus"] == "submitted" and summary["instructions"] == ""
        assert "questions" not in summary and "answers" not in summary
        repeated = submit(student, task, stale)
        assert repeated.status_code == 200 and repeated.json() == original
        assert student.get(API + path(task, "/receipt")).json() == original
    rows = snapshot_rows(
        database,
        "SELECT a.*,i.sort_order FROM public.answer_records a JOIN public.paper_items i ON i.id=a.paper_item_id ORDER BY i.sort_order",
    )
    assert [row["score"] for row in rows] == [1, 2, 3, None, None]
    assert [row["grading_source"] for row in rows] == ["auto", "auto", "auto", None, None]


def test_receipt_options_return_the_latest_complete_personal_score_and_review(
    client, records, settings, database
):
    login(client)
    choice_media, essay_media = uploaded_image(client), uploaded_image(client)
    choice = question_payload("single")["content"]
    essay = question_payload("essay")["content"]
    explanation = "结合定点观察的现象判断。"
    choice["options"][1]["content"].append({"type": "image", "mediaId": choice_media["mediaId"]})
    essay["stem"].append({"type": "image", "mediaId": essay_media["mediaId"]})
    paper = create_paper(
        client,
        [
            {**new_item(order=1, score=1, content=choice), "explanation": explanation},
            {**new_item(order=2, score=2, content=essay), "explanation": " \n\t"},
        ],
    )["paper"]
    # Legacy paper items can have labels but no frozen knowledge ID chain.
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.paper_items SET question_snapshot=question_snapshot-'knowledge_snapshot' "
            "WHERE id=%s",
            (paper["items"][1]["paperItemId"],),
        )
    task, _ = publish_ok(client, paper, [records["class_a"]])
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.knowledge_nodes SET name='新点名' WHERE id=%s", (POINT_A,)
        )
        connection.execute(
            "UPDATE public.knowledge_nodes SET name='新课名' WHERE id=%s", (kid("sciencelesson"),)
        )
        connection.execute(
            "UPDATE public.knowledge_nodes SET name='新单元名' WHERE id=%s", (kid("scienceunit"),)
        )
    target = API + path(task, "/receipt")
    include = {"includeResult": "true"}
    review = {"includeReview": "true"}
    directory_review = {**review, "includeReviewPath": "true"}

    with student_client(settings) as student:
        assert_error(student.get(target, params=include), 409, "NOT_SUBMITTED")
        assert_error(student.get(target, params=review), 409, "NOT_SUBMITTED")
        assert_error(student.get(target, params={"includeResult": "1"}), 422, "VALIDATION_ERROR")
        assert_error(student.get(target, params={"includeReview": "1"}), 422, "VALIDATION_ERROR")
        assert_error(student.get(target, params={"includeReviewPath": "1"}), 422, "VALIDATION_ERROR")
        questions = start(student, task)["questions"]
        assert all("explanation" not in question for question in questions)
        answers = []
        for item, value in zip(paper["items"], ["B", "说明我的实验观察"], strict=True):
            saved = save(student, task, item, value)
            assert saved.status_code == 201, saved.text
            answers.append(saved.json())
        submitted = submit(
            student,
            task,
            versions(paper, {answer["paperItemId"]: answer["version"] for answer in answers}),
        )
        assert submitted.status_code == 200, submitted.text
        original = submitted.json()
        assert_contract(submitted, "StudentReceipt")
        assert student.get(target).json() == original
        assert student.get(target, params={"includeResult": "false"}).json() == original
        assert student.get(target, params={"includeReview": "false"}).json() == original

        def read_result(expected, expected_review):
            response = student.get(target, params=include)
            assert response.status_code == 200, response.text
            assert_contract(response, "StudentReceiptWithResult")
            projection = {"receipt": original, "result": expected}
            assert response.json() == projection
            response = student.get(target, params=review)
            assert response.status_code == 200, response.text
            assert_contract(response, "StudentReceiptWithReview")
            assert response.json() == {**projection, "review": expected_review}
            response = student.get(target, params=directory_review)
            assert response.status_code == 200, response.text
            assert_contract(response, "StudentReceiptWithReview")
            with_paths = deepcopy(expected_review)
            for item in with_paths or []:
                for point in item["knowledgePoints"]:
                    point["path"] = {
                        "unitId": str(kid("scienceunit")), "unitName": "验证单元", "unitOrder": 1,
                        "lessonId": str(kid("sciencelesson")), "lessonOrder": 1, "pointOrder": 1,
                    }
            assert response.json() == {**projection, "review": with_paths}

        read_result({"status": "grading"}, None)
        for media in (choice_media, essay_media):
            assert_error(student.get(media["contentUrl"]), 404, "RESOURCE_NOT_FOUND")

        answer = answers[1]
        grade_url = f"/teacher/tasks/{task['taskId']}/answers/{answer['answerId']}"
        draft = request_write(
            client,
            "PUT",
            grade_url + "/grading-draft",
            {"score": 2, "comment": "批阅中", "expectedVersion": answer["version"]},
        )
        assert draft.status_code == 200, draft.text
        read_result({"status": "grading"}, None)

        choice_review = {
            "question": questions[0],
            "answerContent": "B",
            "referenceAnswer": "A",
            "explanation": explanation,
            "score": 0,
            "knowledgePoints": [
                {"id": str(point), "name": label, "lessonName": "第1课验证课"}
                for point, label in sorted([(POINT_A, "观察"), (POINT_B, "控制变量")])
            ],
        }
        version = draft.json()["answer"]["version"]
        for score in (0, 1.25, 2):
            grade = request_write(
                client,
                "PUT",
                grade_url + "/grade",
                {"score": score, "comment": "已确认", "expectedVersion": version},
            )
            assert grade.status_code == 200, grade.text
            version = grade.json()["answer"]["version"]
            expected_review = [choice_review]
            if score < 2:
                expected_review.append(
                    {
                        "question": questions[1],
                        "answerContent": answer["answerContent"],
                        "referenceAnswer": essay["referenceAnswer"],
                        "explanation": essay["rubric"],
                        "score": score,
                        "knowledgePoints": [],
                    }
                )
            read_result({"status": "graded", "totalScore": score, "fullScore": 3}, expected_review)
            assert student.get(choice_media["contentUrl"]).status_code == 200
            assert student.get(essay_media["contentUrl"]).status_code == (200 if score < 2 else 404)
        active = view(student, task)
        assert active["taskStatus"] == "open" and active["receipt"] == original
        assert "questions" not in active and "answers" not in active
        choice_answer = answers[0]
        grade = request_write(
            client,
            "PUT",
            f"/teacher/tasks/{task['taskId']}/answers/{choice_answer['answerId']}/grade",
            {"score": 1, "comment": "复核", "expectedVersion": choice_answer["version"] + 1},
        )
        assert grade.status_code == 200, grade.text
        read_result({"status": "graded", "totalScore": 3, "fullScore": 3}, [])
        assert_error(student.get(choice_media["contentUrl"]), 404, "RESOURCE_NOT_FOUND")
        assert student.get(target).json() == original

    with student_client(settings, name="fixture.student.b") as other:
        assert_error(other.get(target, params=include), 404, "RESOURCE_NOT_FOUND")
        assert_error(other.get(target, params=review), 404, "RESOURCE_NOT_FOUND")
        assert_error(other.get(choice_media["contentUrl"]), 404, "RESOURCE_NOT_FOUND")


def test_version_set_must_exactly_cover_paper_before_normal_submission(
    client, records, settings, database
):
    task, paper = prepare(client, records)
    with student_client(settings) as student:
        start(student, task)
        complete = versions(paper)
        for bad in [
            complete["answerVersions"][:-1],
            complete["answerVersions"] + [deepcopy(complete["answerVersions"][0])],
            complete["answerVersions"] + [{"paperItemId": str(uuid4()), "version": 0}],
        ]:
            assert_error(submit(student, task, {"answerVersions": bad}), 422, "INVALID_VERSION_SET")
        result = submit(student, task, complete)
        assert result.status_code == 200, result.text
    rows = snapshot_rows(
        database,
        "SELECT a.*,i.sort_order FROM public.answer_records a JOIN public.paper_items i ON i.id=a.paper_item_id ORDER BY i.sort_order",
    )
    assert len(rows) == 5
    assert [row["score"] for row in rows] == [0, 0, 0, None, None]


def test_personal_limit_hides_unstarted_questions_and_fixes_minimum_deadline(
    client, records, settings
):
    now = [datetime.now(UTC) + timedelta(seconds=2)]
    closes = now[0] + timedelta(seconds=30)
    task, paper = prepare(
        client,
        records,
        timing={"timeLimitMinutes": 2, "closesAt": student_service.timestamp(closes)},
    )
    with student_client(settings, clock=lambda: now[0]) as student:
        preview = view(student, task)
        assert preview["questions"] == preview["answers"] == [] and preview["canStart"]
        begun = start(student, task)
        assert begun["effectiveDeadlineAt"] == student_service.timestamp(closes)
        initial = begun["startedAt"]
        now[0] += timedelta(seconds=5)
        assert start(student, task)["startedAt"] == initial
        assert view(student, task)["effectiveDeadlineAt"] == begun["effectiveDeadlineAt"]
        now[0] = closes
        before = view(student, task)
        assert before["answerStatus"] == "draft" and before["autoSubmitPending"]
        assert before["readOnly"] and not before["canSave"] and len(before["questions"]) == 5
        assert_error(save(student, task, paper["items"][0], "A"), 409, "TASK_CLOSED")
        result = submit(student, task, versions(paper))
        assert result.status_code == 200, result.text
        assert result.json()["submissionSource"] == "timeout"
        assert result.json()["submittedAt"] == student_service.timestamp(now[0])


def test_scheduled_and_expired_unstarted_tasks_do_not_expose_or_create_answers(
    client, records, settings, database
):
    now = [datetime.now(UTC) + timedelta(seconds=2)]
    task, _paper = prepare(
        client,
        records,
        timing={
            "opensAt": student_service.timestamp(now[0] + timedelta(seconds=10)),
            "closesAt": student_service.timestamp(now[0] + timedelta(seconds=20)),
        },
    )
    with student_client(settings, clock=lambda: now[0]) as student:
        scheduled = view(student, task)
        assert scheduled["questions"] == [] and not scheduled["canStart"]
        assert_error(command(student, path(task, "/start")), 409, "STATE_CONFLICT")
        now[0] += timedelta(seconds=20)
        expired = view(student, task)
        assert expired["questions"] == [] and expired["answerStatus"] == "not_started"
        assert_error(command(student, path(task, "/start")), 409, "TASK_CLOSED")
    assert snapshot_rows(database, "SELECT id FROM public.answer_records") == []


def test_manual_close_collects_saved_answers_and_leaves_unstarted_students_unsubmitted(
    client, records, settings, database
):
    task, paper = prepare(client, records, kinds=["single", "single"], both=True)
    status_url = API + path(task, "/submission-status")
    with (
        student_client(settings) as student,
        student_client(settings, name="fixture.student.b") as absent,
    ):
        begun = start(student, task)
        assert begun["effectiveDeadlineAt"] is None
        assert save(student, task, paper["items"][0], "A").status_code == 201
        draft_status = student.get(status_url)
        assert draft_status.status_code == 200
        assert_contract(draft_status, "StudentSubmissionStatus")
        assert draft_status.json() == {"receipt": None}
        closed = command(client, f"/teacher/tasks/{task['taskId']}/close")
        assert closed.status_code == 200, closed.text
        result = student.get(status_url)
        assert result.status_code == 200
        assert_contract(result, "StudentSubmissionStatus")
        receipt = result.json()["receipt"]
        assert receipt["submissionSource"] == "teacher_close"
        assert receipt["submittedAt"] == closed.json()["closedAt"]
        assert view(student, task)["receipt"] == receipt
        review = student.get(API + path(task, "/receipt"), params={"includeReview": "true"})
        assert review.status_code == 200, review.text
        assert review.json()["receipt"] == receipt
        assert review.json()["result"]["status"] == "graded"
        assert any(
            row["answerContent"] == "" and row["score"] == 0 for row in review.json()["review"]
        )
        assert submit(student, task, versions(paper)).json() == receipt
        assert_error(save(student, task, paper["items"][1], "A"), 409, "STATE_CONFLICT")
        assert absent.get(status_url).json() == {"receipt": None}
        assert view(absent, task)["answerStatus"] == "not_started"
        assert_error(command(absent, path(task, "/start")), 409, "TASK_CLOSED")
    assert [
        row["answer_content"]
        for row in snapshot_rows(
            database,
            "SELECT a.answer_content FROM public.answer_records a "
            "JOIN public.paper_items i ON i.id=a.paper_item_id ORDER BY i.sort_order",
        )
    ] == ["A", ""]


def test_worker_compensates_due_drafts_once_and_leaves_unstarted_students_unsubmitted(
    client, records, settings, database
):
    task, paper = prepare(client, records, timing={"timeLimitMinutes": 1}, both=True)
    now = [datetime.now(UTC)]
    with student_client(settings, clock=lambda: now[0]) as student:
        start(student, task)
        assert save(student, task, paper["items"][0], "A").status_code == 201
        now[0] += timedelta(minutes=2)
        snapshot = snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id")
        assert view(student, task)["autoSubmitPending"]
        target = API + path(task, "/receipt")
        include = {"includeResult": "true"}
        assert_error(student.get(target, params=include), 409, "NOT_SUBMITTED")
        assert snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id") == snapshot
        worker = AutoSubmitWorker(student.app.state.db, batch_size=1, clock=lambda: now[0])
        assert worker.run_batch() == 1
        result = student.get(API + path(task, "/receipt"))
        assert result.status_code == 200
        assert result.json()["submissionSource"] == "timeout"
        reported = student.get(target, params=include)
        assert reported.status_code == 200
        assert reported.json() == {"receipt": result.json(), "result": {"status": "grading"}}
        unchanged = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
        assert worker.run_batch() == 0
        assert (
            snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == unchanged
        )
    attempts = snapshot_rows(
        database, "SELECT student_id,status FROM public.task_students ORDER BY student_id"
    )
    assert {row["student_id"]: row["status"] for row in attempts} == {
        records["student"]: "submitted",
        records["student_b"]: "not_started",
    }


def test_worker_failure_rolls_back_one_attempt_and_continues_other_students(
    client, records, settings, database, monkeypatch, caplog
):
    task, paper = prepare(client, records, timing={"timeLimitMinutes": 1}, both=True)
    now = [datetime.now(UTC)]
    with (
        student_client(settings, clock=lambda: now[0]) as first,
        student_client(settings, clock=lambda: now[0], name="fixture.student.b") as second,
    ):
        a = start(first, task)
        b = start(second, task)
        failed_id = UUID(a["taskStudentId"])
        now[0] += timedelta(minutes=2)
        real = worker_module.finalize_attempt

        def fail_one(conn, task_row, attempt, **kwargs):
            if attempt["id"] == failed_id:
                student_service.repository.insert_answer(
                    conn, attempt["id"], UUID(paper["items"][0]["paperItemId"]), "A"
                )
                raise RuntimeError("sensitive SQL and answer must never enter logs")
            return real(conn, task_row, attempt, **kwargs)

        monkeypatch.setattr(worker_module, "finalize_attempt", fail_one)
        worker = AutoSubmitWorker(first.app.state.db, batch_size=1, clock=lambda: now[0])
        caplog.set_level("INFO", logger="qingjuan.auto_submit")
        # Either UUID order is valid; keep sweeping until both candidates were examined.
        assert worker.run_batch() in {0, 1}
        worker.run_batch()
        assert worker.last_metrics["elapsedMilliseconds"] >= 0
        assert "sensitive SQL" not in caplog.text
        rows = snapshot_rows(database, "SELECT id,status FROM public.task_students ORDER BY id")
        assert {row["id"]: row["status"] for row in rows} == {
            failed_id: "draft",
            UUID(b["taskStudentId"]): "submitted",
        }
        assert (
            snapshot_rows(
                database,
                "SELECT * FROM public.answer_records WHERE task_student_id=%s",
                (failed_id,),
            )
            == []
        )
        monkeypatch.setattr(worker_module, "finalize_attempt", real)
        worker._retry_attempts.clear()
        assert worker.run_batch() == 1


def test_worker_skips_busy_parent_without_waiting_or_touching_sessions(
    client, records, settings, database
):
    task, _paper = prepare(client, records, timing={"timeLimitMinutes": 1})
    now = [datetime.now(UTC)]
    with student_client(settings, clock=lambda: now[0]) as student:
        start(student, task)
        now[0] += timedelta(minutes=2)
        sessions = snapshot_rows(database, "SELECT * FROM auth.sessions ORDER BY id")
        with database.connect() as holder:
            holder.execute("SELECT id FROM public.tasks WHERE id=%s FOR UPDATE", (task["taskId"],))
            worker = AutoSubmitWorker(student.app.state.db, clock=lambda: now[0])
            assert worker.run_batch() == 0
        assert worker.run_batch() == 1
        assert snapshot_rows(database, "SELECT * FROM auth.sessions ORDER BY id") == sessions


def test_student_submission_and_finalizer_failures_leave_no_partial_submission(
    client, records, settings, database, monkeypatch
):
    task, paper = prepare(client, records)
    with student_client(settings) as student:
        started = start(student, task)
        real = student_service.repository.insert_answer
        calls = [0]

        def fail_after_first(conn, attempt_id, item_id, answer):
            calls[0] += 1
            if calls[0] == 2:
                raise RuntimeError("synthetic write failure")
            return real(conn, attempt_id, item_id, answer)

        monkeypatch.setattr(student_service.repository, "insert_answer", fail_after_first)
        result = submit(student, task, versions(paper))
        assert_error(result, 500, "INTERNAL_ERROR")
        assert snapshot_rows(database, "SELECT * FROM public.answer_records") == []
        row = snapshot_rows(
            database, "SELECT * FROM public.task_students WHERE id=%s", (started["taskStudentId"],)
        )[0]
        assert (
            row["status"] == "draft"
            and row["submitted_at"] is None
            and row["submission_source"] is None
        )
