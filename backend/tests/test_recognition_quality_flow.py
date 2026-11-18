"""End-to-end quality gates on an isolated database; supplier output is synthetic here."""

from __future__ import annotations

from copy import deepcopy
from io import BytesIO

import pytest
from PIL import Image, ImageDraw
from psycopg.types.json import Jsonb

from app.errors import ApiError

from .knowledge_support import POINT_A
from .recognition_support import (
    FakeProvider,
    recognition_settings,  # noqa: F401 -- pytest fixture
    vision_result,
)
from .roster_support import request_write
from .test_foundation_api import API, assert_error, login
from .test_question_recognitions import read_job, run_again, upload


@pytest.fixture(autouse=True)
def supplier(client, app):
    fake = FakeProvider()
    app.state.recognitions.provider = fake
    return fake


def finding(
    content, code="TEXT_MISMATCH", field="stem.0.text", source_text="测试原图中的另一段文字"
):
    return {
        "issues": [
            {
                "code": code,
                "field": field,
                "regionIds": [],
                "message": "这一段文字需对照原图复核。",
                "severity": "blocking",
                "sourceText": source_text,
                "actualText": content["stem"][0]["text"],
            }
        ]
    }


def generated(client, app):
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    item = job["items"][0]
    response = client.get(API + "/teacher/questions/" + item["questionId"])
    assert response.status_code == 200, response.text
    return job, response.json()


def save(client, q, **kwargs):
    content = {
        k: v for k, v in q["content"].items() if k not in {"knowledgeGroups", "knowledgeTags"}
    }
    return request_write(
        client,
        "PUT",
        "/teacher/questions/" + q["id"],
        {
            "content": content,
            "defaultScore": q["defaultScore"],
            "expectedUpdatedAt": q["updatedAt"],
            **kwargs,
        },
    )


def activate(client, q):
    return request_write(
        client,
        "PATCH",
        "/teacher/questions/" + q["id"] + "/status",
        {"status": "active", "expectedUpdatedAt": q["updatedAt"]},
    )


def test_execution_success_does_not_mean_quality_success(client, app, supplier):
    login(client)
    supplier.review_hook = lambda d, m, c, r: finding(c)
    job, q = generated(client, app)
    assert job["status"] == "completed" and q["status"] == "draft"
    quality = q["recognition"]["quality"]
    assert quality["status"] == "needs_review"
    assert_error(activate(client, q), 409, "QUESTION_REVIEW_REQUIRED")
    unchanged = save(client, q)
    assert unchanged.status_code == 200
    assert unchanged.json()["recognition"]["quality"]["issues"] == quality["issues"]
    assert supplier.correct_calls == 1  # empty repair stops, instead of repeating the same request


def test_explicit_current_source_resolution_allows_confirmation(client, app, supplier):
    login(client)
    supplier.review_hook = lambda d, m, c, r: finding(c)
    _, q = generated(client, app)
    quality = q["recognition"]["quality"]
    review = {
        "expectedRevision": quality["revision"],
        "issueIds": [i["id"] for i in quality["issues"] if not i["requiresEdit"]],
        "confirmSource": True,
        "note": "已逐项对照原图，文字和图片均核对无误。",
    }
    response = save(client, q, qualityReview=review)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["updatedAt"] != q["updatedAt"]
    assert all(i["state"] != "open" for i in saved["recognition"]["quality"]["issues"])
    assert activate(client, saved).status_code == 200


def test_proven_format_error_cannot_be_acknowledged_away(client, app, supplier):
    login(client)
    _, q = generated(client, app)
    q["content"]["stem"][0]["text"] = "）17.原题号不能仅勾选跳过"
    bad = save(client, q)
    assert bad.status_code == 200, bad.text
    q = bad.json()
    quality = q["recognition"]["quality"]
    issue = next(i for i in quality["issues"] if i["requiresEdit"])
    reviewed = {
        "expectedRevision": quality["revision"],
        "issueIds": [issue["id"]],
        "confirmSource": True,
        "note": "我想直接通过，但正文没有改。",
    }
    assert_error(save(client, q, qualityReview=reviewed), 422, "INVALID_QUESTION")
    current = client.get(API + "/teacher/questions/" + q["id"]).json()
    assert current["updatedAt"] == q["updatedAt"]
    q["content"]["stem"][0]["text"] = "已清理题号的题干"
    fixed = save(client, q, qualityReview=reviewed)
    assert fixed.status_code == 200, fixed.text
    assert activate(client, fixed.json()).status_code == 200


def test_unknown_or_stale_quality_token_does_not_modify_content(client, app, supplier):
    login(client)
    job, q = generated(client, app)
    old = q["recognition"]["quality"]["revision"]
    assert run_again(client, job, mode="quality").status_code == 202
    app.state.recognitions.run_once()
    current = client.get(API + "/teacher/questions/" + q["id"]).json()
    assert current["updatedAt"] == q["updatedAt"]
    assert current["recognition"]["quality"]["revision"] != old
    response = save(
        client,
        q,
        qualityReview={
            "expectedRevision": old,
            "issueIds": [],
            "confirmSource": True,
            "note": "旧窗口核对",
        },
    )
    assert_error(response, 409, "QUALITY_REVIEW_CONFLICT")
    assert client.get(API + "/teacher/questions/" + q["id"]).json()["updatedAt"] == q["updatedAt"]


def test_only_two_local_corrections_then_keep_blocking_findings(client, app, supplier):
    login(client)
    supplier.review_hook = lambda d, m, c, r: finding(
        c, source_text=f"观察实验，第{supplier.review_calls}次局部修改"
    )
    supplier.correct_hook = lambda d, m, c, i, r: {
        "edits": [{"field": "stem.0.text", "newText": i[0]["sourceText"]}]
    }
    _, q = generated(client, app)
    assert supplier.review_calls == 3 and supplier.correct_calls == 2
    assert q["recognition"]["quality"]["status"] == "needs_review"
    assert len(q["recognition"]["quality"]["attempts"]) == 5
    assert_error(activate(client, q), 409, "QUESTION_REVIEW_REQUIRED")


def test_review_failure_preserves_draft_and_does_not_retry_billing(client, app, supplier):
    login(client)
    supplier.review_hook = lambda *_: (_ for _ in ()).throw(ApiError("DEPENDENCY_UNAVAILABLE"))
    _, q = generated(client, app)
    assert q["status"] == "draft" and q["recognition"]["quality"]["status"] == "pending"
    assert supplier.review_calls == 1 and supplier.correct_calls == 0
    assert_error(activate(client, q), 409, "QUESTION_REVIEW_REQUIRED")
    old = q["recognition"]["quality"]
    response = save(
        client,
        q,
        qualityReview={
            "expectedRevision": old["revision"],
            "issueIds": [],
            "confirmSource": True,
            "note": "服务不可用，已人工逐项核对原图。",
        },
    )
    assert response.status_code == 200, response.text
    assert activate(client, response.json()).status_code == 200


def test_source_number_differences_do_not_trigger_repair_or_repeat_review(client, app, supplier):
    login(client)
    supplier.review_hook = lambda d, m, c, r: finding(
        c, source_text="（ ）17." + c["stem"][0]["text"]
    )
    _, q = generated(client, app)
    assert supplier.review_calls == 1 and supplier.correct_calls == 0
    attempts = q["recognition"]["quality"]["attempts"]
    assert len(attempts) == 1
    assert all(
        i["severity"] == "warning"
        for i in q["recognition"]["quality"]["issues"]
        if i["code"] != "SOURCE_REVIEW_REQUIRED"
    )


def test_quality_run_keeps_teacher_edits_and_skips_recognition_and_knowledge(client, app, supplier):
    login(client)
    job, q = generated(client, app)
    q["content"]["stem"][0]["text"] = "教师自己保存的文字"
    saved = save(client, q)
    assert saved.status_code == 200
    q = saved.json()
    before = (supplier.calls, supplier.match_calls, supplier.solve_calls)
    supplier.review_hook = lambda d, m, c, r: finding(c, source_text="AI局部建议，不能直接覆盖")
    supplier.correct_hook = lambda d, m, c, i, r: {
        "edits": [{"field": "stem.0.text", "newText": "AI局部建议，不能直接覆盖"}]
    }
    latest_job = read_job(client, job["id"])
    assert run_again(client, latest_job, mode="quality").status_code == 202
    app.state.recognitions.run_once()
    actual = client.get(API + "/teacher/questions/" + q["id"]).json()
    assert actual["content"] == q["content"] and actual["updatedAt"] == q["updatedAt"]
    assert (supplier.calls, supplier.match_calls, supplier.solve_calls) == before
    assert (
        actual["recognition"]["latestResult"]["content"]["stem"][0]["text"]
        == "AI局部建议，不能直接覆盖"
    )
    assert (
        actual["recognition"]["quality"]["contentHash"]
        != actual["recognition"]["suggestedQuality"]["contentHash"]
    )
    assert_error(activate(client, actual), 409, "QUESTION_REVIEW_REQUIRED")


def test_late_quality_result_cannot_certify_new_teacher_content(client, app, supplier):
    login(client)
    job, q = generated(client, app)
    invoked = False

    def reviewer(data, mime, content, regions):
        nonlocal invoked
        if not invoked:
            invoked = True
            changed = deepcopy(q)
            changed["content"]["stem"][0]["text"] = "网络调用期间教师的新内容"
            response = save(client, changed)
            assert response.status_code == 200, response.text
        return {"issues": []}

    supplier.review_hook = reviewer
    assert run_again(client, job, mode="quality").status_code == 202
    app.state.recognitions.run_once()
    actual = client.get(API + "/teacher/questions/" + q["id"]).json()
    assert actual["content"]["stem"][0]["text"] == "网络调用期间教师的新内容"
    assert actual["recognition"]["quality"]["status"] == "pending"
    assert_error(activate(client, actual), 409, "QUESTION_REVIEW_REQUIRED")


def test_broken_source_mapping_cannot_bypass_quality_gate(client, app, database):
    login(client)
    job, q = generated(client, app)
    with database.connect() as conn:
        stored = conn.execute(
            "SELECT items FROM question_recognition_jobs WHERE id=%s", (job["id"],)
        ).fetchone()["items"]
        stored[0]["itemKey"] = "inconsistent-source"
        conn.execute(
            "UPDATE question_recognition_jobs SET items=%s WHERE id=%s",
            (Jsonb(stored), job["id"]),
        )
    assert_error(activate(client, q), 503, "DEPENDENCY_UNAVAILABLE")
    assert_error(save(client, q), 503, "DEPENDENCY_UNAVAILABLE")
    with database.connect() as conn:
        actual = conn.execute(
            "SELECT status,updated_at FROM questions WHERE id=%s", (q["id"],)
        ).fetchone()
        assert actual["status"] == "draft"
        assert actual["updated_at"].isoformat().replace("+00:00", "Z") == q["updatedAt"]


def test_quality_crop_proposal_preserves_actual_picture_evidence_and_uncertainty(
    client, app, supplier
):
    login(client)
    source = Image.new("RGB", (240, 120), "white")
    ImageDraw.Draw(source).rectangle((70, 30, 160, 90), fill="#2378a0")
    output = BytesIO()
    source.save(output, format="PNG")
    source.close()
    recognized = vision_result()
    recognized["visualObservations"] = [
        {"id": "obs-1", "location": "stem", "text": "疑似正在调节器材，操作尚不确定。"}
    ]
    supplier.results = [recognized]
    supplier.match_hook = lambda text, candidates: {
        "suggestions": [
            {
                "pointId": str(POINT_A),
                "reason": "视觉观察确认操作为对光。",
                "evidenceId": "visual:obs-1",
            }
        ]
    }
    response = upload(client, images=[output.getvalue()])
    assert response.status_code == 201, response.text
    app.state.recognitions.run_once()
    job = read_job(client, response.json()["id"])
    item = job["items"][0]
    question = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    old_observations = deepcopy(item["visualObservations"])
    old_suggestions = deepcopy(item["suggestions"])
    old_diagnostics = deepcopy(item["knowledgeDiagnostics"])
    assert old_observations and old_suggestions and old_diagnostics
    old_media_id = question["content"]["stem"][1]["mediaId"]
    assert old_observations[0]["mediaIds"] == [old_media_id]
    before_match_calls = supplier.match_calls

    def reviewer(data, mime, content, regions):
        if content["stem"][1]["mediaId"] != old_media_id:
            return {"issues": []}
        return {
            "issues": [
                {
                    "code": "IMAGE_TRUNCATED",
                    "field": "stem.1",
                    "regionIds": [],
                    "message": "隔离夹具强制生成新的候选裁图，仅供教师选择。",
                    "severity": "blocking",
                    "sourceText": None,
                    "actualText": None,
                }
            ]
        }

    supplier.review_hook = reviewer
    supplier.correct_hook = lambda data, mime, content, issues, regions: {
        "edits": [
            {
                "field": "stem.1",
                "regionId": next(r["id"] for r in regions if r["kind"] == "candidate"),
            }
        ]
    }
    assert run_again(client, job, mode="quality").status_code == 202
    app.state.recognitions.run_once()
    current = client.get(API + "/teacher/questions/" + question["id"]).json()
    recognition = current["recognition"]
    assert current["content"] == question["content"]
    assert current["updatedAt"] == question["updatedAt"]
    assert recognition["latestResult"]["content"]["stem"][1]["mediaId"] != old_media_id
    assert recognition["visualObservations"] == old_observations
    assert recognition["suggestions"] == old_suggestions
    assert recognition["knowledgeDiagnostics"] == old_diagnostics
    assert supplier.match_calls == before_match_calls
    actual_codes = {i["code"] for i in recognition["quality"]["issues"]}
    assert {"VISUAL_EVIDENCE_UNCERTAIN", "KNOWLEDGE_CERTAINTY_OVERSTATED"} <= actual_codes
    proposal_codes = {i["code"] for i in recognition["suggestedQuality"]["issues"]}
    assert "VISUAL_EVIDENCE_UNCERTAIN" not in proposal_codes
    assert "KNOWLEDGE_CERTAINTY_OVERSTATED" not in proposal_codes
