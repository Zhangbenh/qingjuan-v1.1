import pytest

from app.errors import ApiError

from .recognition_support import (
    FakeProvider,
    inline_vision_result,
    recognition_settings,  # noqa: F401 -- pytest fixture
)
from .test_foundation_api import API, login
from .test_question_recognitions import read_job, run_again, upload


@pytest.fixture(autouse=True)
def supplier(client, app):
    fake = FakeProvider()
    app.state.recognitions.provider = fake
    return fake


def setup_missing(supplier):
    raw = inline_vision_result()
    raw["question"]["referenceAnswer"] = None
    raw["question"]["defaultScore"] = None
    raw["answerSource"] = "unknown"
    raw["question"]["stem"][0]["text"] = "5.观察实验，记录变化。"
    raw["question"]["options"][0]["content"][0]["text"] = "A.观察结果甲"
    supplier.results = [raw]
    return raw


def test_missing_answer_inferred_without_score_or_source_fabrication(client, app, supplier):
    login(client)
    raw = setup_missing(supplier)
    supplier.solve_hook = lambda *_: {
        "referenceAnswer": "B",
        "reason": "根据题干和选项判断B，需教师核对。",
    }
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["content"]["referenceAnswer"] == "B" and draft["defaultScore"] is None
    assert item["answerSource"] == "ai_suggested" and supplier.solve_calls == 1
    assert draft["content"]["stem"][0]["text"] == "观察实验，记录变化。"
    assert draft["content"]["options"][0]["content"][0]["text"] == "观察结果甲"
    assert (
        item["originalResult"]["question"]["stem"][0]["text"] == raw["question"]["stem"][0]["text"]
    )
    assert item["originalResult"]["question"]["referenceAnswer"] is None
    assert any("AI补充解答" in warning for warning in item["warnings"])


@pytest.mark.parametrize("mode", ["unknown", "invalid", "unavailable"])
def test_failed_extra_inference_preserves_draft_with_reason(client, app, supplier, mode):
    login(client)
    setup_missing(supplier)

    def solve(*_):
        if mode == "unavailable":
            raise ApiError("DEPENDENCY_UNAVAILABLE")
        return {
            "referenceAnswer": "Z" if mode == "invalid" else None,
            "reason": "图片条件不完整，需要教师校对。",
        }

    supplier.solve_hook = solve
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    item = job["items"][0]
    assert job["status"] == "completed" and job["draftCount"] == 1
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["content"]["referenceAnswer"] is None and item["answerSource"] == "unknown"
    assert any("答案" in warning for warning in item["warnings"])


def test_existing_answer_does_not_trigger_extra_call(client, app, supplier):
    login(client)
    job = upload(client).json()
    app.state.recognitions.run_once()
    assert read_job(client, job["id"])["status"] == "completed" and supplier.solve_calls == 0


def test_reinference_never_overwrites_existing_answer(client, app, supplier):
    login(client)
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    qid = job["items"][0]["questionId"]
    before = client.get(API + "/teacher/questions/" + qid).json()
    setup_missing(supplier)
    supplier.solve_hook = lambda *_: {
        "referenceAnswer": "B",
        "reason": "新的AI建议，人工主动采用后才保存。",
    }
    assert run_again(client, job).status_code == 202
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    after = client.get(API + "/teacher/questions/" + qid).json()
    assert after["content"]["referenceAnswer"] == before["content"]["referenceAnswer"] == "A"
    assert after["updatedAt"] == before["updatedAt"]
    assert item["latestResult"]["content"]["referenceAnswer"] == "B"
