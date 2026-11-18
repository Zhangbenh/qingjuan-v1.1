"""Pure quality-state transitions: no database, private images, or model requests."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.errors import ApiError
from app.modules.question_recognitions import quality_state


@pytest.fixture
def content():
    return {
        "questionType": "single",
        "subject": "科学",
        "stem": [{"type": "text", "text": "观察实验，选择正确结论。"}],
        "options": [
            {"id": "A", "content": [{"type": "text", "text": "结论甲"}]},
            {"id": "B", "content": [{"type": "text", "text": "结论乙"}]},
        ],
        "blankCount": 0,
        "referenceAnswer": "A",
        "rubric": "",
        "knowledgePointIds": [],
    }


def finding(*, message="原图与此处文字不一致。", severity="blocking"):
    return {
        "code": "TEXT_MISMATCH",
        "field": "stem.0.text",
        "message": message,
        "severity": severity,
        "regionIds": [],
    }


@pytest.mark.parametrize("severity", ["blocking", "warning"])
def test_same_content_rereview_cannot_silently_drop_open_findings(content, severity):
    previous = quality_state.checked(content, [finding(severity=severity)], [], [])
    snapshot = deepcopy(previous)
    updated = quality_state.checked(content, [], [], [], previous=previous)
    assert updated["issues"] == previous["issues"]
    assert updated["status"] == "needs_review"
    assert previous == snapshot
    if severity == "blocking":
        with pytest.raises(ApiError) as error:
            quality_state.require_confirmable(updated)
        assert error.value.code == "QUESTION_REVIEW_REQUIRED"


def test_reworded_current_blocker_covers_old_same_field_issue_without_duplication(content):
    previous = quality_state.checked(content, [finding()], [], [])
    current = finding(message="此处的实验对象与原图不一致。")
    updated = quality_state.checked(content, [current], [], [], previous=previous)
    assert len(updated["issues"]) == 1
    assert updated["issues"][0]["message"] == current["message"]
    assert len(quality_state.blocking(updated)) == 1


def test_new_warning_does_not_downgrade_previous_blocker_on_unchanged_content(content):
    previous = quality_state.checked(content, [finding()], [], [])
    updated = quality_state.checked(
        content,
        [finding(message="此处可能不一致。", severity="warning")],
        [],
        [],
        previous=previous,
    )
    assert quality_state.blocking(updated) == quality_state.blocking(previous)
    with pytest.raises(ApiError):
        quality_state.require_confirmable(updated)


def test_changed_content_with_valid_new_source_review_can_clear_previous_finding(content):
    previous = quality_state.checked(content, [finding()], [], [])
    content["stem"][0]["text"] = "已根据原图改正实验对象。"
    updated = quality_state.checked(content, [], [], [], previous=previous, reviewed=True)
    assert updated["contentHash"] != previous["contentHash"]
    assert updated["issues"] == [] and updated["status"] == "checked"
    quality_state.require_confirmable(updated)


def test_changed_content_with_failed_review_retains_known_finding_and_source_gate(content):
    previous = quality_state.checked(content, [finding()], [], [])
    content["stem"][0]["text"] = "教师尚未复核的新文字。"
    updated = quality_state.checked(content, [], [], [], previous=previous, reviewed=False)
    assert updated["status"] == "pending"
    assert {i["code"] for i in updated["issues"]} == {
        "TEXT_MISMATCH",
        "SOURCE_REVIEW_REQUIRED",
    }
    with pytest.raises(ApiError):
        quality_state.require_confirmable(updated)


def test_exact_issue_acknowledgement_is_preserved_without_reopening(content):
    previous = quality_state.checked(content, [finding()], [], [])
    previous["issues"][0]["state"] = "acknowledged"
    previous["issues"][0]["resolution"] = {"note": "已人工对照原图核实。"}
    repeated = quality_state.checked(content, [finding()], [], [], previous=previous)
    assert repeated["issues"][0]["state"] == "acknowledged"
    assert repeated["issues"][0]["resolution"] == previous["issues"][0]["resolution"]
    assert repeated["status"] == "checked"


def test_empty_rereview_preserves_same_content_teacher_audit(content):
    previous = quality_state.checked(content, [finding()], [], [])
    previous["issues"][0]["state"] = "acknowledged"
    previous["issues"][0]["resolution"] = {"note": "已人工对照原图核实。"}
    previous["sourceResolution"] = {
        "contentHash": previous["contentHash"],
        "note": "已人工核实全部原图。",
    }
    updated = quality_state.checked(content, [], [], [], previous=previous)
    assert updated["issues"] == previous["issues"]
    assert updated["sourceResolution"] == previous["sourceResolution"]
    assert updated["status"] == "checked"
    content["stem"][0]["text"] = "已经改变的题干内容。"
    changed = quality_state.checked(content, [], [], [], previous=previous)
    assert changed["issues"] == []
    assert "sourceResolution" not in changed


def overflowing(content):
    previous = quality_state.checked(content, [], [], [])
    previous["issues"] = [
        quality_state.issue(
            "TEXT_MISMATCH",
            f"stem.{i}.text",
            f"第{i}处需核对。",
            seed=str(i),
            severity="warning",
            source="model",
        )
        for i in range(65)
    ]
    previous["issues"].append(
        quality_state.issue("ANSWER_MISMATCH", "referenceAnswer", "答案不一致。", source="model")
    )
    return quality_state.project(content, previous)


def test_overflow_keeps_blockers_visible_and_adds_an_explicit_full_source_gate(content):
    projected = overflowing(content)
    assert len(projected["issues"]) == 60
    assert projected["issues"][0]["code"] == "ANSWER_MISMATCH"
    aggregate = projected["issues"][-1]
    assert aggregate["code"] == "REVIEW_ISSUES_TRUNCATED"
    assert aggregate["severity"] == "blocking" and not aggregate["requiresEdit"]
    assert quality_state.project(content, projected) == projected
    for item in projected["issues"][:-1]:
        item["state"] = "acknowledged"
    with pytest.raises(ApiError):
        quality_state.require_confirmable(quality_state.project(content, projected))


def test_overflow_gate_survives_an_empty_same_content_model_rereview(content):
    previous = overflowing(content)
    updated = quality_state.checked(content, [], [], [], previous=previous)
    assert any(i["code"] == "REVIEW_ISSUES_TRUNCATED" for i in quality_state.blocking(updated))
    with pytest.raises(ApiError):
        quality_state.require_confirmable(updated)


def test_overflow_can_be_explicitly_verified_without_recreating_it_on_projection(content):
    projected = overflowing(content)
    request = SimpleNamespace(
        expectedRevision=projected["revision"],
        issueIds=[i["id"] for i in projected["issues"]],
        confirmSource=True,
        note="已完整对照原图核实，包括超出显示上限的问题。",
    )
    resolved = quality_state.record_resolution(
        projected, projected, request, actor_id="teacher", at="2026-11-16T10:00:00Z"
    )
    updated = quality_state.project(content, resolved)
    assert updated["status"] == "checked"
    assert updated == quality_state.project(content, updated)
    quality_state.require_confirmable(updated)


def test_new_overflow_cannot_reuse_acknowledgement_of_different_hidden_findings(content):
    previous = overflowing(content)
    for item in previous["issues"]:
        item["state"] = "acknowledged"
    for i in range(3):
        previous["issues"].append(
            quality_state.issue(
                "IMAGE_MISSING", f"stem.{i}", "另有图片待核对。", source="model", seed=str(i)
            )
        )
    updated = quality_state.project(content, previous)
    assert len(updated["issues"]) == 60
    assert any(i["code"] == "REVIEW_ISSUES_TRUNCATED" for i in quality_state.blocking(updated))


@pytest.mark.parametrize("location", ["stem", "option"])
def test_machine_passed_image_still_requires_explicit_teacher_source_review(content, location):
    blocks = content["stem"] if location == "stem" else content["options"][0]["content"]
    blocks.append({"type": "image", "mediaId": "immutable-picture", "alt": "配图"})
    quality = quality_state.checked(content, [], [], [], reviewed=True)
    assert quality["reviewedContentHash"] == quality["contentHash"]
    assert quality["status"] == "needs_review"
    assert {i["code"] for i in quality_state.blocking(quality)} == {"SOURCE_REVIEW_REQUIRED"}
    assert "裁图边界" in quality["issues"][0]["message"]
    with pytest.raises(ApiError) as error:
        quality_state.require_confirmable(quality)
    assert error.value.code == "QUESTION_REVIEW_REQUIRED"


def reviewed_image(content):
    content["stem"].append({"type": "image", "mediaId": "immutable-picture", "alt": "配图"})
    quality = quality_state.checked(content, [], [], [])
    request = SimpleNamespace(
        expectedRevision=quality["revision"],
        issueIds=[],
        confirmSource=True,
        note="已对照原图检查图片完整边界、全部轴标签和比例尺。",
    )
    return quality_state.record_resolution(
        quality, quality, request, actor_id="teacher", at="2026-11-16T11:00:00Z"
    )


def test_explicit_current_teacher_image_review_clears_gate_and_survives_same_content_rerun(content):
    resolved = reviewed_image(content)
    current = quality_state.project(content, resolved)
    assert current["status"] == "checked"
    assert quality_state.blocking(current) == []
    assert current["sourceResolution"]["contentHash"] == current["contentHash"]
    quality_state.require_confirmable(current)
    repeated = quality_state.checked(content, [], [], [], previous=current)
    assert repeated["status"] == "checked"
    assert repeated["sourceResolution"] == current["sourceResolution"]


@pytest.mark.parametrize("change", ["picture", "text"])
def test_changed_picture_or_content_invalidates_teacher_image_review(content, change):
    resolved = reviewed_image(content)
    if change == "picture":
        content["stem"][-1]["mediaId"] = "new-immutable-picture"
    else:
        content["stem"][0]["text"] = "已修改实验条件，需重新核对原图。"
    current = quality_state.checked(content, [], [], [], previous=resolved, reviewed=True)
    assert current["reviewedContentHash"] == current["contentHash"]
    assert current["status"] == "needs_review"
    assert "sourceResolution" not in current
    assert {i["code"] for i in quality_state.blocking(current)} == {"SOURCE_REVIEW_REQUIRED"}
    with pytest.raises(ApiError):
        quality_state.require_confirmable(current)
