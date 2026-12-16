"""Fixed subject catalog: writes reject anything outside it; filters do not."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.papers.schemas import Metadata, PaperFilters
from app.modules.question_imports.legacy import EssayContent as LegacyEssay
from app.modules.question_recognitions.schemas import CreateRequest
from app.modules.questions.schemas import QuestionFilters
from app.subjects import SUBJECT_MESSAGE, SUBJECTS

from .roster_support import create_class, request_write
from .test_foundation_api import API, assert_contract, assert_error, login


def _message(response):
    body = assert_error(response, 422, "VALIDATION_ERROR")
    return [item["message"] for item in body["error"]["fieldErrors"]]


def test_subject_catalog_is_ordered_and_requires_a_teacher(client):
    anonymous = client.get(API + "/teacher/subjects")
    assert_error(anonymous, 401, "SESSION_REQUIRED")
    login(client)
    listed = client.get(API + "/teacher/subjects")
    assert listed.status_code == 200, listed.text
    assert listed.json() == {"subjects": list(SUBJECTS)}
    assert_contract(listed, "SubjectCatalog")


def test_question_paper_teacher_and_book_writes_reject_unknown_subjects(client, records):
    login(client)
    draft = request_write(
        client,
        "POST",
        "/teacher/questions",
        {"status": "draft", "content": {"subject": "历史"}, "defaultScore": None},
    )
    assert SUBJECT_MESSAGE in _message(draft)
    kept = request_write(
        client,
        "POST",
        "/teacher/questions",
        {"status": "draft", "content": {"subject": " 数学 "}, "defaultScore": None},
    )
    assert kept.status_code == 201, kept.text
    assert kept.json()["content"]["subject"] == "数学"

    paper = request_write(
        client,
        "POST",
        "/teacher/papers",
        {"title": "学科校验", "subject": "历史", "description": ""},
    )
    assert SUBJECT_MESSAGE in _message(paper)

    created = create_class(client, number=41, name="学科校验班")
    teachers = request_write(
        client,
        "PUT",
        f"/teacher/classes/{created['id']}/teachers",
        {
            "teachers": [{"teacherId": str(records["teacher_b"]), "subject": "历史"}],
            "expectedUpdatedAt": created["updatedAt"],
        },
    )
    assert SUBJECT_MESSAGE in _message(teachers)

    book = request_write(
        client,
        "POST",
        "/teacher/knowledge-nodes",
        {
            "nodeType": "book",
            "parentId": None,
            "name": "历史册",
            "subject": "历史",
            "publisher": "出版社",
            "edition": "验证版",
            "gradeLevel": 5,
            "volume": "上册",
        },
    )
    assert SUBJECT_MESSAGE in _message(book)


def test_read_filters_still_accept_subjects_outside_the_list(client):
    login(client)
    assert client.get(API + "/teacher/questions", params={"subject": "历史"}).status_code == 200
    assert client.get(API + "/teacher/papers", params={"subject": "历史"}).status_code == 200
    assert client.get(API + "/teacher/tasks", params={"subject": "历史"}).status_code == 200
    PaperFilters.model_validate({"subject": "历史"})
    QuestionFilters.model_validate({"subject": "历史"})


def test_recognition_and_legacy_import_subjects_use_the_same_list():
    with pytest.raises(ValidationError) as recognition:
        CreateRequest(requestId=uuid4(), subject="历史", bookId=uuid4())
    assert recognition.value.errors()[0]["type"] == "subject_not_allowed"
    accepted = CreateRequest(requestId=uuid4(), subject=" 科学 ", bookId=uuid4())
    assert accepted.subject == "科学"

    with pytest.raises(ValidationError) as legacy:
        LegacyEssay(
            questionType="essay",
            subject="历史",
            stem=[{"type": "text", "text": "题干"}],
            rubric="",
            knowledgeTags=[],
            options=[],
            blankCount=0,
            referenceAnswer="",
        )
    assert legacy.value.errors()[0]["type"] == "subject_not_allowed"
    with pytest.raises(ValidationError) as paper:
        Metadata(title="卷", subject="历史", description="")
    assert paper.value.errors()[0]["type"] == "subject_not_allowed"
