"""Validate real HTTP payloads against the published matching contract in isolation."""

import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from .knowledge_support import POINT_A
from .roster_support import request_write
from .test_foundation_api import API, login
from .test_question_import_jobs import BOOK, Provider, matching_service, save, upload, v3

ROOT = Path(__file__).resolve().parents[2]
SPEC_URI = "https://qingjuan.invalid/design/openapi.json"


def assert_payload(response, schema_name, status=200):
    assert response.status_code == status, response.text
    spec = json.loads((ROOT / "docs/openapi.json").read_text(), parse_float=Decimal)
    registry = Registry().with_resource(
        SPEC_URI, Resource.from_contents(spec, default_specification=DRAFT202012)
    )
    validator = Draft202012Validator(
        {"$ref": SPEC_URI + "#/components/schemas/" + schema_name},
        registry=registry,
        format_checker=FormatChecker(),
    )
    value = json.loads(response.text, parse_float=Decimal)
    errors = list(validator.iter_errors(value))
    assert not errors, [(list(error.path), error.message) for error in errors[:5]]
    return response.json()


def test_matching_http_responses_and_old_run_replay_match_contract(client, app):
    login(client)
    document, assets = v3(kinds=("single",), images=True)
    initial = assert_payload(upload(client, document, assets), "QuestionImportJobCreated", 202)
    replay = assert_payload(upload(client, document, assets), "QuestionImportJobCreated")
    assert replay["replayed"] and replay["createdQuestionCount"] == 0
    current = initial["job"]
    job_path = "/teacher/question-import-jobs/" + current["id"]
    assert_payload(
        client.get(API + "/teacher/question-import-jobs", params={"bookId": str(BOOK)}),
        "QuestionImportJobPage",
    )
    assert_payload(client.get(API + job_path), "QuestionImportJobDetail")
    service = matching_service(app, provider=Provider())
    assert service.run_once() == 1
    completed = assert_payload(client.get(API + job_path), "QuestionImportJobDetail")
    assert completed["matchedCount"] == 1
    question_path = "/teacher/questions/" + current["items"][0]["questionId"]
    assert_payload(client.get(API + question_path), "DraftQuestionDetail")

    first_request = {"requestId": str(uuid4()), "action": "rematch", "importKeys": ["q0"]}
    accepted = assert_payload(
        request_write(client, "POST", job_path + "/runs", first_request),
        "QuestionImportJobRunResult",
        202,
    )
    assert accepted["acceptedRunId"] == accepted["job"]["runId"]
    assert service.run_once() == 1
    second_request = {"requestId": str(uuid4()), "action": "rematch"}
    latest = assert_payload(
        request_write(client, "POST", job_path + "/runs", second_request),
        "QuestionImportJobRunResult",
        202,
    )
    old_replay = assert_payload(
        request_write(client, "POST", job_path + "/runs", first_request),
        "QuestionImportJobRunResult",
    )
    assert old_replay["acceptedRunId"] == accepted["acceptedRunId"]
    assert old_replay["job"]["runId"] == latest["acceptedRunId"]
    assert old_replay["acceptedRunId"] != old_replay["job"]["runId"]
    assert service.run_once() == 1
    question = assert_payload(client.get(API + question_path), "DraftQuestionDetail")
    question["content"]["knowledgePointIds"] = [str(POINT_A)]
    review = {
        "runId": question["importMatching"]["runId"],
        "basedOnUpdatedAt": question["updatedAt"],
    }
    saved = assert_payload(
        save(client, question, knowledgeMatchingReview=review), "DraftQuestionDetail"
    )
    confirmed = assert_payload(
        request_write(
            client,
            "PATCH",
            question_path + "/status",
            {"status": "active", "expectedUpdatedAt": saved["updatedAt"]},
        ),
        "QuestionDetail",
    )
    assert confirmed["id"] == question["id"]
    final = assert_payload(client.get(API + job_path), "QuestionImportJobDetail")
    assert final["matchedCount"] == final["activeCount"] == 1
    assert final["items"][0]["usage"]["totalCallCount"] == 3
