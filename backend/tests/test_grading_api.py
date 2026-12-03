"""Real publisher grading API checks, using disposable fixture databases."""

import base64
import json
from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .grading_support import (
    answer_detail,
    confirm_grade,
    discard_draft,
    grading_path,
    grading_rows,
    prepare_grading,
    save_draft,
)
from .paper_support import create_paper, new_item
from .roster_support import snapshot_rows
from .support import ORIGIN
from .task_support import publish_ok, seed_recipient_answers
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login
from .test_student_tasks import student_client


def queue(client, task, **params):
    response = client.get(API + grading_path(task, suffix="/grading-queue"), params=params)
    assert response.status_code == 200, response.text
    assert_contract(response, "GradingQueue")
    return response.json()


def test_queue_modes_have_distinct_units_and_counts_ignore_review_filter(
    client, records, database, settings
):
    task, paper, attempts = prepare_grading(client, records, database, settings)
    student = queue(client, task)
    assert student["mode"] == "student" and len(student["items"]) == 2
    assert student["counts"] == {
        "submittedStudents": 2,
        "pendingStudents": 2,
        "gradedStudents": 0,
        "pendingAnswers": 4,
        "gradedAnswers": 6,
    }
    assert all(
        row["pendingQuestionCount"] == 2 and row["totalScore"] is None for row in student["items"]
    )
    objective = queue(client, task, mode="question", paperItemId=paper["items"][0]["paperItemId"])
    assert objective["items"] == []
    assert objective["counts"]["pendingStudents"] == 2 and objective["counts"]["gradedAnswers"] == 2
    assert objective["counts"]["pendingAnswers"] == 0
    objective_all = queue(
        client,
        task,
        mode="question",
        paperItemId=paper["items"][0]["paperItemId"],
        reviewStatus="all",
    )
    assert len(objective_all["items"]) == 2
    assert all(row["score"] == 5 and row["hasConfirmedGrade"] for row in objective_all["items"])
    assert "answerContent" not in json.dumps(objective_all) and "referenceAnswer" not in json.dumps(
        objective_all
    )
    scoped = queue(client, task, classId=attempts[0]["classId"])
    assert scoped["counts"]["submittedStudents"] == 1 and scoped["totalItems"] == 1


def test_details_use_frozen_content_and_do_not_write(client, records, database, settings):
    task, paper, attempts = prepare_grading(client, records, database, settings, with_images=True)
    before = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
    response = client.get(
        API + grading_path(task, suffix=f"/submissions/{attempts[0]['taskStudentId']}")
    )
    assert response.status_code == 200, response.text
    assert_contract(response, "SubmissionDetail")
    detail = response.json()
    assert (
        detail["questionCount"] == 5 and detail["gradedCount"] == 3 and detail["totalScore"] is None
    )
    assert [row["paperItemId"] for row in detail["answers"]] == [
        item["paperItemId"] for item in paper["items"]
    ]
    one = answer_detail(client, task, attempts[0]["answerIds"][0])
    assert one["question"] == paper["items"][0]["content"]
    assert one["question"]["referenceAnswer"] == "A" and one["answerContent"] == "A"
    assert one["student"]["number"] == "FIXTURE-001"
    assert one["gradingSource"] == "auto" and one["gradedBy"] is None
    assert snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == before


def test_answer_explanation_is_opt_in(client, records, database):
    login(client)
    explanation = "先读题中的实验条件。\n再对照观察记录。"
    paper = create_paper(
        client,
        [
            {**new_item("single"), "explanation": explanation},
            {**new_item(order=2), "explanation": " \n\t"},
        ],
    )["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: [0, None]})
    attempt = next(
        row for row in grading_rows(database, task) if row["student_id"] == records["student"]
    )
    first, second = attempt["answerIds"]
    target = API + grading_path(task, first)
    before = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
    original = answer_detail(client, task, first)
    assert client.get(target, params={"includeExplanation": "false"}).json() == original
    response = client.get(target, params={"includeExplanation": "true"})
    assert response.status_code == 200, response.text
    assert_contract(response, "TeacherAnswerDetail")
    assert response.json() == {**original, "explanation": explanation}
    assert_error(
        client.get(target, params={"includeExplanation": "1"}), 422, "VALIDATION_ERROR"
    )

    response = client.get(API + grading_path(task, second), params={"includeExplanation": "true"})
    assert response.status_code == 200, response.text
    assert_contract(response, "TeacherAnswerDetail")
    assert response.json()["explanation"] == "" and response.json()["question"]["rubric"]
    response = client.get(API + grading_path(task, suffix=f"/submissions/{attempt['taskStudentId']}"))
    assert response.status_code == 200, response.text
    assert_contract(response, "SubmissionDetail")
    assert all("explanation" not in answer for answer in response.json()["answers"])
    assert snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == before


def test_draft_null_and_confirmed_zero_are_distinct_and_confirm_clears_draft(
    client, records, database, settings
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][3]
    current = answer_detail(client, task, answer_id)
    saved = save_draft(
        client, task, answer_id, None, "尚未填分，保留评语", version=current["version"]
    )
    assert saved.status_code == 200, saved.text
    assert_contract(saved, "GradeSaveResult")
    draft = saved.json()["answer"]
    assert draft["score"] is None and draft["gradingDraft"]["score"] is None
    assert draft["gradingDraft"]["authorId"] == str(records["teacher_a"])
    assert draft["version"] == current["version"] + 1
    assert saved.json()["progress"]["pending"] == 2
    assert_error(
        confirm_grade(client, task, answer_id, 0, version=current["version"]),
        409,
        "VERSION_CONFLICT",
    )
    confirmed = confirm_grade(client, task, answer_id, 0, "确认零分", version=draft["version"])
    assert confirmed.status_code == 200, confirmed.text
    assert_contract(confirmed, "GradeSaveResult")
    result = confirmed.json()["answer"]
    assert (
        result["score"] == 0
        and result["gradingDraft"] is None
        and result["gradingSource"] == "teacher"
    )
    assert (
        result["version"] == draft["version"] + 1
        and result["answerContent"] == current["answerContent"]
    )


def test_discard_without_draft_always_fences_old_automatic_save(
    client, records, database, settings
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][4]
    old = answer_detail(client, task, answer_id)
    dropped = discard_draft(client, task, answer_id, version=old["version"])
    assert dropped.status_code == 200, dropped.text
    assert_contract(dropped, "GradeSaveResult")
    newer = dropped.json()["answer"]
    assert newer["version"] == old["version"] + 1 and newer["gradingDraft"] is None
    assert newer["score"] == old["score"] and newer["answerContent"] == old["answerContent"]
    assert_error(
        save_draft(client, task, answer_id, 4, "迟到旧草稿", version=old["version"]),
        409,
        "VERSION_CONFLICT",
    )
    twice = discard_draft(client, task, answer_id, version=newer["version"])
    assert twice.status_code == 200 and twice.json()["answer"]["version"] == newer["version"] + 1


def test_regrading_preserves_student_data_and_works_after_close(
    client, records, database, settings
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][0]
    old = answer_detail(client, task, answer_id)
    before = snapshot_rows(
        database, "SELECT id,answer_content,created_at FROM public.answer_records ORDER BY id"
    )
    response = client.post(
        API + grading_path(task, suffix="/close"), headers=headers(bootstrap(client)["csrfToken"])
    )
    assert response.status_code == 200
    changed = confirm_grade(client, task, answer_id, 4.5, "人工复核", version=old["version"])
    assert changed.status_code == 200, changed.text
    result = changed.json()["answer"]
    assert (
        result["score"] == 4.5
        and result["gradingSource"] == "teacher"
        and result["gradedBy"] == str(records["teacher_a"])
    )
    assert changed.json()["progress"]["gradedAnswers"] == 6
    same = confirm_grade(client, task, answer_id, 4.5, "人工复核", version=result["version"])
    assert same.status_code == 200 and same.json()["answer"]["version"] == result["version"] + 1
    assert (
        snapshot_rows(
            database, "SELECT id,answer_content,created_at FROM public.answer_records ORDER BY id"
        )
        == before
    )


@pytest.mark.parametrize("value", [True, "4", -1, 0.001, 5.001, 1000000])
def test_invalid_grade_number_is_rejected_before_rounding(
    client, records, database, settings, value
):
    task, _paper, attempts = prepare_grading(client, records, database, settings, both=False)
    answer_id = attempts[0]["answerIds"][4]
    old = answer_detail(client, task, answer_id)
    before = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
    assert_error(
        confirm_grade(client, task, answer_id, value, version=old["version"]),
        422,
        "VALIDATION_ERROR",
    )
    assert snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == before


def test_full_score_bound_and_forbidden_fields_do_not_change_any_grade(
    client, records, database, settings
):
    task, _paper, attempts = prepare_grading(client, records, database, settings, both=False)
    answer_id = attempts[0]["answerIds"][4]
    old = answer_detail(client, task, answer_id)
    assert_error(
        save_draft(client, task, answer_id, 5.01, version=old["version"]), 422, "SCORE_OUT_OF_RANGE"
    )
    assert_error(
        confirm_grade(client, task, answer_id, 5.01, version=old["version"]),
        422,
        "SCORE_OUT_OF_RANGE",
    )
    response = client.put(
        API + grading_path(task, answer_id, "/grade"),
        headers=headers(bootstrap(client)["csrfToken"]),
        json={
            "score": 4,
            "comment": "",
            "expectedVersion": old["version"],
            "answerContent": "篡改",
        },
    )
    assert_error(response, 422, "VALIDATION_ERROR")


def test_only_publisher_can_grade_and_task_answer_mismatch_is_hidden(
    client, records, database, settings
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][4]
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other, "fixture.teacher.b")
        assert_error(other.get(API + grading_path(task, answer_id)), 404, "RESOURCE_NOT_FOUND")
        assert_error(
            other.get(API + grading_path(task, answer_id), params={"includeExplanation": "true"}),
            404,
            "RESOURCE_NOT_FOUND",
        )
        assert_error(save_draft(other, task, answer_id, 4), 404, "RESOURCE_NOT_FOUND")
        assert_error(
            other.get(API + grading_path(task, suffix="/grading-queue")), 404, "RESOURCE_NOT_FOUND"
        )
    with student_client(settings) as student:
        assert_error(student.get(API + grading_path(task, answer_id)), 403, "FORBIDDEN")
    assert_error(client.get(API + grading_path(str(uuid4()), answer_id)), 404, "RESOURCE_NOT_FOUND")


def test_unsubmitted_draft_is_never_exposed_to_teacher_details(client, records, database, settings):
    task, _paper, attempts = prepare_grading(
        client, records, database, settings, draft_student_ids=(records["student_b"],)
    )
    draft = attempts[1]
    assert_error(
        client.get(API + grading_path(task, suffix=f"/submissions/{draft['taskStudentId']}")),
        409,
        "NOT_SUBMITTED",
    )
    assert_error(client.get(API + grading_path(task, draft["answerIds"][4])), 409, "NOT_SUBMITTED")
    assert_error(
        client.get(
            API + grading_path(task, draft["answerIds"][4]), params={"includeExplanation": "true"}
        ),
        409,
        "NOT_SUBMITTED",
    )
    assert_error(save_draft(client, task, draft["answerIds"][4], 4), 409, "NOT_SUBMITTED")
    assert queue(client, task)["counts"]["submittedStudents"] == 1
    empty_class = queue(client, task, classId=draft["classId"])
    assert empty_class["items"] == [] and empty_class["counts"]["submittedStudents"] == 0
    assert_error(
        client.get(
            API + grading_path(task, suffix="/grading-queue"),
            params={"after": draft["taskStudentId"]},
        ),
        404,
        "RESOURCE_NOT_FOUND",
    )


def test_cursor_after_and_wrap_resolve_remaining_queue_without_skipping(
    client, records, database, settings
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    first = queue(client, task, pageSize=1)
    assert first["nextCursor"] is not None
    second = queue(client, task, pageSize=1, cursor=first["nextCursor"])
    assert second["items"][0]["taskStudentId"] != first["items"][0]["taskStudentId"]
    assert second["nextCursor"] is None
    first_id = first["items"][0]["taskStudentId"]
    selected = next(row for row in attempts if row["taskStudentId"] == first_id)
    for answer_id in selected["answerIds"][3:]:
        old = answer_detail(client, task, answer_id)
        assert confirm_grade(client, task, answer_id, 5, version=old["version"]).status_code == 200
    completed = client.get(API + grading_path(task, suffix=f"/submissions/{first_id}")).json()
    assert completed["gradingStatus"] == "graded" and completed["gradedCount"] == 5
    assert completed["totalScore"] == completed["fullScore"] == 25
    after = queue(client, task, after=first_id, pageSize=1)
    assert after["items"][0]["taskStudentId"] == second["items"][0]["taskStudentId"]
    # The last pending student's anchor wraps to the remaining first item only in pending mode.
    wrapped = queue(client, task, after=second["items"][0]["taskStudentId"])
    assert len(wrapped["items"]) == 1
    end = queue(client, task, after=second["items"][0]["taskStudentId"], reviewStatus="all")
    assert end["items"] == []
    refreshed = queue(client, task, cursor=first["nextCursor"])
    assert refreshed["items"][0]["taskStudentId"] == second["items"][0]["taskStudentId"]


def test_question_after_anchor_remains_valid_after_grading_and_counts_are_scoped(
    client, records, database, settings
):
    task, paper, _attempts = prepare_grading(client, records, database, settings)
    item = paper["items"][4]["paperItemId"]
    current = queue(client, task, mode="question", paperItemId=item, pageSize=1)
    answer = current["items"][0]
    old = answer_detail(client, task, answer["answerId"])
    assert (
        confirm_grade(client, task, answer["answerId"], 4, version=old["version"]).status_code
        == 200
    )
    remaining = queue(client, task, mode="question", paperItemId=item, after=answer["answerId"])
    assert len(remaining["items"]) == 1 and remaining["items"][0]["answerId"] != answer["answerId"]
    assert (
        remaining["counts"]["pendingStudents"] == 2 and remaining["counts"]["pendingAnswers"] == 1
    )
    result = save_draft(
        client,
        task,
        remaining["items"][0]["answerId"],
        None,
        version=remaining["items"][0]["version"],
    )
    assert result.status_code == 200 and result.json()["progress"]["expected"] == 2


def test_invalid_cursor_and_scope_changes_are_rejected(client, records, database, settings):
    task, paper, attempts = prepare_grading(client, records, database, settings)
    first = queue(client, task, pageSize=1)
    url = API + grading_path(task, suffix="/grading-queue")
    for token in ["!!!", "null", "e30", first["nextCursor"] + "="]:
        assert_error(client.get(url, params={"cursor": token}), 400, "INVALID_CURSOR")
    assert_error(
        client.get(url, params={"cursor": first["nextCursor"], "reviewStatus": "all"}),
        400,
        "INVALID_CURSOR",
    )
    payload = json.loads(
        base64.urlsafe_b64decode(first["nextCursor"] + "=" * (-len(first["nextCursor"]) % 4))
    )
    for key, value in [
        ("number", "nonexistent student"),
        ("id", 123),
        ("id", []),
        ("id", {}),
        ("id", str(uuid4())),
    ]:
        altered = deepcopy(payload)
        altered[key] = value
        encoded = (
            base64.urlsafe_b64encode(
                json.dumps(altered, ensure_ascii=False, separators=(",", ":")).encode()
            )
            .decode()
            .rstrip("=")
        )
        assert_error(client.get(url, params={"cursor": encoded}), 400, "INVALID_CURSOR")
    assert_error(client.get(url, params={"after": str(uuid4())}), 404, "RESOURCE_NOT_FOUND")
    assert_error(
        client.get(
            url, params={"cursor": first["nextCursor"], "after": attempts[0]["taskStudentId"]}
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(client.get(url, params={"mode": "question"}), 422, "VALIDATION_ERROR")
    assert_error(
        client.get(url, params={"paperItemId": paper["items"][0]["paperItemId"]}),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        client.get(url, params={"classId": str(records["class_private"])}), 409, "SCOPE_CONFLICT"
    )


def test_mixed_states_count_only_submissions_and_do_not_treat_zero_or_draft_as_ungraded(
    client, records, database, settings
):
    task, paper, _attempts = prepare_grading(client, records, database, settings, extra_students=4)
    pending = queue(client, task)
    assert pending["counts"] == {
        "submittedStudents": 4,
        "pendingStudents": 3,
        "gradedStudents": 1,
        "pendingAnswers": 5,
        "gradedAnswers": 15,
    }
    assert pending["totalItems"] == 3
    all_students = queue(client, task, reviewStatus="all")
    assert len(all_students["items"]) == 4
    graded = queue(client, task, reviewStatus="graded")
    assert graded["totalItems"] == 1 and graded["items"][0]["totalScore"] == 20
    assert graded["counts"] == pending["counts"]
    blank = queue(
        client,
        task,
        mode="question",
        paperItemId=paper["items"][3]["paperItemId"],
        reviewStatus="all",
    )
    assert blank["counts"]["pendingAnswers"] == blank["counts"]["gradedAnswers"] == 2
    assert any(row["score"] == 0 and row["hasConfirmedGrade"] for row in blank["items"])
    essay = queue(client, task, mode="question", paperItemId=paper["items"][4]["paperItemId"])
    assert any(row["hasDraft"] and row["score"] is None for row in essay["items"])


def test_shared_paper_does_not_allow_cross_task_answer_reads_or_writes(
    client, records, database, settings
):
    _task, paper, attempts = prepare_grading(client, records, database, settings)
    fresh = client.get(API + f"/teacher/papers/{paper['id']}").json()
    second, _ = publish_ok(client, fresh, [records["class_a"]])
    answer_id = attempts[0]["answerIds"][4]
    before = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
    assert_error(client.get(API + grading_path(second, answer_id)), 404, "RESOURCE_NOT_FOUND")
    assert_error(
        client.get(
            API + grading_path(second, suffix=f"/submissions/{attempts[0]['taskStudentId']}")
        ),
        404,
        "RESOURCE_NOT_FOUND",
    )
    assert_error(confirm_grade(client, second, answer_id, 4), 404, "RESOURCE_NOT_FOUND")
    assert snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == before


def test_actual_draft_discard_keeps_confirmed_score_and_whole_task_progress(
    client, records, database, settings
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][0]
    original = answer_detail(client, task, answer_id)
    saved = save_draft(
        client, task, answer_id, 3.25, "拟复核，尚未确认", version=original["version"]
    )
    assert saved.status_code == 200
    assert saved.json()["answer"]["score"] == 5
    discarded = discard_draft(client, task, answer_id, version=saved.json()["answer"]["version"])
    assert discarded.status_code == 200
    assert discarded.json()["answer"]["gradingDraft"] is None
    assert discarded.json()["answer"]["version"] == original["version"] + 2
    for key in ["score", "comment", "gradedBy", "gradedAt", "gradingSource", "answerContent"]:
        assert discarded.json()["answer"][key] == original[key]
    assert discarded.json()["progress"] == saved.json()["progress"]
