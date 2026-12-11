"""No cloud requests: disposable PostgreSQL/media and controlled matching providers."""

import copy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from uuid import UUID, uuid4

import httpx
import pytest

from app.config import Settings
from app.errors import ApiError
from app.modules.question_import_jobs.provider import (
    MatchingFailure,
    MatchingProvider,
    checked_result,
)

from .knowledge_support import POINT_A, POINT_B, kid
from .roster_support import request_write, snapshot_rows
from .test_foundation_api import API, bootstrap, headers, login
from .test_question_imports import bundle, zip_bytes
from .test_question_imports import upload as direct_upload

BOOK = kid("sciencebook")


def v3(*, kinds=("single", "multiple", "judge", "blank", "essay"), images=True):
    return bundle(kinds=kinds, images=images, version=3)


def upload(client, document=None, assets=None, *, book=BOOK, extra=None):
    if document is None:
        document, assets = v3()
    return client.post(
        API + "/teacher/question-import-jobs",
        headers=headers(bootstrap(client)["csrfToken"]),
        files={"file": ("验证题.zip", zip_bytes(document, assets), "application/zip")},
        data={"bookId": str(book), **(extra or {})},
    )


def job(client, document=None, assets=None):
    response = upload(client, document, assets)
    assert response.status_code == 202, response.text
    return response.json()["job"]


def matching_service(app, *, provider=None):
    service = app.state.question_import_jobs
    service.settings = replace(
        service.settings, matching_enabled=True, matching_api_key="test-only-not-a-secret"
    )
    if provider is not None:
        service.provider = provider
    return service


class Provider:
    def __init__(self):
        self.calls = []

    def match(self, content, candidates, images):
        self.calls.append((copy.deepcopy(content), copy.deepcopy(candidates), images))
        return {
            "suggestions": [
                {
                    "knowledgePointId": str(POINT_A),
                    "path": candidates[0]["path"],
                    "reason": "考查观察",
                    "evidence": "观察实验",
                }
            ],
            "warnings": [],
            "usage": {
                "callCount": 1,
                "prompt_tokens": 50,
                "completion_tokens": 10,
                "total_tokens": 60,
            },
        }


def question(client, question_id):
    response = client.get(API + "/teacher/questions/" + question_id)
    assert response.status_code == 200, response.text
    return response.json()


def save(client, value, **fields):
    content = {
        k: v for k, v in value["content"].items() if k not in {"knowledgeGroups", "knowledgeTags"}
    }
    return request_write(
        client,
        "PUT",
        "/teacher/questions/" + value["id"],
        {
            "content": content,
            "defaultScore": value["defaultScore"],
            "expectedUpdatedAt": value["updatedAt"],
            **fields,
        },
    )


def test_v3_atomic_five_types_replay_scope_and_manual_confirmation(client, app, database, settings):
    login(client)
    document, assets = v3()
    created = upload(client, document, assets)
    assert created.status_code == 202, created.text
    result = created.json()
    current = result["job"]
    assert current["matchingAvailable"] is False
    assert current["questionCount"] == current["draftCount"] == 5
    assert result["createdMediaCount"] == 1
    first = question(client, current["items"][0]["questionId"])
    assert first["status"] == "draft" and first["content"]["knowledgePointIds"] == []
    assert first["importMatching"]["bookId"] == str(BOOK)
    image_id = first["content"]["stem"][-1]["mediaId"]
    assert client.get(API + "/media/" + image_id + "/content").content == assets["assets/实验.png"]
    replay = upload(client, document, assets)
    assert replay.status_code == 200 and replay.json()["createdQuestionCount"] == 0
    assert replay.json()["job"]["items"] == current["items"]
    first["content"]["knowledgePointIds"] = [str(POINT_A)]
    saved = save(client, first)
    assert saved.status_code == 200, saved.text
    confirmed = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + first["id"] + "/status",
        {"status": "active", "expectedUpdatedAt": saved.json()["updatedAt"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["id"] == first["id"]
    assert confirmed.json()["importMatching"]["status"] == "confirmed"
    changed = copy.deepcopy(document)
    changed["questions"][0]["request"]["defaultScore"] = 7
    assert upload(client, changed, assets).status_code == 409
    assert upload(client, document, assets, book=kid("mathbook")).status_code == 409
    assert upload(client, document, assets, extra={"extra": "no"}).status_code == 422
    assert client.get(API + "/teacher/question-import-jobs?page=1&pageSize=1").json()["total"] == 1
    assert len(list(settings.media_root.rglob("*.png"))) == 1


def test_strict_v3_rejects_missing_fields_and_direct_v1_receipt_endpoint(client, database):
    login(client)
    document, assets = v3(kinds=("single",), images=False)
    invalid = copy.deepcopy(document)
    invalid["questions"][0]["request"]["content"]["knowledgePointIds"] = []
    assert upload(client, invalid, assets).status_code == 422
    invalid = copy.deepcopy(document)
    invalid["questions"][0]["request"]["content"].pop("referenceAnswer")
    assert upload(client, invalid, assets).status_code == 422
    assert direct_upload(client, zip_bytes(document, assets)).status_code == 422
    initial = job(client, document, assets)
    assert snapshot_rows(database, "SELECT count(*) n FROM public.questions")[0]["n"] == 1
    assert initial["questionCount"] == 1


def test_matching_recommends_only_no_links_then_stale_review_and_rerun(client, app, database):
    login(client)
    document, assets = v3(kinds=("single",), images=True)
    current = job(client, document, assets)
    provider = Provider()
    service = matching_service(app, provider=provider)
    assert service.run_once() == 1
    current = service.read(client.cookies.get("qj_session"), UUID(current["id"]))
    assert current["status"] == "completed" and current["matchedCount"] == 1
    assert (
        len(provider.calls) == 1
        and len(provider.calls[0][1]) == 3
        and len(provider.calls[0][2]) == 1
    )
    first = question(client, current["items"][0]["questionId"])
    assert first["content"]["knowledgePointIds"] == []
    assert not first["importMatching"]["stale"]
    review = {"runId": first["importMatching"]["runId"], "basedOnUpdatedAt": first["updatedAt"]}
    first["content"]["stem"][0]["text"] += "人工修正"
    edited = save(client, first)
    assert edited.status_code == 200, edited.text
    edited = edited.json()
    assert edited["importMatching"]["stale"]
    edited["content"]["knowledgePointIds"] = [str(POINT_A)]
    rejected = save(client, edited, knowledgeMatchingReview=review)
    assert (
        rejected.status_code == 409
        and rejected.json()["error"]["code"] == "MATCHING_REVIEW_CONFLICT"
    )
    request = {"requestId": str(uuid4()), "action": "rematch", "importKeys": ["q0"]}
    response = request_write(
        client, "POST", "/teacher/question-import-jobs/" + current["id"] + "/runs", request
    )
    assert response.status_code == 202, response.text
    assert request_write(
        client, "POST", "/teacher/question-import-jobs/" + current["id"] + "/runs", request
    ).json()["replayed"]
    assert service.run_once() == 1
    latest = question(client, first["id"])
    latest["content"]["knowledgePointIds"] = [str(POINT_A)]
    review = {"runId": latest["importMatching"]["runId"], "basedOnUpdatedAt": latest["updatedAt"]}
    adopted = save(client, latest, knowledgeMatchingReview=review)
    assert adopted.status_code == 200, adopted.text
    assert adopted.json()["content"]["knowledgePointIds"] == [str(POINT_A)]
    before_confirmation = client.get(API + "/teacher/question-import-jobs/" + current["id"]).json()
    activated = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + first["id"] + "/status",
        {"status": "active", "expectedUpdatedAt": adopted.json()["updatedAt"]},
    )
    assert activated.status_code == 200, activated.text
    after_confirmation = client.get(API + "/teacher/question-import-jobs/" + current["id"]).json()
    assert before_confirmation["matchedCount"] == after_confirmation["matchedCount"] == 1
    assert after_confirmation["items"][0]["status"] == "matched"
    assert after_confirmation["items"][0]["questionStatus"] == "active"


def test_discard_keeps_receipt_no_resurrection_and_replay_ignores_book_status(client, database):
    login(client)
    document, assets = v3(kinds=("single",), images=False)
    current = job(client, document, assets)
    first = question(client, current["items"][0]["questionId"])
    response = client.delete(
        API + "/teacher/questions/" + first["id"],
        params={"expectedUpdatedAt": first["updatedAt"]},
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert response.status_code == 200, response.text
    with database.connect() as conn:
        conn.execute("UPDATE public.knowledge_nodes SET status='inactive' WHERE id=%s", (BOOK,))
    replay = upload(client, document, assets)
    assert replay.status_code == 200, replay.text
    item = replay.json()["job"]["items"][0]
    assert item["status"] == "discarded" and item["questionId"] is None
    assert snapshot_rows(database, "SELECT count(*) n FROM public.questions")[0]["n"] == 0


def test_provider_correction_bound_and_unknown_no_retry(settings):
    calls = []

    def transport(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": "invalid"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            },
        )

    provider = MatchingProvider(
        replace(settings, matching_api_key="test"), transport=httpx.MockTransport(transport)
    )
    with pytest.raises(MatchingFailure) as failure:
        provider.match({}, [{"knowledgePointId": str(POINT_A), "path": ["test"]}], [])
    assert len(calls) == 2 and failure.value.usage["total_tokens"] == 10
    calls.clear()

    def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("private timeout")

    provider.transport = httpx.MockTransport(timeout)
    with pytest.raises(MatchingFailure) as failure:
        provider.match({}, [], [])
    assert (
        len(calls) == 1
        and failure.value.code == "MATCHING_RESULT_UNKNOWN"
        and failure.value.usage["uncertain"]
        and failure.value.retry_after == 0
    )
    assert checked_result({"suggestions": [], "warnings": []}, [])["warnings"]


@pytest.mark.parametrize(
    ("status", "header", "retry_after"),
    [
        (429, "95", 95),
        (429, "invalid", 0),
        (401, None, 0),
        (403, None, 0),
        (500, None, 0),
        (503, "45", 45),
        (422, "45", None),
    ],
)
def test_provider_http_errors_report_backoff_without_repeating_the_request(
    status, header, retry_after
):
    calls = []

    def transport(request):
        calls.append(request)
        return httpx.Response(status, headers={"Retry-After": header} if header is not None else {})

    provider = MatchingProvider(
        Settings(db_dsn="", matching_api_key="test-only-not-a-secret"),
        transport=httpx.MockTransport(transport),
    )
    with pytest.raises(MatchingFailure) as failure:
        provider.match({}, [], [])
    assert len(calls) == failure.value.calls == 1
    assert failure.value.code == "MATCHING_PROVIDER_UNAVAILABLE"
    assert failure.value.retry_after == retry_after
    assert not failure.value.usage["uncertain"]


@pytest.mark.parametrize(("second_retry_after", "second_delay"), [(0, 60), (90, 90)])
def test_provider_cooldown_preserves_remaining_questions_until_due(
    client, app, database, second_retry_after, second_delay
):
    login(client)
    document, assets = v3(
        kinds=("single", "essay", "judge", "blank", "multiple", "essay"), images=False
    )
    stems = ["初次成功", "初次故障", "再次故障", "暂停期间确认", "恢复成功", "末题故障"]
    for source, stem in zip(document["questions"], stems, strict=True):
        source["request"]["content"]["stem"][0]["text"] = stem
    created = job(client, document, assets)
    batch_id = created["id"]
    batch_path = API + f"/teacher/question-import-jobs/{batch_id}"
    delays = {"初次故障": 0, "再次故障": second_retry_after, "末题故障": 300}

    class IntermittentProvider(Provider):
        def match(self, content, candidates, images):
            result = super().match(content, candidates, images)
            stem = content["stem"][0]["text"]
            if stem in delays:
                raise MatchingFailure(
                    "MATCHING_PROVIDER_UNAVAILABLE", calls=1, retry_after=delays[stem]
                )
            return result

    provider = IntermittentProvider()
    service = matching_service(app, provider=provider)

    def read_batch():
        response = client.get(batch_path)
        assert response.status_code == 200, response.text
        return response.json()

    def lease_row():
        return snapshot_rows(
            database,
            "SELECT lease_until,updated_at FROM public.question_import_jobs WHERE id=%s",
            (batch_id,),
        )[0]

    def expire_cooldown():
        with database.connect() as conn:
            conn.execute(
                "UPDATE public.question_import_jobs "
                "SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",
                (batch_id,),
            )

    def assert_cooldown(batch, seconds):
        assert batch["status"] == "queued"
        assert batch["error"]["code"] == "MATCHING_PROVIDER_COOLDOWN"
        assert set(batch["error"]) == {"code", "message"}
        row = lease_row()
        assert (row["lease_until"] - row["updated_at"]).total_seconds() == pytest.approx(
            seconds, abs=2
        )
        assert service.run_once() == 0
        return row["lease_until"]

    assert service.run_once() == 1
    assert service.run_once() == 1
    first_pause = read_batch()
    assert [item["status"] for item in first_pause["items"]] == [
        "matched",
        "failed",
        "queued",
        "queued",
        "queued",
        "queued",
    ]
    assert (first_pause["matchedCount"], first_pause["failedCount"]) == (1, 1)
    assert_cooldown(first_pause, 30)
    assert len(provider.calls) == 2

    expire_cooldown()
    assert service.run_once() == 1
    second_pause = read_batch()
    assert (second_pause["matchedCount"], second_pause["failedCount"]) == (1, 2)
    assert second_pause["items"][:2] == first_pause["items"][:2]
    assert second_pause["items"][2]["error"]["code"] == "MATCHING_PROVIDER_UNAVAILABLE"
    resume_at = assert_cooldown(second_pause, second_delay)

    manual = question(client, second_pause["items"][3]["questionId"])
    manual["content"]["knowledgePointIds"] = [str(POINT_A)]
    saved = save(client, manual)
    assert saved.status_code == 200, saved.text
    confirmed = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + manual["id"] + "/status",
        {"status": "active", "expectedUpdatedAt": saved.json()["updatedAt"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    after_confirm = read_batch()
    assert after_confirm["items"][3]["status"] == "confirmed"
    assert after_confirm["error"] == second_pause["error"]
    assert lease_row()["lease_until"] == resume_at
    assert service.run_once() == 0
    assert len(provider.calls) == 3

    expire_cooldown()
    assert service.run_once() == 1
    resumed = read_batch()
    assert resumed["error"] is None and resumed["items"][4]["status"] == "matched"
    assert (resumed["matchedCount"], resumed["failedCount"]) == (2, 2)
    assert lease_row()["lease_until"] is None
    assert service.run_once() == 1
    finished = read_batch()
    assert finished["status"] == "partially_failed"
    assert finished["error"] is None and lease_row()["lease_until"] is None
    assert finished["items"][:5] == resumed["items"][:5]
    assert finished["items"][5]["status"] == "failed"
    assert (finished["matchedCount"], finished["failedCount"]) == (2, 3)
    assert service.run_once() == 0
    assert [content["stem"][0]["text"] for content, _, _ in provider.calls] == [
        stem for stem in stems if stem != "暂停期间确认"
    ]


@pytest.mark.parametrize("decision", ["confirm", "delete", "edit"])
def test_inflight_result_preserves_teacher_work_usage_and_continues_queue(client, app, decision):
    login(client)
    document, assets = v3(kinds=("single", "essay"), images=False)
    current = job(client, document, assets)
    entered, release = Event(), Event()

    class Blocked(Provider):
        def match(self, *args):
            entered.set()
            assert release.wait(10)
            return super().match(*args)

    blocked = Blocked()
    service = matching_service(app, provider=blocked)
    with ThreadPoolExecutor(max_workers=1) as executor:
        running = executor.submit(service.run_once)
        assert entered.wait(5)
        first = question(client, current["items"][0]["questionId"])
        if decision == "delete":
            response = client.delete(
                API + "/teacher/questions/" + first["id"],
                params={"expectedUpdatedAt": first["updatedAt"]},
                headers=headers(bootstrap(client)["csrfToken"]),
            )
        else:
            first["content"]["stem"][0]["text"] = "教师的新题干，不允许AI改动。"
            first["content"]["knowledgePointIds"] = [str(POINT_B)]
            response = save(client, first)
            assert response.status_code == 200, response.text
            if decision == "confirm":
                response = request_write(
                    client,
                    "PATCH",
                    "/teacher/questions/" + first["id"] + "/status",
                    {"status": "active", "expectedUpdatedAt": response.json()["updatedAt"]},
                )
        assert response.status_code == 200, response.text
        release.set()
        assert running.result(10) == 1
    result = client.get(API + "/teacher/question-import-jobs/" + current["id"]).json()
    item = result["items"][0]
    assert item["usage"]["totalKnownTokens"] == 60
    if decision == "delete":
        assert item["status"] == "discarded" and item["questionId"] is None
    else:
        latest = question(client, first["id"])
        assert latest["content"]["stem"][0]["text"] == "教师的新题干，不允许AI改动。"
        assert latest["content"]["knowledgePointIds"] == [str(POINT_B)]
        if decision == "edit":
            assert latest["importMatching"]["stale"]
        else:
            assert item["status"] == "confirmed"
    service.provider = Provider()
    assert service.run_once() == 1  # prior in-flight item released its lease immediately
    assert service.run_once() == 0
    assert (
        client.get(API + "/teacher/question-import-jobs/" + current["id"]).json()["status"]
        == "completed"
    )


@pytest.mark.parametrize("disable", ["account", "point", "book"])
def test_inflight_revalidates_account_and_active_directory(client, app, database, records, disable):
    login(client)
    document, assets = v3(kinds=("single",), images=False)
    job(client, document, assets)
    entered, release = Event(), Event()

    class Blocked(Provider):
        def match(self, *args):
            entered.set()
            assert release.wait(10)
            return super().match(*args)

    service = matching_service(app, provider=Blocked())
    with ThreadPoolExecutor(max_workers=1) as executor:
        running = executor.submit(service.run_once)
        assert entered.wait(5)
        with database.connect() as conn:
            if disable == "account":
                conn.execute(
                    "UPDATE public.users SET is_admin=true WHERE id=%s", (records["teacher_b"],)
                )
                conn.execute(
                    "UPDATE public.users SET status='disabled' WHERE id=%s", (records["teacher_a"],)
                )
            else:
                conn.execute(
                    "UPDATE public.knowledge_nodes SET status='inactive' WHERE id=%s",
                    (POINT_A if disable == "point" else BOOK,),
                )
        release.set()
        assert running.result(10) == 1
    row = snapshot_rows(
        database, "SELECT status,error_json,usage_json FROM public.question_import_items"
    )[0]
    assert row["status"] == "failed"
    assert row["error_json"]["code"] == (
        "MATCHING_ACCOUNT_DISABLED" if disable == "account" else "MATCHING_SCOPE_CHANGED"
    )
    assert row["usage_json"]["totalKnownTokens"] == 60
    assert (
        snapshot_rows(database, "SELECT count(*) n FROM public.question_knowledge_links")[0]["n"]
        == 0
    )


def test_expired_lease_old_result_cannot_replace_new_run_and_known_cost_is_retained(
    client, app, database
):
    login(client)
    document, assets = v3(kinds=("single",), images=False)
    current = job(client, document, assets)
    entered, release = Event(), Event()

    class Blocked(Provider):
        def match(self, *args):
            entered.set()
            assert release.wait(10)
            return super().match(*args)

    service = matching_service(app, provider=Blocked())
    with ThreadPoolExecutor(max_workers=1) as executor:
        old = executor.submit(service.run_once)
        assert entered.wait(5)
        with database.connect() as conn:
            conn.execute(
                "UPDATE public.question_import_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",
                (current["id"],),
            )
        assert (
            service.run_once() == 1
        )  # unknown old call becomes failed; not called again automatically
        assert service.run_once() == 0
        request = {"requestId": str(uuid4()), "action": "retry_failed", "importKeys": ["q0"]}
        retry = request_write(
            client, "POST", "/teacher/question-import-jobs/" + current["id"] + "/runs", request
        )
        assert retry.status_code == 202, retry.text
        new_run = retry.json()["acceptedRunId"]

        class NewProvider(Provider):
            def match(self, *args):
                result = super().match(*args)
                result["suggestions"][0]["knowledgePointId"] = str(POINT_B)
                return result

        service.provider = NewProvider()
        assert service.run_once() == 1
        release.set()
        assert old.result(10) == 1
    latest = client.get(API + "/teacher/question-import-jobs/" + current["id"]).json()
    item = latest["items"][0]
    assert item["runId"] == new_run and item["status"] == "matched"
    assert item["suggestions"][0]["knowledgePointId"] == str(POINT_B)
    assert len(item["usage"]["runs"]) == 2 and item["usage"]["totalKnownTokens"] == 120
    replay = request_write(
        client, "POST", "/teacher/question-import-jobs/" + current["id"] + "/runs", request
    )
    assert replay.json()["replayed"] and replay.json()["acceptedRunId"] == new_run


def test_import_whole_transaction_rolls_back_and_original_file_retry_is_safe(
    client, app, database, monkeypatch
):
    from app.modules.question_import_jobs import repository as repo

    login(client)
    document, assets = v3(kinds=("single", "essay"), images=True)
    original = repo.insert_item
    count = 0

    def failing(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 2:
            raise ApiError("DEPENDENCY_UNAVAILABLE")
        return original(*args, **kwargs)

    monkeypatch.setattr(repo, "insert_item", failing)
    response = upload(client, document, assets)
    assert response.status_code == 503
    with database.connect() as conn:
        for table in ["questions", "media_files", "question_import_jobs", "question_import_items"]:
            assert conn.execute("SELECT count(*) n FROM public." + table).fetchone()["n"] == 0
    monkeypatch.setattr(repo, "insert_item", original)
    response = upload(client, document, assets)
    assert response.status_code == 202, response.text
    assert response.json()["createdQuestionCount"] == 2


def test_read_permissions_csrf_and_same_book_draft_boundary(client, app, database, records):
    from fastapi.testclient import TestClient

    from .knowledge_support import MATH_POINT
    from .support import ORIGIN

    login(client)
    document, assets = v3(kinds=("single",), images=False)
    current = job(client, document, assets)
    from app.main import create_app

    with TestClient(create_app(app.state.settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        assert other.get(API + "/teacher/question-import-jobs/" + current["id"]).status_code == 403
        assert other.get(API + "/teacher/question-import-jobs").status_code == 403
        login_response = other.post(
            API + "/auth/logout", headers=headers(bootstrap(other)["csrfToken"])
        )
        assert login_response.status_code == 200
        login(other, "fixture.student")
        assert other.get(API + "/teacher/question-import-jobs").status_code == 403
        assert upload(other, document, assets).status_code == 403
    first = question(client, current["items"][0]["questionId"])
    first["content"]["subject"] = "数学"
    first["content"]["knowledgePointIds"] = [str(MATH_POINT)]
    assert save(client, first).status_code == 422
    assert (
        client.post(
            API + "/teacher/question-import-jobs",
            headers={"Origin": "https://untrusted.invalid"},
            files={"file": ("test.zip", zip_bytes(document, assets))},
            data={"bookId": str(BOOK)},
        ).status_code
        == 403
    )


def test_same_image_repeated_many_blocks_reads_and_encodes_once(client, app, monkeypatch):
    from app.modules.question_import_jobs import service as module

    login(client)
    document, assets = v3(kinds=("single",), images=True)
    stem = document["questions"][0]["request"]["content"]["stem"]
    stem.extend(copy.deepcopy(stem[-1]) for _ in range(100))
    current = job(client, document, assets)
    reads, original = [], module.storage.read_original

    def counted(*args, **kwargs):
        reads.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(module.storage, "read_original", counted)
    provider = Provider()
    service = matching_service(app, provider=provider)
    assert service.run_once() == 1
    assert len(reads) == 1 and len(provider.calls[0][2]) == 1
    assert len(provider.calls[0][2][0]["fields"]) == 102
    assert current["questionCount"] == 1


@pytest.mark.parametrize("value", [None, [], "not-content", 42])
def test_v3_bad_content_is_bounded_validation_error(client, value):
    login(client)
    document, assets = v3(kinds=("single",), images=False)
    document["questions"][0]["request"]["content"] = value
    response = upload(client, document, assets)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["fieldErrors"][0]["importKey"] == "q0"


def test_teacher_lock_serializes_concurrent_v3_uploads_of_the_same_package(client, app):
    from io import BytesIO
    from threading import Barrier

    login(client)
    document, assets = v3(kinds=("single",), images=True)
    raw, csrf = client.cookies.get("qj_session"), bootstrap(client)["csrfToken"]
    barrier = Barrier(2)

    def create():
        barrier.wait(5)
        return app.state.question_import_jobs.create(
            raw, csrf, BytesIO(zip_bytes(document, assets)), BOOK
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.submit(create), executor.submit(create)
        results = [first.result(10), second.result(10)]
    assert sorted(result["replayed"] for result in results) == [False, True]
    assert results[0]["job"]["id"] == results[1]["job"]["id"]


def test_disk_failure_rolls_back_and_commit_ack_loss_replays_original_ids(
    client, app, database, monkeypatch
):
    from contextlib import contextmanager
    from io import BytesIO

    import psycopg

    from app.modules.question_import_jobs import service as module

    login(client)
    document, assets = v3(kinds=("single",), images=True)
    real_store = module.storage.store_original

    def disk_unavailable(*args, **kwargs):
        raise OSError("private disk details")

    monkeypatch.setattr(module.storage, "store_original", disk_unavailable)
    assert upload(client, document, assets).status_code == 503
    assert (
        snapshot_rows(database, "SELECT count(*) n FROM public.question_import_jobs")[0]["n"] == 0
    )
    monkeypatch.setattr(module.storage, "store_original", real_store)
    real_authorized = app.state.auth.authorized

    @contextmanager
    def uncertain(*args, **kwargs):
        with real_authorized(*args, **kwargs) as context:
            yield context
        if kwargs.get("touch", True):
            raise psycopg.OperationalError("COMMIT response lost")

    raw, csrf = client.cookies.get("qj_session"), bootstrap(client)["csrfToken"]
    monkeypatch.setattr(app.state.auth, "authorized", uncertain)
    with pytest.raises(ApiError) as failure:
        app.state.question_import_jobs.create(raw, csrf, BytesIO(zip_bytes(document, assets)), BOOK)
    assert failure.value.code == "DEPENDENCY_UNAVAILABLE"
    monkeypatch.setattr(app.state.auth, "authorized", real_authorized)
    replay = upload(client, document, assets)
    assert replay.status_code == 200 and replay.json()["createdQuestionCount"] == 0
    assert snapshot_rows(database, "SELECT count(*) n FROM public.questions")[0]["n"] == 1


def test_confirmed_question_can_change_subject_and_late_usage_still_is_recorded(client, app):
    from .knowledge_support import MATH_POINT

    login(client)
    document, assets = v3(kinds=("single",), images=False)
    current = job(client, document, assets)
    entered, release = Event(), Event()

    class Blocked(Provider):
        def match(self, *args):
            entered.set()
            assert release.wait(10)
            return super().match(*args)

    service = matching_service(app, provider=Blocked())
    with ThreadPoolExecutor(max_workers=1) as executor:
        running = executor.submit(service.run_once)
        assert entered.wait(5)
        first = question(client, current["items"][0]["questionId"])
        first["content"]["knowledgePointIds"] = [str(POINT_A)]
        saved = save(client, first)
        assert saved.status_code == 200, saved.text
        confirmed = request_write(
            client,
            "PATCH",
            "/teacher/questions/" + first["id"] + "/status",
            {"status": "active", "expectedUpdatedAt": saved.json()["updatedAt"]},
        )
        assert confirmed.status_code == 200, confirmed.text
        editable = confirmed.json()
        editable["content"]["subject"] = "数学"
        editable["content"]["knowledgePointIds"] = [str(MATH_POINT)]
        modified = save(client, editable)
        assert modified.status_code == 200, modified.text
        release.set()
        assert running.result(10) == 1
    latest = question(client, first["id"])
    assert latest["content"]["subject"] == "数学"
    assert latest["content"]["knowledgePointIds"] == [str(MATH_POINT)]
    item = client.get(API + "/teacher/question-import-jobs/" + current["id"]).json()["items"][0]
    assert item["status"] == "confirmed" and item["usage"]["totalKnownTokens"] == 60


@pytest.mark.parametrize("action,import_key", [("retry_failed", "q2"), ("rematch", "q0")])
def test_partial_rerun_status_retains_matching_facts_from_other_runs(
    client, app, action, import_key
):
    login(client)
    document, assets = v3(kinds=("single", "essay", "judge"), images=False)
    document["questions"][2]["request"]["content"]["stem"][0]["text"] = "匹配故障验证题"
    created = job(client, document, assets)

    class PartiallyFailingProvider(Provider):
        def match(self, content, candidates, images):
            if content["stem"][0]["text"] == "匹配故障验证题":
                raise MatchingFailure("MATCHING_PROVIDER_UNAVAILABLE", calls=1)
            return super().match(content, candidates, images)

    service = matching_service(app, provider=PartiallyFailingProvider())
    for _ in range(3):
        assert service.run_once() == 1
    assert service.run_once() == 0
    initial = client.get(API + "/teacher/question-import-jobs/" + created["id"]).json()
    assert initial["status"] == "partially_failed"
    assert initial["matchedCount"] == 2 and initial["failedCount"] == 1
    request = {"requestId": str(uuid4()), "action": action, "importKeys": [import_key]}
    accepted = request_write(
        client, "POST", "/teacher/question-import-jobs/" + created["id"] + "/runs", request
    )
    assert accepted.status_code == 202, accepted.text
    assert service.run_once() == 1
    assert service.run_once() == 0
    after = client.get(API + "/teacher/question-import-jobs/" + created["id"]).json()
    assert after["status"] == "partially_failed"
    assert after["matchedCount"] == 2 and after["failedCount"] == 1
    assert [item["questionId"] for item in after["items"]] == [
        item["questionId"] for item in initial["items"]
    ]
    changed = [item for item in after["items"] if item["runId"] == accepted.json()["acceptedRunId"]]
    assert len(changed) == 1 and changed[0]["importKey"] == import_key
    assert changed[0]["status"] == ("failed" if action == "retry_failed" else "matched")
