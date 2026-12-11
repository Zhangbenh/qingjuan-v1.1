"""Teacher catalog and creation order in the disposable question bank."""

from uuid import uuid4

from app.modules.question_imports.repository import insert_receipt

from .knowledge_support import MATH_POINT, POINT_A, POINT_B, POINT_C, kid
from .question_support import create_question, question_payload
from .roster_support import request_write
from .test_foundation_api import API, assert_contract, assert_error, login
from .test_question_drafts import create_draft
from .test_question_import_jobs import job, question, save, v3


def make_question(client, point=POINT_A, *, subject="科学"):
    payload = question_payload()
    payload["content"].update(subject=subject, knowledgePointIds=[str(point)])
    return create_question(client, payload)


def test_catalog_returns_only_own_assigned_points_across_question_states(client):
    path = API + "/teacher/questions/catalog"
    assert_error(client.get(path), 401, "SESSION_REQUIRED")

    teacher = login(client)
    assert client.get(path).json() == {"pointIds": []}
    make_question(client)
    make_question(client)
    archived = make_question(client, POINT_B)
    archived_response = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + archived["id"] + "/status",
        {"status": "archived", "expectedUpdatedAt": archived["updatedAt"]},
    )
    assert archived_response.status_code == 200
    create_draft(client, content={"subject": "科学", "knowledgePointIds": [str(POINT_C)]})

    client.cookies.clear()
    login(client, "fixture.teacher.b")
    assert client.get(path).json() == {"pointIds": sorted(map(str, [POINT_A, POINT_B]))}
    assert client.get(path, params={"status": "draft"}).json() == {"pointIds": []}
    assert_error(
        client.get(path, headers={"X-CSRF-Token": teacher["csrfToken"]}), 403, "CSRF_INVALID"
    )
    assert_error(
        request_write(client, "POST", "/teacher/questions", question_payload()),
        403,
        "FORBIDDEN",
    )

    client.cookies.clear()
    login(client)
    response = client.get(path)
    assert response.status_code == 200
    assert_contract(response, "QuestionCatalog")
    assert response.json() == {"pointIds": sorted(map(str, [POINT_A, POINT_B, POINT_C]))}
    assert client.get(path, params={"subject": "数学", "status": "active"}).json() == {
        "pointIds": []
    }
    make_question(client, MATH_POINT, subject="数学")
    for params, points in (
        ({"subject": "  科学  ", "status": "active"}, [POINT_A]),
        ({"subject": "科学", "status": "draft"}, [POINT_C]),
        ({"subject": "科学", "status": "archived"}, [POINT_B]),
        ({"subject": "科学"}, [POINT_A, POINT_B, POINT_C]),
        ({"subject": "科"}, []),
        ({"status": "active"}, [POINT_A, MATH_POINT]),
        ({"status": "all"}, [POINT_A, POINT_B, POINT_C, MATH_POINT]),
    ):
        response = client.get(path, params=params)
        assert response.status_code == 200, response.text
        assert response.json() == {"pointIds": sorted(map(str, points))}
    for params in (
        {"subject": "  "},
        {"subject": "科" * 65},
        {"status": "unknown"},
        {"keyword": "观察"},
        [("status", "active"), ("status", "draft")],
    ):
        assert_error(client.get(path, params=params), 422, "VALIDATION_ERROR")

    client.cookies.clear()
    login(client, "fixture.student")
    assert_error(client.get(path), 403, "FORBIDDEN")


def test_created_order_keeps_batches_and_source_order_through_filtering_and_pagination(
    client, database, records
):
    login(client)
    oldest = make_question(client)
    legacy = [make_question(client), make_question(client)]
    middle = make_question(client)
    package, assets = v3(kinds=("single", "judge", "essay"), images=False)
    package["questions"][0]["sourceNumber"] = "20"
    package["questions"][1]["sourceNumber"] = "2"
    imported = job(client, package, assets)
    by_key = {item["importKey"]: item["questionId"] for item in imported["items"]}
    imported_ids = [by_key[item["importKey"]] for item in package["questions"]]
    for question_id in imported_ids:
        draft = question(client, question_id)
        draft["content"]["knowledgePointIds"] = [str(POINT_A)]
        assert save(client, draft).status_code == 200
    newest = make_question(client)

    # A historical receipt can be registered later than the batch itself.
    legacy_ids = [legacy[1]["id"], legacy[0]["id"]]
    with database.connect() as conn:
        insert_receipt(
            conn,
            uuid4(),
            records["teacher_a"],
            uuid4(),
            "a" * 64,
            {
                "questionCount": 2,
                "mediaCount": 0,
                "items": [
                    {"importKey": f"old-{n}", "questionId": question_id}
                    for n, question_id in enumerate(legacy_ids, start=1)
                ],
            },
        )

    payload = question_payload(expectedUpdatedAt=oldest["updatedAt"])
    payload["content"]["knowledgePointIds"] = [str(POINT_A)]
    payload["content"]["stem"][0]["text"] = "后来更新的最早题目"
    updated = request_write(client, "PUT", "/teacher/questions/" + oldest["id"], payload)
    assert updated.status_code == 200

    path = API + "/teacher/questions"
    expected = [newest["id"], *imported_ids, middle["id"], *legacy_ids, oldest["id"]]
    for node in [POINT_A, kid("sciencelesson"), kid("sciencebook")]:
        found = []
        for page in range(1, 5):
            response = client.get(
                path,
                params={
                    "status": "all",
                    "order": "created",
                    "knowledgeNodeIds": str(node),
                    "page": page,
                    "pageSize": 3,
                },
            )
            assert response.status_code == 200, response.text
            data = response.json()
            assert data["total"] == 8
            found.extend(row["id"] for row in data["items"])
        assert found == expected

    assert client.get(path).json()["items"][0]["id"] == oldest["id"]
    assert_error(client.get(path, params={"order": "unknown"}), 422, "VALIDATION_ERROR")
