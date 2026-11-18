"""Real task, draft and source transactions on disposable PostgreSQL with a fake supplier."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.errors import ApiError
from app.modules.auth.service import utcnow
from app.modules.questions.content import writable

from .question_support import image_bytes
from .recognition_support import BOOK_ID, FakeProvider, vision_result
from .roster_support import request_write, snapshot_rows
from .support import ORIGIN
from .test_foundation_api import API, assert_contract, bootstrap, headers, login


@pytest.fixture
def settings(settings, tmp_path):
    return replace(settings, recognition_root=tmp_path / "recognitions", recognition_archived=False)


@pytest.fixture(autouse=True)
def supplier(client, app):
    # The app lifespan has already started unconfigured; tests advance work deterministically.
    fake = FakeProvider()
    app.state.recognitions.provider = fake
    return fake


def upload(client, *, request_id=None, images=None, subject="科学", book_id=BOOK_ID):
    response = client.post(
        API + "/teacher/question-recognitions",
        headers=headers(bootstrap(client)["csrfToken"]),
        data={"requestId": str(request_id or uuid4()), "subject": subject, "bookId": str(book_id)},
        files=[
            ("files", (f"图{index + 1}.png", data, "image/png"))
            for index, data in enumerate(images or [image_bytes(size=(8, 6))])
        ],
    )
    assert_contract(
        response, "RecognitionJobDetail" if response.status_code in {200, 201} else "ErrorResponse"
    )
    return response


def read_job(client, job_id):
    response = client.get(API + "/teacher/question-recognitions/" + str(job_id))
    assert response.status_code == 200, response.text
    assert_contract(response, "RecognitionJobDetail")
    return response.json()


def run_again(client, job, *, mode="recognize", request_id=None, keys=None):
    body = {
        "requestId": str(request_id or uuid4()),
        "mode": mode,
        "expectedUpdatedAt": job["updatedAt"],
    }
    if keys is not None:
        body["itemKeys"] = keys
    return request_write(client, "POST", f"/teacher/question-recognitions/{job['id']}/runs", body)


def count_questions(database):
    return snapshot_rows(database, "SELECT count(*) AS n FROM public.questions")[0]["n"]


def test_upload_creates_no_question_then_worker_draft_same_id_confirm_and_replay(
    client, app, database, supplier
):
    login(client)
    request_id = uuid4()
    original = image_bytes(size=(8, 6))
    response = upload(client, request_id=request_id, images=[original])
    assert response.status_code == 201, response.text
    first = response.json()
    assert first["status"] == "queued" and first["totalImages"] == 1
    assert count_questions(database) == 0
    source = client.get(first["items"][0]["sourceUrl"])
    assert source.status_code == 200 and source.content == original
    assert source.headers["x-content-type-options"] == "nosniff"
    assert app.state.recognitions.run_once() == 1
    job = read_job(client, first["id"])
    assert job["status"] == "completed" and job["draftCount"] == 1
    item = job["items"][0]
    question_id = item["questionId"]
    assert item["suggestions"]
    draft = client.get(API + "/teacher/questions/" + question_id).json()
    assert draft["status"] == "draft" and draft["recognition"]["jobId"] == job["id"]
    assert draft["content"]["knowledgePointIds"] and draft["defaultScore"] == 2.5
    media_id = draft["content"]["stem"][1]["mediaId"]
    assert client.get(API + "/media/" + media_id + "/content").content == original
    # Empty machine findings do not certify a crop's completeness. The teacher
    # explicitly records the original-image check before making it usable.
    blocked = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + question_id + "/status",
        {"status": "active", "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert (
        blocked.status_code == 409 and blocked.json()["error"]["code"] == "QUESTION_REVIEW_REQUIRED"
    )
    saved = request_write(
        client,
        "PUT",
        "/teacher/questions/" + question_id,
        {
            "content": writable(draft["content"]),
            "defaultScore": draft["defaultScore"],
            "expectedUpdatedAt": draft["updatedAt"],
            "qualityReview": {
                "expectedRevision": draft["recognition"]["quality"]["revision"],
                "issueIds": [],
                "confirmSource": True,
                "note": "已对照夹具原图核对完整边界、标注与比例尺。",
            },
        },
    )
    assert saved.status_code == 200, saved.text
    draft = saved.json()
    confirmed = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + question_id + "/status",
        {"status": "active", "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["id"] == question_id
    again = upload(client, request_id=request_id, images=[original])
    assert again.status_code == 200 and again.json()["id"] == job["id"]
    assert count_questions(database) == 1 and supplier.calls == 1
    assert read_job(client, job["id"])["activeCount"] == 1


@pytest.mark.parametrize("kind", ["single", "multiple", "judge", "blank", "essay"])
def test_five_type_recognition_roundtrip(client, app, supplier, kind):
    login(client)
    result = vision_result(kind)
    if kind != "blank":
        result["question"]["blankCount"] = None
    supplier.results = [result]
    response = upload(client)
    assert response.status_code == 201, response.text
    app.state.recognitions.run_once()
    job = read_job(client, response.json()["id"])
    assert job["status"] == "completed", job
    draft = client.get(API + "/teacher/questions/" + job["items"][0]["questionId"]).json()
    assert draft["content"]["questionType"] == kind and draft["status"] == "draft"
    assert draft["content"]["blankCount"] == (2 if kind == "blank" else 0)


@pytest.mark.parametrize("kind", [None, "blank"])
def test_incomplete_score_answer_type_preserved_null(client, app, supplier, kind):
    login(client)
    result = vision_result()
    result["question"].update(
        questionType=kind, referenceAnswer=None, blankCount=None, defaultScore=None
    )
    supplier.results = [result]
    response = upload(client)
    app.state.recognitions.run_once()
    job = read_job(client, response.json()["id"])
    assert job["status"] == "completed", job
    draft = client.get(API + "/teacher/questions/" + job["items"][0]["questionId"]).json()
    assert (
        draft["defaultScore"] is None
        and draft["content"]["questionType"] == kind
        and draft["content"]["referenceAnswer"] is None
        and draft["content"]["blankCount"] is None
    )
    failed = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + draft["id"] + "/status",
        {"status": "active", "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert failed.status_code == 422


def test_request_conflict_and_teacher_student_isolation(client, app, records):
    login(client)
    request_id = uuid4()
    first = upload(client, request_id=request_id).json()
    conflict = upload(client, request_id=request_id, images=[image_bytes(size=(9, 7))])
    assert conflict.status_code == 409
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other, "fixture.teacher.b")
        assert other.get(API + "/teacher/question-recognitions/" + first["id"]).status_code == 404
        assert other.get(first["items"][0]["sourceUrl"]).status_code == 404
        student = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)
        try:
            login(student, "fixture.student")
            assert student.get(API + "/teacher/question-recognitions").status_code == 403
        finally:
            student.close()


@pytest.mark.parametrize(
    ("evidence", "expected_source"),
    [
        (None, "ai_suggested"),
        ("根据观察结果可知A正确。", "ai_suggested"),
        ("请选择正确答案：A与B中哪个符合实验结果？", "ai_suggested"),
        ("答案：B", "ai_suggested"),
        ("参考答案：A", "extracted"),
        ("【答案】A", "extracted"),
    ],
)
def test_printed_answer_claim_requires_explicit_matching_evidence(
    client, app, supplier, evidence, expected_source
):
    login(client)
    raw = vision_result()
    raw.update(answerSource="extracted", answerEvidence=evidence)
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["status"] == "succeeded" and item["answerSource"] == expected_source
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["content"]["referenceAnswer"] == "A"
    assert item["originalResult"]["answerSource"] == "extracted"
    assert item["originalResult"]["answerEvidence"] == evidence
    assert "answerEvidence" not in draft["content"]
    if expected_source == "ai_suggested":
        assert any("未核实原图" in warning for warning in item["warnings"])


@pytest.mark.parametrize(
    ("kind", "evidence"),
    [
        ("multiple", "【答案】B、A"),
        ("judge", "正确答案：正确"),
        ("blank", "参考答案：温度；质量"),
        ("essay", "参考答案：观察并记录变化。"),
    ],
)
def test_printed_answer_evidence_preserves_structured_answer_types(
    client, app, supplier, kind, evidence
):
    login(client)
    raw = vision_result(kind)
    raw.update(answerSource="extracted", answerEvidence=evidence)
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["status"] == "succeeded" and item["answerSource"] == "extracted"
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["content"]["referenceAnswer"] == raw["question"]["referenceAnswer"]


def test_missing_answer_never_claims_printed_or_suggested_source(client, app, supplier):
    login(client)
    raw = vision_result()
    raw["question"]["referenceAnswer"] = None
    raw.update(answerSource="extracted", answerEvidence="参考答案：A")
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["status"] == "succeeded" and item["answerSource"] == "unknown"
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["content"]["referenceAnswer"] is None and draft["status"] == "draft"


def test_unplaced_figure_stays_visible_as_warning_without_guessing_placement(
    client, app, supplier, database
):
    login(client)
    raw = vision_result()
    raw["question"]["stem"] = raw["question"]["stem"][:1]
    raw.update(
        answerSource="extracted",
        warnings=[f"模型疑点{index}" for index in range(30)],
    )
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["status"] == "succeeded"
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["content"]["stem"] == raw["question"]["stem"]
    assert draft["content"]["options"] == raw["question"]["options"]
    assert snapshot_rows(database, "SELECT count(*) AS n FROM public.media_files")[0]["n"] == 0
    assert any("figure-1" in warning and "未自动加入" in warning for warning in item["warnings"])
    assert any("未核实原图" in warning for warning in item["warnings"])
    assert item["originalResult"]["regions"] and len(item["warnings"]) <= 30


def test_option_figure_uses_explicit_position_and_preserves_interleaved_text(client, app, supplier):
    login(client)
    raw = vision_result()
    raw["question"]["stem"] = raw["question"]["stem"][:1]
    raw["question"]["options"][0]["content"] = [
        {"type": "text", "text": "选项图前说明"},
        {"type": "image", "regionId": "figure-1", "alt": "选项A原图"},
        {"type": "text", "text": "选项图后说明"},
    ]
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["content"]["stem"] == raw["question"]["stem"]
    option_blocks = draft["content"]["options"][0]["content"]
    assert [block["type"] for block in option_blocks] == ["text", "image", "text"]
    assert option_blocks[0]["text"] == "选项图前说明"
    assert option_blocks[2]["text"] == "选项图后说明"
    image = client.get(API + "/media/" + option_blocks[1]["mediaId"] + "/content")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    assert not any("未自动加入" in warning for warning in item["warnings"])


def test_failure_partial_progress_and_manual_retry(client, app, supplier, database):
    login(client)
    supplier.results = [ApiError("DEPENDENCY_UNAVAILABLE"), vision_result()]
    job = upload(client, images=[image_bytes(size=(8, 6)), image_bytes(size=(9, 7))]).json()
    app.state.recognitions.run_once()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert (
        job["status"] == "partially_failed" and job["failedImages"] == 1 and job["draftCount"] == 1
    )
    assert count_questions(database) == 1
    retry = run_again(client, job, mode="retry_failed")
    assert retry.status_code == 202, retry.text
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert (
        job["status"] == "completed" and job["draftCount"] == 2 and count_questions(database) == 2
    )


def test_rerun_retains_teacher_edits_and_request_replay(client, app, supplier, database):
    login(client)
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    qid = job["items"][0]["questionId"]
    draft = client.get(API + "/teacher/questions/" + qid).json()
    content = {
        k: v for k, v in draft["content"].items() if k not in {"knowledgeTags", "knowledgeGroups"}
    }
    content["stem"][0]["text"] = "教师已经修改，保留此内容。"
    saved = request_write(
        client,
        "PUT",
        "/teacher/questions/" + qid,
        {"content": content, "defaultScore": 4, "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert saved.status_code == 200, saved.text
    # Saving teacher content also rebases the job's quality metadata. Use the
    # latest job token rather than bypassing that optimistic concurrency check.
    job = read_job(client, job["id"])
    request_id = uuid4()
    queued = run_again(client, job, request_id=request_id)
    assert queued.status_code == 202
    replay = run_again(client, job, request_id=request_id)
    assert replay.status_code == 202
    app.state.recognitions.run_once()
    current = client.get(API + "/teacher/questions/" + qid).json()
    assert current["content"]["stem"][0]["text"] == "教师已经修改，保留此内容。"
    assert (
        current["defaultScore"] == 4
        and current["recognition"]["latestResult"]["defaultScore"] == 2.5
    )
    assert count_questions(database) == 1 and supplier.calls == 2


def test_deleted_draft_tombstone_blocks_rerun(client, app, database):
    login(client)
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    question = client.get(API + "/teacher/questions/" + job["items"][0]["questionId"]).json()
    deleted = client.delete(
        API + "/teacher/questions/" + question["id"],
        params={"expectedUpdatedAt": question["updatedAt"]},
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert deleted.status_code == 200, deleted.text
    job = read_job(client, job["id"])
    assert job["items"][0]["status"] == "discarded"
    assert run_again(client, job).status_code == 409
    assert app.state.recognitions.run_once() == 0 and count_questions(database) == 0


def test_recommendation_failure_retains_draft_without_points(client, app, supplier):
    login(client)
    supplier.match_hook = lambda *_: (_ for _ in ()).throw(ApiError("DEPENDENCY_UNAVAILABLE"))
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert job["status"] == "completed" and job["items"][0]["warnings"]
    draft = client.get(API + "/teacher/questions/" + job["items"][0]["questionId"]).json()
    assert draft["content"]["knowledgePointIds"] == []


@pytest.mark.parametrize(
    "bad",
    ["multiple_questions", "bad_coordinate", "unknown_region", "duplicate_options", "bad_json"],
)
def test_invalid_model_result_never_creates_question(client, app, supplier, database, bad):
    login(client)
    result = vision_result()
    if bad == "multiple_questions":
        result.update(singleQuestion=False, unsupportedReason="图片包含多题")
    elif bad == "bad_coordinate":
        result["regions"][0]["bbox"] = [-1, 0, 1, 1]
    elif bad == "unknown_region":
        result["question"]["stem"][1]["regionId"] = "absent"
    elif bad == "duplicate_options":
        result["question"]["options"][1]["id"] = "A"
    else:
        result = {"garbage": "not a recognized question"}
    supplier.results = [result]
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert job["status"] == "failed" and job["items"][0]["error"] and count_questions(database) == 0


def test_disabled_owner_after_model_response_cannot_create_draft(
    client, app, supplier, database, records
):
    login(client)
    upload(client)

    def disable():
        with database.connect() as conn:
            conn.execute(
                "UPDATE public.users SET status='disabled' WHERE id=%s", (records["teacher_a"],)
            )

    supplier.recognize_hook = disable
    app.state.recognitions.run_once()
    assert count_questions(database) == 0
    assert (
        snapshot_rows(database, "SELECT status FROM public.question_recognition_jobs")[0]["status"]
        == "failed"
    )


def test_stale_run_cannot_overwrite_newer_task(client, app, supplier, database):
    login(client)
    job = upload(client).json()

    def advance():
        with database.connect() as conn:
            conn.execute(
                "UPDATE public.question_recognition_jobs SET run_id=%s WHERE id=%s",
                (uuid4(), UUID(job["id"])),
            )

    supplier.recognize_hook = advance
    app.state.recognitions.run_once()
    assert count_questions(database) == 0


def test_expired_lease_reports_interruption_without_provider_rebilling(
    client, app, supplier, database
):
    login(client)
    job = upload(client).json()
    claimed = app.state.recognitions._claim()
    assert claimed
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.question_recognition_jobs SET lease_expires_at=%s WHERE id=%s",
            (utcnow() - timedelta(seconds=1), UUID(job["id"])),
        )
    assert app.state.recognitions.run_once() == 0
    job = read_job(client, job["id"])
    assert job["status"] == "failed" and supplier.calls == 0
    assert job["items"][0]["error"]["code"] == "INTERRUPTED"


def test_not_configured_explicitly_but_other_business_still_works(client, app, supplier):
    login(client)
    supplier.configured = False
    response = upload(client)
    assert (
        response.status_code == 503
        and response.json()["error"]["code"] == "RECOGNITION_NOT_CONFIGURED"
    )
    listing = client.get(API + "/teacher/question-recognitions")
    assert listing.status_code == 200 and not listing.json()["service"]["configured"]
    assert client.get(API + "/teacher/questions").status_code == 200


@pytest.mark.parametrize("point_id", [[], {}, "not-in-the-catalog"])
def test_malformed_recommendation_does_not_lose_successful_recognition(
    client, app, supplier, point_id
):
    login(client)
    supplier.match_hook = lambda *_: {
        "suggestions": [{"pointId": point_id, "reason": "解释", "evidence": "观察实验"}]
    }
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert job["status"] == "completed" and job["draftCount"] == 1
    question = client.get(API + "/teacher/questions/" + job["items"][0]["questionId"]).json()
    assert question["content"]["knowledgePointIds"] == [] and job["items"][0]["warnings"]


def test_reinference_binds_old_question_token_before_teacher_save(client, app, supplier):
    login(client)
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    qid = job["items"][0]["questionId"]
    original = client.get(API + "/teacher/questions/" + qid).json()
    assert run_again(client, job).status_code == 202
    saved = []

    def teacher_edit():
        content = {
            k: v
            for k, v in original["content"].items()
            if k not in {"knowledgeTags", "knowledgeGroups"}
        }
        content["stem"][0]["text"] = "教师在AI执行期间保存的新题干。"
        response = request_write(
            client,
            "PUT",
            "/teacher/questions/" + qid,
            {"content": content, "defaultScore": 4, "expectedUpdatedAt": original["updatedAt"]},
        )
        assert response.status_code == 200, response.text
        saved.append(response.json())

    supplier.recognize_hook = teacher_edit
    app.state.recognitions.run_once()
    question = client.get(API + "/teacher/questions/" + qid).json()
    assert question["updatedAt"] == saved[0]["updatedAt"]
    assert question["recognition"]["basedOnUpdatedAt"] == original["updatedAt"]
    assert question["recognition"]["basedOnUpdatedAt"] != question["updatedAt"]


@pytest.mark.parametrize("stem", [[], [{"type": "text", "text": "  \n  "}]])
def test_wholly_empty_model_output_creates_no_shell_question(client, app, supplier, database, stem):
    login(client)
    result = vision_result(images=False)
    result["question"].update(stem=stem, questionType=None, referenceAnswer=None, defaultScore=None)
    supplier.results = [result]
    job = upload(client).json()
    app.state.recognitions.run_once()
    assert read_job(client, job["id"])["status"] == "failed" and count_questions(database) == 0


def test_knowledge_rerun_only_suggests_and_never_rewrites_question(client, app, supplier):
    login(client)
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    qid = job["items"][0]["questionId"]
    before = client.get(API + "/teacher/questions/" + qid).json()
    assert run_again(client, job, mode="knowledge").status_code == 202
    app.state.recognitions.run_once()
    after = client.get(API + "/teacher/questions/" + qid).json()
    assert supplier.calls == 1 and supplier.match_calls == 2
    assert before["content"] == after["content"] and before["updatedAt"] == after["updatedAt"]


def test_source_file_missing_is_explicit_failure(client, app, settings, database):
    login(client)
    job = upload(client).json()
    for file in settings.recognition_root.rglob("*.normalized.*"):
        file.unlink()
    app.state.recognitions.run_once()
    assert read_job(client, job["id"])["status"] == "failed" and count_questions(database) == 0


def test_crop_write_failure_rolls_back_draft_and_metadata(client, app, monkeypatch, database):
    from app.modules.question_recognitions import service as service_module

    login(client)
    job = upload(client).json()
    monkeypatch.setattr(
        service_module.media_storage,
        "store_original",
        lambda *_: (_ for _ in ()).throw(OSError("disk failed")),
    )
    app.state.recognitions.run_once()
    assert read_job(client, job["id"])["status"] == "failed" and count_questions(database) == 0
    assert snapshot_rows(database, "SELECT count(*) AS n FROM public.media_files")[0]["n"] == 0


def test_actual_upload_size_and_duplicate_form_metadata(client, app, settings):
    login(client)
    too_many = upload(client, images=[image_bytes()] * 11)
    assert too_many.status_code == 422
    too_large = upload(client, images=[b"x" * (settings.recognition_max_file_bytes + 1)])
    assert too_large.status_code == 413
    invalid = client.post(
        API + "/teacher/question-recognitions",
        headers=headers(bootstrap(client)["csrfToken"]),
        files=[
            ("files", ("a.png", image_bytes(), "image/png")),
            ("requestId", (None, str(uuid4()))),
            ("requestId", (None, str(uuid4()))),
            ("subject", (None, "科学")),
            ("bookId", (None, str(BOOK_ID))),
        ],
    )
    assert invalid.status_code == 422


def test_exif_original_kept_and_model_uses_correct_normalized_coordinates(client, app, supplier):
    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    image = Image.new("RGB", (8, 4), (40, 80, 120))
    exif = Image.Exif()
    exif[274] = 6
    image.save(buffer, format="JPEG", exif=exif)
    original = buffer.getvalue()
    seen = []
    original_method = supplier.recognize

    def inspect_normalized(data, mime):
        with Image.open(BytesIO(data)) as normalized:
            seen.append(normalized.size)
        return original_method(data, mime)

    supplier.recognize = inspect_normalized
    login(client)
    job = upload(client, images=[original]).json()
    assert client.get(job["items"][0]["sourceUrl"]).content == original
    app.state.recognitions.run_once()
    assert read_job(client, job["id"])["status"] == "completed" and seen == [(4, 8)]


def test_run_rejects_invalid_calendar_token(client):
    login(client)
    job = upload(client).json()
    response = request_write(
        client,
        "POST",
        f"/teacher/question-recognitions/{job['id']}/runs",
        {
            "requestId": str(uuid4()),
            "mode": "recognize",
            "expectedUpdatedAt": "2026-99-99T00:00:00Z",
        },
    )
    assert response.status_code == 422


def test_invalid_shape_keeps_original_ai_diagnostics_without_a_question(
    client, app, supplier, database
):
    login(client)
    raw = {"wrongShape": "原图识别返回了不符合结构的内容"}
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    result = read_job(client, job["id"])
    assert result["status"] == "failed" and count_questions(database) == 0
    assert result["items"][0]["originalResult"] == raw and result["items"][0]["error"]


def test_concurrent_same_request_creates_one_task(client, app, database):
    from concurrent.futures import ThreadPoolExecutor

    from app.modules.question_recognitions.schemas import CreateRequest

    login(client)
    model = CreateRequest.model_validate(
        {"requestId": str(uuid4()), "subject": "科学", "bookId": str(BOOK_ID)}
    )
    token = bootstrap(client)["csrfToken"]
    cookie = client.cookies.get("qj_session")

    def create():
        return app.state.recognitions.create(cookie, token, model, [("a.png", image_bytes())])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: create(), range(2)))
    assert results[0][0]["id"] == results[1][0]["id"] and sorted(r[1] for r in results) == [
        False,
        True,
    ]
    assert (
        snapshot_rows(database, "SELECT count(*) AS n FROM public.question_recognition_jobs")[0][
            "n"
        ]
        == 1
    )


def test_item_commit_success_response_lost_recovers_from_atomic_mapping(
    client, app, database, monkeypatch
):
    from contextlib import contextmanager

    login(client)
    request_id = uuid4()
    job = upload(client, request_id=request_id).json()
    original = app.state.db.transaction
    raised = []

    @contextmanager
    def lost_ack():
        with original() as connection:
            yield connection
            wrote_item = connection.execute(
                "SELECT EXISTS(SELECT 1 FROM public.question_recognition_jobs WHERE status='completed') AS yes"
            ).fetchone()["yes"]
        if wrote_item and not raised:
            raised.append(True)
            raise OSError("synthetic lost commit acknowledgement")

    monkeypatch.setattr(app.state.db, "transaction", lost_ack)
    app.state.recognitions.run_once()
    result = read_job(client, job["id"])
    assert (
        result["status"] == "completed"
        and result["items"][0]["questionId"]
        and count_questions(database) == 1
    )
    replay = upload(client, request_id=request_id)
    assert (
        replay.status_code == 200
        and replay.json()["items"][0]["questionId"] == result["items"][0]["questionId"]
    )


def test_middle_database_failure_rolls_back_then_same_item_retries_safely(
    client, app, database, monkeypatch
):
    from app.modules.question_recognitions import repository

    login(client)
    job = upload(client).json()
    original = repository.update_items
    failed = []

    def fail_after_create(conn, job_id, items, **kwargs):
        if (
            not failed
            and conn.execute("SELECT count(*) AS n FROM public.questions").fetchone()["n"]
        ):
            failed.append(True)
            raise OSError("synthetic write failure before job mapping")
        return original(conn, job_id, items, **kwargs)

    monkeypatch.setattr(repository, "update_items", fail_after_create)
    app.state.recognitions.run_once()
    result = read_job(client, job["id"])
    assert result["status"] == "failed" and count_questions(database) == 0
    assert snapshot_rows(database, "SELECT count(*) AS n FROM public.media_files")[0]["n"] == 0
    assert run_again(client, result, mode="retry_failed").status_code == 202
    app.state.recognitions.run_once()
    assert read_job(client, job["id"])["status"] == "completed" and count_questions(database) == 1
