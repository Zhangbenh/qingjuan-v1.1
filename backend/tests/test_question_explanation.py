"""Question explanation is optional, frozen into paper snapshots, and absent from review fallbacks."""

import copy

from app.modules.questions.content import writable

from .grading_support import answer_detail, grading_path, grading_rows
from .paper_support import create_paper, new_item, save_body
from .question_support import create_question, question_payload
from .roster_support import request_write, snapshot_rows
from .task_support import publish_ok, seed_recipient_answers
from .test_foundation_api import API, assert_contract, assert_error, login
from .test_question_import_jobs import job, v3
from .test_question_imports import bundle, zip_bytes
from .test_question_imports import upload as v1_upload
from .test_student_tasks import student_client


def question_row(database, question_id):
    return snapshot_rows(database, "SELECT * FROM public.questions WHERE id=%s", (question_id,))[0]


def snapshot_of(database, paper_id):
    return snapshot_rows(
        database,
        "SELECT question_snapshot FROM public.paper_items WHERE paper_id=%s ORDER BY sort_order",
        (paper_id,),
    )[0]["question_snapshot"]


def save_question(client, detail, **content_changes):
    content = writable(detail["content"])
    content.pop("explanation", None)
    content.update(content_changes)
    return request_write(
        client,
        "PUT",
        f"/teacher/questions/{detail['id']}",
        {
            "content": content,
            "defaultScore": detail["defaultScore"],
            "expectedUpdatedAt": detail["updatedAt"],
        },
    )


def test_question_explanation_omits_empty_preserves_and_clears(client, database):
    login(client)
    created = create_question(client)
    assert "explanation" not in created["content"]
    assert question_row(database, created["id"])["explanation"] == ""
    assert question_row(database, created["id"])["updated_at"]

    omitted = save_question(client, created, stem=[{"type": "text", "text": "改题干不带解析"}])
    assert omitted.status_code == 200, omitted.text
    assert_contract(omitted, "QuestionDetail")
    changed = omitted.json()
    assert "explanation" not in changed["content"]
    assert question_row(database, created["id"])["explanation"] == ""

    written = save_question(client, changed, explanation="先看条件。\n再写结论。")
    assert written.status_code == 200, written.text
    assert_contract(written, "QuestionDetail")
    stored = written.json()
    assert stored["content"]["explanation"] == "先看条件。\n再写结论。"
    assert stored["updatedAt"] != changed["updatedAt"]
    assert question_row(database, created["id"])["explanation"] == "先看条件。\n再写结论。"

    kept = save_question(client, stored, stem=[{"type": "text", "text": "再次改题干"}])
    assert kept.status_code == 200, kept.text
    kept_body = kept.json()
    assert kept_body["content"]["explanation"] == "先看条件。\n再写结论。"

    same = save_question(client, kept_body, explanation="先看条件。\n再写结论。")
    assert same.status_code == 200, same.text
    assert same.json()["updatedAt"] == kept_body["updatedAt"]

    too_long = save_question(client, kept_body, explanation="解" * 10001)
    assert_error(too_long, 422, "VALIDATION_ERROR")
    assert question_row(database, created["id"])["explanation"] == "先看条件。\n再写结论。"

    cleared = save_question(client, kept_body, explanation="")
    assert cleared.status_code == 200, cleared.text
    assert "explanation" not in cleared.json()["content"]
    assert question_row(database, created["id"])["explanation"] == ""


def test_compose_prefers_question_explanation_and_freezes_the_snapshot(client, database):
    login(client)
    created = create_question(client, question_payload())
    written = save_question(client, created, explanation="题目解析\n优先")
    assert written.status_code == 200, written.text
    question = written.json()
    content = writable(question["content"])
    content["explanation"] = "写在题目内容里的解析不采用"
    item = new_item(source=question["id"], content=content, score=4)
    item["explanation"] = "卷上解析"
    paper = create_paper(client, [item])["paper"]
    assert paper["items"][0]["explanation"] == "题目解析\n优先"
    assert paper["items"][0]["explanationFromQuestion"] is True
    assert "explanation" not in paper["items"][0]["content"]
    assert snapshot_of(database, paper["id"])["explanation"] == "题目解析\n优先"
    frozen = snapshot_of(database, paper["id"])

    later = save_question(client, question, explanation="后来的解析")
    assert later.status_code == 200, later.text
    reread = client.get(API + f"/teacher/papers/{paper['id']}")
    assert reread.status_code == 200, reread.text
    assert_contract(reread, "PaperDetail")
    assert reread.json()["items"][0]["explanation"] == "题目解析\n优先"
    assert snapshot_of(database, paper["id"]) == frozen

    untouched = save_body(reread.json())
    untouched["items"][0]["explanation"] = "保存时另写的卷上解析"
    held = request_write(client, "PUT", f"/teacher/papers/{paper['id']}", untouched)
    assert held.status_code == 200, held.text
    assert held.json()["paper"]["items"][0]["explanation"] == "题目解析\n优先"
    assert held.json()["paper"]["updatedAt"] == reread.json()["updatedAt"]
    assert snapshot_of(database, paper["id"]) == frozen

    copied = request_write(
        client,
        "POST",
        f"/teacher/papers/{paper['id']}/copy",
        {"expectedUpdatedAt": reread.json()["updatedAt"]},
    )
    assert copied.status_code == 201, copied.text
    assert_contract(copied, "PaperDetail")
    assert copied.json()["items"][0]["explanation"] == "题目解析\n优先"
    assert snapshot_of(database, copied.json()["id"])["explanation"] == "题目解析\n优先"
    assert snapshot_of(database, paper["id"]) == frozen

    revised = save_body(held.json()["paper"])
    revised["items"][0]["content"]["stem"] = [{"type": "text", "text": "显式改写快照"}]
    revised["items"][0]["explanation"] = "这次也不采用卷上解析"
    selected = request_write(client, "PUT", f"/teacher/papers/{paper['id']}", revised)
    assert selected.status_code == 200, selected.text
    assert selected.json()["paper"]["items"][0]["explanation"] == "后来的解析"
    assert snapshot_of(database, paper["id"])["explanation"] == "后来的解析"
    assert snapshot_of(database, paper["id"])["stem"] == [{"type": "text", "text": "显式改写快照"}]


def test_blank_question_explanation_uses_paper_text_and_can_omit_the_key(client, database):
    login(client)
    created = create_question(client)
    spaced = save_question(client, created, explanation=" \n\t")
    assert spaced.status_code == 200, spaced.text
    question = spaced.json()
    assert question["content"]["explanation"] == " \n\t"
    item = new_item(source=question["id"], content=writable(question["content"]), score=2)
    item["explanation"] = "空白题目解析时用卷上"
    item["content"]["explanation"] = "内容字段里的解析也不采用"
    paper = create_paper(client, [item])["paper"]
    assert paper["items"][0]["explanation"] == "空白题目解析时用卷上"
    assert "explanationFromQuestion" not in paper["items"][0]
    assert snapshot_of(database, paper["id"])["explanation"] == "空白题目解析时用卷上"

    cleared_question = save_question(client, question, explanation="")
    assert cleared_question.status_code == 200, cleared_question.text
    body = save_body(paper)
    body["items"][0]["explanation"] = ""
    cleared = request_write(client, "PUT", f"/teacher/papers/{paper['id']}", body)
    assert cleared.status_code == 200, cleared.text
    assert "explanation" not in cleared.json()["paper"]["items"][0]
    assert "explanation" not in snapshot_of(database, paper["id"])


def test_review_and_grading_read_the_snapshot_not_the_question_column(
    client, records, database, settings
):
    login(client)
    created = create_question(client)
    item = new_item(source=created["id"], content=writable(created["content"]), score=2)
    paper = create_paper(client, [item])["paper"]
    assert "explanation" not in snapshot_of(database, paper["id"])
    added = save_question(client, created, explanation="题库后补的解析")
    assert added.status_code == 200, added.text
    task, _ = publish_ok(client, paper, [records["class_a"]])
    seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: [0]})
    attempt = next(
        row for row in grading_rows(database, task) if row["student_id"] == records["student"]
    )
    answer_id = attempt["answerIds"][0]
    original = answer_detail(client, task, answer_id)
    response = client.get(
        API + grading_path(task, answer_id), params={"includeExplanation": "true"}
    )
    assert response.status_code == 200, response.text
    assert_contract(response, "TeacherAnswerDetail")
    assert response.json()["explanation"] == ""
    assert response.json()["question"]["rubric"] == original["question"]["rubric"]
    assert "题库后补的解析" not in response.text

    with student_client(settings) as student:
        receipt = student.get(
            API + f"/student/tasks/{task['taskId']}/receipt",
            params={"includeResult": "true", "includeReview": "true"},
        )
    assert receipt.status_code == 200, receipt.text
    assert_contract(receipt, "StudentReceiptWithReview")
    review = receipt.json()["review"]
    assert len(review) == 1
    assert review[0]["explanation"] == original["question"]["rubric"]
    assert review[0]["explanation"] != "题库后补的解析"
    assert question_row(database, created["id"])["explanation"] == "题库后补的解析"
    assert "explanation" not in snapshot_of(database, paper["id"])


def test_old_import_packages_stay_valid_and_new_explanation_is_not_a_rubric(
    client, database
):
    login(client)
    document, assets = v3(kinds=("essay",), images=False)
    created = job(client, document, assets)
    assert created["questionCount"] == 1
    rows = snapshot_rows(database, "SELECT explanation, rubric FROM public.questions")
    assert [(row["explanation"], row["rubric"]) for row in rows] == [("", "按实验条件与记录评分。")]

    explained, explained_assets = v3(kinds=("essay",), images=False)
    explained["questions"][0]["request"]["content"]["explanation"] = "导入的解题解析"
    explained["questions"][0]["request"]["content"]["rubric"] = "评分保持独立"
    second = job(client, explained, explained_assets)
    assert second["questionCount"] == 1
    stored = snapshot_rows(
        database,
        "SELECT explanation, rubric FROM public.questions WHERE rubric=%s",
        ("评分保持独立",),
    )
    assert [(row["explanation"], row["rubric"]) for row in stored] == [("导入的解题解析", "评分保持独立")]

    legacy, legacy_assets = bundle(kinds=("essay",), images=False, version=1)
    legacy["questions"][0]["request"]["content"]["explanation"] = "旧包不能携带解析"
    assert v1_upload(client, zip_bytes(legacy, legacy_assets)).status_code == 422
    untouched = copy.deepcopy(document)
    assert "explanation" not in untouched["questions"][0]["request"]["content"]
