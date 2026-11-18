"""ID selection, directory boundaries and immutable historical knowledge snapshots."""

from copy import deepcopy
from uuid import uuid4

import pytest

from app.modules.questions.content import writable

from .knowledge_support import MATH_POINT, POINT_A, POINT_B, POINT_C, kid
from .paper_support import create_paper, new_item, paper_snapshot, save_body
from .question_support import create_question, question_payload
from .roster_support import request_write, snapshot_rows
from .test_foundation_api import API, assert_error, login
from .test_question_imports import bundle, upload, zip_bytes


def patch_node(client, node_id, **changes):
    node = client.get(API + "/teacher/knowledge-nodes/" + str(node_id)).json()
    body = {key: node[key] for key in ["name", "sortOrder", "status"]}
    if node["nodeType"] == "point":
        body.update(
            {key: node[key] for key in ["description", "boundary", "sourceRefs", "contentScope"]}
        )
    return request_write(
        client,
        "PATCH",
        "/teacher/knowledge-nodes/" + str(node_id),
        {**body, **changes, "expectedUpdatedAt": node["updatedAt"]},
    )


def update_question(client, question, ids=None, **changes):
    body = {
        "content": writable(deepcopy(question["content"])),
        "defaultScore": question["defaultScore"],
        "expectedUpdatedAt": question["updatedAt"],
    }
    if ids is not None:
        body["content"]["knowledgePointIds"] = [str(value) for value in ids]
    body["content"].update(changes)
    return request_write(client, "PUT", "/teacher/questions/" + question["id"], body)


def test_directory_readable_by_teacher_maintenance_requires_separate_authority(client):
    login(client, "fixture.teacher.b")
    response = client.get(API + "/teacher/knowledge-nodes")
    assert response.status_code == 200
    assert len(response.json()["items"]) == 10
    assert_error(patch_node(client, POINT_A, name="另一个名称"), 403, "FORBIDDEN")
    client.cookies.clear()
    login(client, "fixture.student")
    assert_error(client.get(API + "/teacher/knowledge-nodes"), 403, "FORBIDDEN")


@pytest.mark.parametrize("name", ["", "有 空格", "换\n行", "不\u3000可", "多/层"])
def test_directory_rejects_blank_or_path_label_names(client, name):
    login(client)
    assert_error(patch_node(client, POINT_A, name=name), 422, "VALIDATION_ERROR")


def test_directory_immutable_fields_duplicate_name_and_stale_token(client):
    login(client)
    before = client.get(API + "/teacher/knowledge-nodes/" + str(POINT_A)).json()
    assert_error(
        request_write(
            client,
            "PATCH",
            "/teacher/knowledge-nodes/" + str(POINT_A),
            {
                "name": "观察",
                "expectedUpdatedAt": before["updatedAt"],
                "parentId": str(kid("mathlesson")),
            },
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(patch_node(client, POINT_A, name="控制变量"), 409, "KNOWLEDGE_NODE_CONFLICT")
    changed = patch_node(client, POINT_A, status="inactive")
    assert changed.status_code == 200
    assert_error(patch_node(client, POINT_B, name="观察"), 409, "KNOWLEDGE_NODE_CONFLICT")
    assert_error(
        request_write(
            client,
            "PATCH",
            "/teacher/knowledge-nodes/" + str(POINT_A),
            {
                "name": "观察",
                "description": "验证内容",
                "contentScope": "textbook",
                "expectedUpdatedAt": before["updatedAt"],
            },
        ),
        409,
        "UPDATE_CONFLICT",
    )


@pytest.mark.parametrize("ids", [[], [str(POINT_A)] * 2, [str(uuid4()) for _ in range(21)]])
def test_question_point_list_count_and_duplicates_rejected(client, ids):
    login(client)
    payload = question_payload()
    payload["content"]["knowledgePointIds"] = ids
    assert_error(
        request_write(client, "POST", "/teacher/questions", payload), 422, "VALIDATION_ERROR"
    )


@pytest.mark.parametrize("ids", [[str(uuid4())], [str(kid("sciencelesson"))], [str(MATH_POINT)]])
def test_question_unknown_wrong_level_and_subject_rejected(client, ids):
    login(client)
    payload = question_payload()
    payload["content"]["knowledgePointIds"] = ids
    assert_error(
        request_write(client, "POST", "/teacher/questions", payload),
        422,
        "INVALID_KNOWLEDGE_SELECTION",
    )


def test_link_only_update_changes_token_reorder_does_not_and_old_inactive_is_retained(
    client, database
):
    login(client)
    question = create_question(client)
    before = snapshot_rows(
        database, "SELECT * FROM public.questions WHERE id=%s", (question["id"],)
    )[0]
    changed = update_question(client, question, [POINT_A])
    assert changed.status_code == 200
    assert changed.json()["updatedAt"] != question["updatedAt"]
    after = snapshot_rows(
        database, "SELECT * FROM public.questions WHERE id=%s", (question["id"],)
    )[0]
    assert {key: value for key, value in before.items() if key != "updated_at"} == {
        key: value for key, value in after.items() if key != "updated_at"
    }
    assert_error(update_question(client, question, [POINT_B]), 409, "UPDATE_CONFLICT")
    assert patch_node(client, POINT_A, status="inactive").status_code == 200
    kept = update_question(client, changed.json(), [POINT_A], rubric="保留停用点后修改说明")
    assert kept.status_code == 200
    assert kept.json()["content"]["knowledgeTags"][-1] == "观察"
    assert kept.json()["content"]["knowledgeGroups"]["points"][0]["selectable"] is False
    assert_error(
        update_question(client, kept.json(), [POINT_A], subject="数学"),
        422,
        "INVALID_KNOWLEDGE_SELECTION",
    )
    replaced = update_question(client, kept.json(), [POINT_C])
    assert replaced.status_code == 200
    assert_error(
        update_question(client, replaced.json(), [POINT_A]), 422, "INVALID_KNOWLEDGE_SELECTION"
    )
    payload = question_payload()
    payload["content"]["knowledgePointIds"] = [str(POINT_A)]
    assert_error(
        request_write(client, "POST", "/teacher/questions", payload),
        422,
        "INVALID_KNOWLEDGE_SELECTION",
    )


def test_parent_stop_prevents_new_selection_and_filter_any_all_deduplicates_questions(client):
    login(client)
    first = create_question(client)
    second_body = question_payload()
    second_body["content"]["knowledgePointIds"] = [str(POINT_C)]
    create_question(client, second_body)
    root = str(kid("sciencebook"))
    response = client.get(
        API + "/teacher/questions",
        params={"knowledgeNodeIds": root + "," + str(POINT_A), "knowledgeMatch": "any"},
    )
    assert response.status_code == 200 and response.json()["total"] == 2
    response = client.get(
        API + "/teacher/questions",
        params={"knowledgeNodeIds": root + "," + str(POINT_A), "knowledgeMatch": "all"},
    )
    assert response.status_code == 200 and response.json()["total"] == 1
    assert patch_node(client, kid("scienceunit"), status="inactive").status_code == 200
    assert update_question(client, first).status_code == 200
    assert_error(
        request_write(client, "POST", "/teacher/questions", question_payload()),
        422,
        "INVALID_KNOWLEDGE_SELECTION",
    )


def test_same_name_different_lesson_remains_distinct_id_and_groups(client):
    login(client)
    lesson = request_write(
        client,
        "POST",
        "/teacher/knowledge-nodes",
        {"nodeType": "lesson", "parentId": str(kid("scienceunit")), "name": "第2课验证课"},
    )
    assert lesson.status_code == 201, lesson.text
    point = request_write(
        client,
        "POST",
        "/teacher/knowledge-nodes",
        {
            "nodeType": "point",
            "parentId": lesson.json()["id"],
            "name": "观察",
            "description": "另一课的观察",
            "contentScope": "textbook",
        },
    )
    assert point.status_code == 201, point.text
    payload = question_payload()
    payload["content"]["knowledgePointIds"] = [str(POINT_A), point.json()["id"]]
    content = create_question(client, payload)["content"]
    assert (
        len(content["knowledgeGroups"]["lessons"]) == 2
        and len(content["knowledgeGroups"]["points"]) == 2
    )
    assert len({node["id"] for node in content["knowledgeGroups"]["points"]}) == 2
    assert content["knowledgeTags"].count("观察") == 1


def test_paper_freezes_names_and_editing_never_writes_library_links(client, database):
    login(client)
    source = create_question(client)
    paper = create_paper(client, [new_item(content=source["content"], source=source["id"])])[
        "paper"
    ]
    before = paper_snapshot(database, paper["id"])
    assert patch_node(client, POINT_A, name="观察新名").status_code == 200
    reread = client.get(API + "/teacher/papers/" + paper["id"]).json()
    assert reread["items"] == paper["items"]
    saved = request_write(
        client, "PUT", "/teacher/papers/" + paper["id"], save_body(reread, title="仅改标题")
    )
    assert saved.status_code == 200, saved.text
    assert paper_snapshot(database, paper["id"])["items"] == before["items"]
    changed_items = deepcopy(saved.json()["paper"]["items"])
    changed_items[0]["content"]["knowledgePointIds"] = [str(POINT_C)]
    changed = request_write(
        client,
        "PUT",
        "/teacher/papers/" + paper["id"],
        save_body(saved.json()["paper"], items=changed_items),
    )
    assert changed.status_code == 200, changed.text
    current = client.get(API + "/teacher/questions/" + source["id"]).json()
    assert set(current["content"]["knowledgePointIds"]) == {str(POINT_A), str(POINT_B)}
    assert changed.json()["paper"]["items"][0]["content"]["knowledgePointIds"] == [str(POINT_C)]


def test_paper_disabled_inheritance_is_limited_to_own_snapshot_or_real_source(client):
    login(client)
    source = create_question(client)
    assert patch_node(client, POINT_A, status="inactive").status_code == 200
    inherited = create_paper(client, [new_item(source=source["id"], content=source["content"])])[
        "paper"
    ]
    item = new_item()
    item["content"]["knowledgePointIds"] = [str(POINT_A)]
    assert_error(
        request_write(
            client,
            "POST",
            "/teacher/papers",
            {"title": "非法继承", "subject": "科学", "items": [item]},
        ),
        422,
        "INVALID_KNOWLEDGE_SELECTION",
    )
    changed_items = deepcopy(inherited["items"])
    changed_items[0]["content"]["knowledgePointIds"] = [str(POINT_C)]
    changed = request_write(
        client,
        "PUT",
        "/teacher/papers/" + inherited["id"],
        save_body(inherited, items=changed_items),
    )
    assert changed.status_code == 200, changed.text
    restored = deepcopy(changed.json()["paper"]["items"])
    restored[0]["content"]["knowledgePointIds"] = [str(POINT_A)]
    assert_error(
        request_write(
            client,
            "PUT",
            "/teacher/papers/" + inherited["id"],
            save_body(changed.json()["paper"], items=restored),
        ),
        422,
        "INVALID_KNOWLEDGE_SELECTION",
    )


def test_unregistered_v1_is_explicitly_conversion_required(client):
    login(client)
    document, assets = bundle(kinds=("single",), images=False)
    response = upload(client, zip_bytes(document, assets))
    assert_error(response, 422, "IMPORT_VERSION_CONVERSION_REQUIRED")
    assert response.json()["error"]["message"] == "版本1导入包需转换为版本3"


def test_trusted_legacy_paper_keeps_own_names_without_inventing_ids(client, database, records):
    from psycopg.types.json import Jsonb

    from app.modules.questions.content import to_database

    login(client)
    snapshot = to_database(question_payload()["content"])
    snapshot["knowledge_tags"] = ["历史知识点"]
    paper_id, item_id = uuid4(), uuid4()
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO public.papers(id,title,subject,created_by) VALUES(%s,'历史卷','科学',%s)",
            (paper_id, records["teacher_a"]),
        )
        conn.execute(
            "INSERT INTO public.paper_items(id,paper_id,sort_order,score,question_snapshot) VALUES(%s,%s,1,3,%s)",
            (item_id, paper_id, Jsonb(snapshot)),
        )
    paper = client.get(API + "/teacher/papers/" + str(paper_id)).json()
    assert paper["items"][0]["content"]["knowledgePointIds"] == []
    assert paper["items"][0]["content"]["knowledgeTags"] == ["历史知识点"]
    before = paper_snapshot(database, paper_id)
    saved = request_write(
        client, "PUT", "/teacher/papers/" + str(paper_id), save_body(paper, title="标题修正")
    )
    assert saved.status_code == 200, saved.text
    assert paper_snapshot(database, paper_id)["items"] == before["items"]
    new_legacy = new_item()
    new_legacy["content"]["knowledgePointIds"] = []
    assert_error(
        request_write(
            client,
            "POST",
            "/teacher/papers",
            {"title": "新卷", "subject": "科学", "items": [new_legacy]},
        ),
        422,
        "INVALID_KNOWLEDGE_SELECTION",
    )


def test_link_only_racing_writers_cannot_overwrite_each_other(client, settings):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi.testclient import TestClient

    from app.main import create_app

    from .support import ORIGIN

    login(client)
    question = create_question(client)
    barrier = Barrier(2)
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other)

        def save(session, points):
            barrier.wait(timeout=5)
            return update_question(session, question, points)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(save, client, [POINT_A]), pool.submit(save, other, [POINT_C])]
            results = [future.result(timeout=15) for future in futures]
    assert sorted(result.status_code for result in results) == [200, 409]
    conflict = next(result for result in results if result.status_code == 409)
    assert_error(conflict, 409, "UPDATE_CONFLICT")


def test_reordering_same_point_set_does_not_advance_question_token(client):
    login(client)
    question = create_question(client)
    response = update_question(
        client, question, list(reversed(question["content"]["knowledgePointIds"]))
    )
    assert response.status_code == 200, response.text
    assert response.json() == question


def test_cross_unit_selection_keeps_multiple_parents_and_deduplicates_upper_filter(client):
    login(client)
    unit = request_write(
        client,
        "POST",
        "/teacher/knowledge-nodes",
        {"nodeType": "unit", "parentId": str(kid("sciencebook")), "name": "第二单元"},
    )
    assert unit.status_code == 201, unit.text
    lesson = request_write(
        client,
        "POST",
        "/teacher/knowledge-nodes",
        {"nodeType": "lesson", "parentId": unit.json()["id"], "name": "第1课跨单元"},
    )
    assert lesson.status_code == 201, lesson.text
    point = request_write(
        client,
        "POST",
        "/teacher/knowledge-nodes",
        {
            "nodeType": "point",
            "parentId": lesson.json()["id"],
            "name": "观察",
            "contentScope": "project_extension",
            "description": "跨单元关联",
        },
    )
    assert point.status_code == 201, point.text
    payload = question_payload()
    payload["content"]["knowledgePointIds"] = [str(POINT_A), point.json()["id"]]
    question = create_question(client, payload)
    assert len(question["content"]["knowledgeGroups"]["units"]) == 2
    result = client.get(
        API + "/teacher/questions",
        params={"knowledgeNodeIds": str(kid("sciencebook")), "knowledgeMatch": "all"},
    )
    assert result.status_code == 200 and result.json()["total"] == 1
