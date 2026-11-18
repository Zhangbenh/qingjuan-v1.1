"""Directory-management permissions and snapshot-consistent, owner-safe usage totals."""

from copy import deepcopy
from datetime import datetime
from uuid import uuid4

import pytest

from .knowledge_support import MATH_POINT, POINT_A, POINT_B, POINT_C, kid
from .question_support import create_question, question_payload
from .roster_support import request_write, snapshot_rows
from .test_foundation_api import API, assert_contract, assert_error, login
from .test_knowledge import patch_node


def usage(client, node_id):
    response = client.get(API + "/teacher/knowledge-nodes/" + str(node_id) + "/usage")
    assert response.status_code == 200, response.text
    assert_contract(response, "KnowledgeNodeUsage")
    return response.json()


def question_for(client, points, *, subject="科学"):
    payload = question_payload()
    payload["content"].update(subject=subject, knowledgePointIds=[str(point) for point in points])
    return create_question(client, payload)


def add_node(client, kind, parent, name, **extra):
    response = request_write(
        client,
        "POST",
        "/teacher/knowledge-nodes",
        {"nodeType": kind, "parentId": str(parent) if parent else None, "name": name, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def archive(client, question):
    response = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + question["id"] + "/status",
        {"status": "archived", "expectedUpdatedAt": question["updatedAt"]},
    )
    assert response.status_code == 200, response.text


def test_directory_permissions_are_server_computed_for_maintainer_and_teacher(client):
    login(client)
    response = client.get(API + "/teacher/knowledge-nodes")
    assert response.status_code == 200
    assert response.json()["permissions"] == {"canManage": True}
    assert_contract(response, "KnowledgeNodeList")
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    response = client.get(API + "/teacher/knowledge-nodes")
    assert response.status_code == 200
    assert response.json()["permissions"] == {"canManage": False}
    assert_error(patch_node(client, POINT_A, name="无权改名"), 403, "FORBIDDEN")
    assert_error(
        request_write(
            client,
            "POST",
            "/teacher/knowledge-nodes",
            {"nodeType": "unit", "parentId": str(kid("sciencebook")), "name": "无权新建"},
        ),
        403,
        "FORBIDDEN",
    )


def test_usage_requires_an_authenticated_teacher(client):
    assert_error(
        client.get(API + "/teacher/knowledge-nodes/" + str(POINT_A) + "/usage"),
        401,
        "SESSION_REQUIRED",
    )
    login(client, "fixture.student")
    assert_error(
        client.get(API + "/teacher/knowledge-nodes/" + str(POINT_A) + "/usage"),
        403,
        "FORBIDDEN",
    )


def test_usage_keeps_global_maintenance_totals_separate_from_question_read_authority(
    client, database
):
    login(client)
    owner_question = question_for(client, [POINT_A, POINT_B])
    archived = question_for(client, [POINT_A])
    archive(client, archived)
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    private_question = question_for(client, [POINT_A, POINT_B])
    question_for(client, [MATH_POINT], subject="数学")
    # The API's timestamp comes from PostgreSQL, whose Docker VM clock can
    # differ from the host by milliseconds. Bound it with that same server.
    with database.connect() as connection:
        before = connection.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        data = usage(client, POINT_A)
        after = connection.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    assert data["myQuestions"] == {"active": 1, "archived": 0, "total": 1}
    assert data["catalogQuestions"] is None
    assert set(data) == {
        "nodeId",
        "nodeUpdatedAt",
        "asOf",
        "coveredPointCount",
        "selectablePointCount",
        "myQuestions",
        "catalogQuestions",
    }
    assert before <= datetime.fromisoformat(data["asOf"]) <= after
    assert data["coveredPointCount"] == data["selectablePointCount"] == 1
    listed = client.get(
        API + "/teacher/questions",
        params={"knowledgeNodeIds": str(POINT_A), "status": "all"},
    ).json()
    assert listed["total"] == 1 and listed["items"][0]["id"] == private_question["id"]
    assert_error(
        client.get(API + "/teacher/questions/" + owner_question["id"]), 404, "RESOURCE_NOT_FOUND"
    )

    client.cookies.clear()
    login(client)
    maintainer = usage(client, POINT_A)
    assert maintainer["myQuestions"] == {"active": 1, "archived": 1, "total": 2}
    assert maintainer["catalogQuestions"] == {"active": 2, "archived": 1, "total": 3}
    assert private_question["id"] not in str(maintainer)
    assert_error(
        client.get(API + "/teacher/questions/" + private_question["id"]), 404, "RESOURCE_NOT_FOUND"
    )


def test_usage_counts_point_lesson_unit_and_book_without_duplicate_questions(client):
    login(client)
    unit = add_node(client, "unit", kid("sciencebook"), "第二验证单元")
    lesson = add_node(client, "lesson", unit, "第二单元第1课")
    point = add_node(
        client,
        "point",
        lesson,
        "跨单元观察",
        contentScope="project_extension",
        description="跨单元验证",
    )
    question_for(client, [POINT_A, POINT_B, point])
    question_for(client, [POINT_B, POINT_C])
    archived = question_for(client, [POINT_A, point])
    archive(client, archived)
    question_for(client, [MATH_POINT], subject="数学")
    expected = {
        str(POINT_A): (1, {"active": 1, "archived": 1, "total": 2}),
        str(kid("sciencelesson")): (3, {"active": 2, "archived": 1, "total": 3}),
        str(kid("scienceunit")): (3, {"active": 2, "archived": 1, "total": 3}),
        str(kid("sciencebook")): (4, {"active": 2, "archived": 1, "total": 3}),
        unit: (1, {"active": 1, "archived": 1, "total": 2}),
    }
    for node, (point_count, counts) in expected.items():
        data = usage(client, node)
        assert data["nodeId"] == node
        assert data["coveredPointCount"] == data["selectablePointCount"] == point_count
        assert data["myQuestions"] == data["catalogQuestions"] == counts


@pytest.mark.parametrize("kind", ["unit", "lesson"])
def test_usage_empty_subtrees_return_zero_counts(client, kind):
    login(client)
    node = add_node(client, kind, kid("sciencebook" if kind == "unit" else "scienceunit"), "空目录")
    data = usage(client, node)
    assert data["coveredPointCount"] == data["selectablePointCount"] == 0
    assert (
        data["myQuestions"] == data["catalogQuestions"] == {"active": 0, "archived": 0, "total": 0}
    )


def test_usage_tracks_effective_activity_without_rewriting_existing_links_or_snapshots(
    client, database
):
    from .paper_support import create_paper, new_item, paper_snapshot

    login(client)
    question = question_for(client, [POINT_A, POINT_B])
    paper = create_paper(client, [new_item(content=question["content"], source=question["id"])])[
        "paper"
    ]
    original_paper = paper_snapshot(database, paper["id"])
    original_links = snapshot_rows(
        database, "SELECT * FROM public.question_knowledge_links ORDER BY question_id,point_id"
    )
    assert patch_node(client, POINT_A, status="inactive").status_code == 200
    assert usage(client, POINT_A)["selectablePointCount"] == 0
    assert usage(client, kid("sciencelesson"))["selectablePointCount"] == 2
    assert patch_node(client, kid("scienceunit"), status="inactive").status_code == 200
    disabled = usage(client, kid("sciencebook"))
    assert disabled["coveredPointCount"] == 3 and disabled["selectablePointCount"] == 0
    assert disabled["myQuestions"]["total"] == 1
    assert patch_node(client, POINT_A, status="active").status_code == 200
    assert usage(client, POINT_A)["selectablePointCount"] == 0
    assert patch_node(client, POINT_A, status="inactive").status_code == 200
    assert patch_node(client, kid("scienceunit"), status="active").status_code == 200
    restored = usage(client, kid("sciencebook"))
    assert restored["selectablePointCount"] == 2
    assert (
        snapshot_rows(
            database, "SELECT * FROM public.question_knowledge_links ORDER BY question_id,point_id"
        )
        == original_links
    )
    assert paper_snapshot(database, paper["id"]) == original_paper


def test_usage_change_is_committed_snapshot_not_a_node_edit_token(client, database, records):
    login(client, "fixture.teacher.b")
    original = question_for(client, [POINT_A])
    client.cookies.clear()
    login(client)
    before = usage(client, POINT_A)
    assert before["catalogQuestions"]["total"] == 1
    with database.connect() as connection:
        new_id = uuid4()
        connection.execute(
            """INSERT INTO public.questions(id,question_type,subject,stem,options,blank_count,
            reference_answer,rubric,knowledge_tags,default_score,created_by)
            SELECT %s,question_type,subject,stem,options,blank_count,reference_answer,rubric,
              knowledge_tags,default_score,created_by FROM public.questions WHERE id=%s""",
            (new_id, original["id"]),
        )
        connection.execute(
            "INSERT INTO public.question_knowledge_links(question_id,point_id,created_by) VALUES(%s,%s,%s)",
            (new_id, POINT_A, records["teacher_b"]),
        )
        uncommitted = usage(client, POINT_A)
        assert uncommitted["catalogQuestions"] == before["catalogQuestions"]
    after = usage(client, POINT_A)
    assert after["catalogQuestions"]["total"] == 2
    assert after["nodeUpdatedAt"] == before["nodeUpdatedAt"]
    assert after["asOf"] >= before["asOf"]
    for data in [before, uncommitted, after]:
        for counts in [data["myQuestions"], data["catalogQuestions"]]:
            assert counts["total"] == counts["active"] + counts["archived"]


def test_status_write_preserves_all_node_content_and_rejects_an_old_version(client):
    login(client)
    changed = patch_node(
        client,
        POINT_A,
        sortOrder=8,
        description="完整考查说明",
        boundary="内容边界",
        contentScope="textbook_extension",
        sourceRefs=[
            {"title": "核对教材", "url": "https://example.com/textbook", "location": "第5页"}
        ],
    )
    assert changed.status_code == 200, changed.text
    initial = changed.json()
    body = {
        key: deepcopy(initial[key])
        for key in [
            "name",
            "sortOrder",
            "status",
            "description",
            "boundary",
            "sourceRefs",
            "contentScope",
        ]
    }
    response = request_write(
        client,
        "PATCH",
        "/teacher/knowledge-nodes/" + str(POINT_A),
        {**body, "status": "inactive", "expectedUpdatedAt": initial["updatedAt"]},
    )
    assert response.status_code == 200, response.text
    assert {key: response.json()[key] for key in body if key != "status"} == {
        key: value for key, value in body.items() if key != "status"
    }
    assert_error(
        request_write(
            client,
            "PATCH",
            "/teacher/knowledge-nodes/" + str(POINT_A),
            {**body, "expectedUpdatedAt": initial["updatedAt"]},
        ),
        409,
        "UPDATE_CONFLICT",
    )


def test_usage_rejects_unknown_node_and_query_parameters(client):
    login(client)
    assert_error(
        client.get(API + "/teacher/knowledge-nodes/" + str(uuid4()) + "/usage"),
        404,
        "RESOURCE_NOT_FOUND",
    )
    for suffix in ["?status=all", "?keyword=first&keyword=second", "?canManage=true"]:
        assert_error(
            client.get(API + "/teacher/knowledge-nodes/" + str(POINT_A) + "/usage" + suffix),
            422,
            "VALIDATION_ERROR",
        )


def test_directory_sort_order_matches_database_integer_range(client):
    login(client)
    accepted = patch_node(client, POINT_A, sortOrder=2147483647)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["sortOrder"] == 2147483647
    assert_error(patch_node(client, POINT_A, sortOrder=2147483648), 422, "VALIDATION_ERROR")
    assert_error(
        request_write(
            client,
            "POST",
            "/teacher/knowledge-nodes",
            {
                "nodeType": "unit",
                "parentId": str(kid("sciencebook")),
                "name": "显示顺序越界",
                "sortOrder": 2147483648,
            },
        ),
        422,
        "VALIDATION_ERROR",
    )
