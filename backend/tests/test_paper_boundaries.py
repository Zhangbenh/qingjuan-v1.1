from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .paper_support import create_paper, delete_paper, new_item, paper_snapshot, save_body
from .question_support import create_question, question_payload
from .roster_support import read_ok, request_write, snapshot_rows
from .support import ORIGIN
from .test_foundation_api import API, assert_error, bootstrap, headers, login


def test_paper_list_is_owner_scoped_literal_filtered_and_consistent_on_empty_page(client):
    login(client)
    first = create_paper(client, title="包含%和_的试卷")["paper"]
    create_paper(client, title="另一张试卷", subject="数学")
    assert read_ok(client, "/teacher/papers", "PaperPage", keyword="%")["total"] == 1
    assert (
        read_ok(client, "/teacher/papers", "PaperPage", keyword="_")["items"][0]["id"]
        == first["id"]
    )
    assert read_ok(client, "/teacher/papers", "PaperPage", subject="数学")["total"] == 1
    assert read_ok(client, "/teacher/papers", "PaperPage", page=99, pageSize=1) == {
        "items": [],
        "page": 99,
        "pageSize": 1,
        "total": 2,
    }
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/papers/{first['id']}/status",
        {"status": "archived", "expectedUpdatedAt": first["updatedAt"]},
    )
    assert archived.status_code == 200
    assert read_ok(client, "/teacher/papers", "PaperPage", status="draft")["total"] == 1
    assert read_ok(client, "/teacher/papers", "PaperPage", status="archived")["total"] == 1
    assert "items" not in read_ok(client, "/teacher/papers", "PaperPage")["items"][0]
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    assert read_ok(client, "/teacher/papers", "PaperPage")["total"] == 0


@pytest.mark.parametrize(
    "identity,status,code",
    [
        (None, 401, "SESSION_REQUIRED"),
        ("fixture.student", 403, "FORBIDDEN"),
        ("fixture.teacher.b", 404, "RESOURCE_NOT_FOUND"),
    ],
)
def test_every_paper_detail_operation_checks_identity_before_body_and_owner(
    client, settings, identity, status, code
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        if identity:
            login(other, identity)
        base = f"/teacher/papers/{paper['id']}"
        assert_error(other.get(API + base), status, code)
        for method, path, body in [
            ("PUT", base, save_body(paper)),
            ("POST", base + "/copy", {"expectedUpdatedAt": paper["updatedAt"]}),
            (
                "PATCH",
                base + "/status",
                {"status": "archived", "expectedUpdatedAt": paper["updatedAt"]},
            ),
        ]:
            assert_error(request_write(other, method, path, body), status, code)
        assert_error(delete_paper(other, paper["id"], paper["updatedAt"]), status, code)
        if status != 404:
            assert_error(other.get(API + "/teacher/papers"), status, code)
            assert_error(request_write(other, "POST", "/teacher/papers", {}), status, code)


@pytest.mark.parametrize(
    "case,code",
    [
        ("missing", "RESOURCE_NOT_FOUND"),
        ("foreign", "RESOURCE_NOT_FOUND"),
        ("archived", "STATE_CONFLICT"),
        ("wrong-subject", "INVALID_QUESTION"),
        ("content-subject", "INVALID_QUESTION"),
    ],
)
def test_new_sources_require_current_own_active_same_subject_and_content_agreement(
    client, settings, database, case, code
):
    login(client)
    source = create_question(client)
    item = new_item(source=source["id"], content=source["content"])
    if case == "missing":
        item["sourceQuestionId"] = str(uuid4())
    elif case == "foreign":
        with database.connect() as connection:
            connection.execute(
                "UPDATE public.users SET is_admin=true WHERE login_name=%s",
                ("fixture.teacher.b",),
            )
        with TestClient(create_app(settings), base_url=ORIGIN) as other:
            login(other, "fixture.teacher.b")
            item["sourceQuestionId"] = create_question(other)["id"]
        with database.connect() as connection:
            connection.execute(
                "UPDATE public.users SET is_admin=false WHERE login_name=%s",
                ("fixture.teacher.b",),
            )
        saved = request_write(
            client,
            "POST",
            "/teacher/papers",
            {"title": "选用他人题目", "subject": "科学", "items": [item]},
        )
        assert saved.status_code == 201, saved.text
        return
    elif case == "archived":
        assert (
            request_write(
                client,
                "PATCH",
                f"/teacher/questions/{source['id']}/status",
                {"status": "archived", "expectedUpdatedAt": source["updatedAt"]},
            ).status_code
            == 200
        )
    elif case == "wrong-subject":
        payload = question_payload()
        payload["content"]["subject"] = "数学"
        from .knowledge_support import MATH_POINT

        payload["content"]["knowledgePointIds"] = [str(MATH_POINT)]
        item["sourceQuestionId"] = create_question(client, payload)["id"]
    else:
        item["content"]["subject"] = "数学"
        from .knowledge_support import MATH_POINT

        item["content"]["knowledgePointIds"] = [str(MATH_POINT)]
    response = request_write(
        client,
        "POST",
        "/teacher/papers",
        {
            "title": "非法来源",
            "subject": "科学",
            "items": [item],
        },
    )
    assert_error(
        response,
        404 if code == "RESOURCE_NOT_FOUND" else 409 if code == "STATE_CONFLICT" else 422,
        code,
    )
    assert snapshot_rows(database, "SELECT id FROM public.papers") == []


def test_existing_source_changes_and_archive_do_not_replace_or_block_paper_snapshot(client):
    login(client)
    source = create_question(client)
    paper = create_paper(client, [new_item(source=source["id"], content=source["content"])])[
        "paper"
    ]
    payload = question_payload()
    payload["content"]["stem"] = [{"type": "text", "text": "题库已改变且不再属于科学"}]
    payload["content"]["subject"] = "数学"
    from .knowledge_support import MATH_POINT

    payload["content"]["knowledgePointIds"] = [str(MATH_POINT)]
    changed = request_write(
        client,
        "PUT",
        f"/teacher/questions/{source['id']}",
        {**payload, "expectedUpdatedAt": source["updatedAt"]},
    )
    assert changed.status_code == 200
    assert (
        request_write(
            client,
            "PATCH",
            f"/teacher/questions/{source['id']}/status",
            {"status": "archived", "expectedUpdatedAt": changed.json()["updatedAt"]},
        ).status_code
        == 200
    )
    saved = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, title="改试卷标题")
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["paper"]["items"] == paper["items"]
    assert {
        key: value
        for key, value in read_ok(client, f"/teacher/questions/{source['id']}", "QuestionDetail")[
            "content"
        ].items()
        if key not in {"knowledgeTags", "knowledgeGroups"}
    } == payload["content"]


def test_paper_dynamic_request_policies_cover_origin_csrf_format_and_no_body_delete(
    client, database
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    before = paper_snapshot(database, paper["id"])
    csrf = bootstrap(client)["csrfToken"]
    path = API + f"/teacher/papers/{paper['id']}"
    body = save_body(paper, title="不能保存")
    assert_error(
        client.put(
            path, json=body, headers={"Origin": "https://other.invalid", "X-CSRF-Token": csrf}
        ),
        403,
        "ORIGIN_NOT_ALLOWED",
    )
    assert_error(client.put(path, json=body, headers={"Origin": ORIGIN}), 403, "CSRF_INVALID")
    assert_error(
        client.put(path, content="{}", headers={**headers(csrf), "Content-Type": "text/plain"}),
        415,
        "UNSUPPORTED_MEDIA_TYPE",
    )
    assert_error(
        client.put(
            path, content="{", headers={**headers(csrf), "Content-Type": "application/json"}
        ),
        400,
        "INVALID_JSON",
    )
    assert_error(client.get(path + "?unknown=1"), 422, "VALIDATION_ERROR")
    assert_error(client.get(API + "/teacher/papers?page=1&page=2"), 422, "VALIDATION_ERROR")
    assert_error(
        client.request(
            "DELETE",
            path,
            params={"expectedUpdatedAt": paper["updatedAt"]},
            json={},
            headers=headers(csrf),
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(client.delete(path, headers=headers(csrf)), 422, "VALIDATION_ERROR")
    assert paper_snapshot(database, paper["id"]) == before


def test_archive_replay_is_noop_but_stale_copy_and_save_do_not_pass_archived_state(
    client, database
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/papers/{paper['id']}/status",
        {
            "status": "archived",
            "expectedUpdatedAt": paper["updatedAt"],
        },
    ).json()
    before = paper_snapshot(database, paper["id"])
    replay = request_write(
        client,
        "PATCH",
        f"/teacher/papers/{paper['id']}/status",
        {
            "status": "archived",
            "expectedUpdatedAt": archived["updatedAt"],
        },
    )
    assert replay.status_code == 200 and replay.json() == archived
    assert paper_snapshot(database, paper["id"]) == before
    assert_error(
        request_write(client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper)),
        409,
        "UPDATE_CONFLICT",
    )
    assert_error(
        request_write(
            client,
            "POST",
            f"/teacher/papers/{paper['id']}/copy",
            {
                "expectedUpdatedAt": paper["updatedAt"],
            },
        ),
        409,
        "UPDATE_CONFLICT",
    )
    copied = request_write(
        client,
        "POST",
        f"/teacher/papers/{paper['id']}/copy",
        {
            "expectedUpdatedAt": archived["updatedAt"],
            "title": "教师指定副本名",
        },
    )
    assert copied.status_code == 201
    assert copied.json()["title"] == "教师指定副本名"
    assert copied.json()["status"] == "draft"
