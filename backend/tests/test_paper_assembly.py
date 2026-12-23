"""Automatic assembly and recently-used labels stay read-only and permissioned."""

from __future__ import annotations

from uuid import uuid4

from app.modules.papers.assembly import allocate_counts, feasible_counts, repair_allocation

from .knowledge_support import POINT_A, POINT_B, kid
from .paper_support import create_paper, new_item
from .question_support import create_question, question_payload
from .roster_support import request_write, snapshot_rows
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login

BOOK = kid("sciencebook")
UNIT = kid("scienceunit")
LESSON = kid("sciencelesson")


def add_lesson(database, teacher, name="第2课验证课"):
    lesson, point = uuid4(), uuid4()
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,created_by,updated_by) VALUES(%s,'lesson',%s,%s,%s,%s)",
            (lesson, UNIT, name, teacher, teacher),
        )
        conn.execute(
            "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,content_scope,description,boundary,source_refs,created_by,updated_by) VALUES(%s,'point',%s,%s,'textbook','验证内容','','[]',%s,%s)",
            (point, lesson, name + "点", teacher, teacher),
        )
    return lesson, point


def make_question(client, stem, points, *, status=None):
    payload = question_payload()
    payload["content"]["stem"] = [{"type": "text", "text": stem}]
    payload["content"]["knowledgePointIds"] = [str(point) for point in points]
    if status:
        payload["status"] = status
    return create_question(client, payload)


def scope(client, **changes):
    body = {
        "subject": "科学",
        "bookId": str(BOOK),
        "lessonIds": [str(LESSON)],
        **changes,
    }
    return request_write(client, "POST", "/teacher/papers/auto-assembly/scope", body)


def draw(client, **changes):
    body = {
        "subject": "科学",
        "bookId": str(BOOK),
        "lessonCounts": [{"lessonId": str(LESSON), "count": 1}],
        **changes,
    }
    return request_write(client, "POST", "/teacher/papers/auto-assembly/draw", body)


def test_allocation_proportion_rounding_caps_and_manual_counts():
    weights = {"a": 5, "b": 3, "c": 2}
    caps = dict(weights)
    allocated = allocate_counts(weights, 5, caps)
    assert sum(allocated.values()) == 5
    assert allocated["a"] >= allocated["b"] >= allocated["c"]
    assert all(allocated[key] <= caps[key] for key in caps)
    capped = allocate_counts({"a": 1, "b": 9}, 8, {"a": 1, "b": 9})
    assert capped == {"a": 1, "b": 7}
    pools = {"a": {"q1"}, "b": {"q1", "q2"}}
    repaired = repair_allocation(pools, {"a": 1, "b": 1}, {"a": 1, "b": 2}, 2)
    assert sum(repaired.values()) == 2
    assert feasible_counts(pools, repaired)


def test_scope_counts_unique_questions_linked_to_two_lessons(client, records, database):
    login(client)
    lesson_b, point_b = add_lesson(database, records["teacher_a"])
    first = make_question(client, "第一课题", [POINT_A])
    shared = make_question(client, "跨课题", [POINT_A, point_b])
    second = make_question(client, "第二课题", [point_b])
    response = scope(
        client,
        lessonIds=[str(LESSON), str(lesson_b)],
        totalCount=3,
    )
    assert response.status_code == 200, response.text
    assert_contract(response, "AutoAssemblyScope")
    body = response.json()
    assert body["usableCount"] == 3
    counts = {item["lessonId"]: item["usableCount"] for item in body["lessons"]}
    assert counts[str(LESSON)] == 2
    assert counts[str(lesson_b)] == 2
    assert sum(item["count"] for item in body["allocation"]) == 3
    drawn = draw(
        client,
        lessonCounts=[
            {"lessonId": str(LESSON), "count": 2},
            {"lessonId": str(lesson_b), "count": 1},
        ],
    )
    assert drawn.status_code == 200, drawn.text
    ids = [item["questionId"] for item in drawn.json()["items"]]
    assert len(ids) == len(set(ids)) == 3
    assert set(ids) <= {first["id"], shared["id"], second["id"]}


def test_draw_excludes_existing_locked_and_archived_questions(client, records, database):
    login(client)
    active = [make_question(client, f"可用{index}", [POINT_A]) for index in range(4)]
    archived = make_question(client, "已归档题", [POINT_B])
    request_write(
        client,
        "PATCH",
        f"/teacher/questions/{archived['id']}/status",
        {"status": "archived", "expectedUpdatedAt": archived["updatedAt"]},
    )
    paper = create_paper(
        client,
        [new_item(source=active[0]["id"], content=active[0]["content"], score=3.5)],
    )["paper"]
    drawn = draw(
        client,
        lessonCounts=[{"lessonId": str(LESSON), "count": 2}],
        excludeQuestionIds=[active[0]["id"]],
        exceptPaperId=paper["id"],
        lockedQuestions=[{"questionId": active[1]["id"], "lessonId": str(LESSON)}],
    )
    assert drawn.status_code == 200, drawn.text
    assert_contract(drawn, "AutoAssemblyDraw")
    ids = [item["questionId"] for item in drawn.json()["items"]]
    assert active[0]["id"] not in ids
    assert archived["id"] not in ids
    assert active[1]["id"] in ids
    assert len(ids) == 2


def test_shortage_and_swap_without_alternative_are_explicit(client, records):
    login(client)
    only = make_question(client, "唯一可用题", [POINT_A])
    shortage = scope(client, totalCount=2)
    assert_error(shortage, 422, "VALIDATION_ERROR")
    assert "最多抽取1道" in shortage.json()["error"]["fieldErrors"][0]["message"]
    drawn = draw(client, lessonCounts=[{"lessonId": str(LESSON), "count": 1}])
    assert drawn.status_code == 200
    swap = draw(
        client,
        lessonCounts=[{"lessonId": str(LESSON), "count": 1}],
        keepQuestions=[],
        replaceQuestionId=only["id"],
        replaceLessonId=str(LESSON),
    )
    assert_error(swap, 422, "VALIDATION_ERROR")
    assert "没有别的题目可以替换" in swap.json()["error"]["fieldErrors"][0]["message"]


def test_manual_lesson_counts_cannot_exceed_or_silently_shrink(client, records, database):
    login(client)
    lesson_b, point_b = add_lesson(database, records["teacher_a"])
    make_question(client, "甲课1", [POINT_A])
    make_question(client, "甲课2", [POINT_A])
    make_question(client, "乙课1", [point_b])
    too_many = scope(
        client,
        lessonIds=[str(LESSON), str(lesson_b)],
        totalCount=3,
        lessonCounts=[
            {"lessonId": str(LESSON), "count": 3},
            {"lessonId": str(lesson_b), "count": 0},
        ],
    )
    assert_error(too_many, 422, "VALIDATION_ERROR")
    ok = scope(
        client,
        lessonIds=[str(LESSON), str(lesson_b)],
        totalCount=2,
        lessonCounts=[
            {"lessonId": str(LESSON), "count": 1},
            {"lessonId": str(lesson_b), "count": 1},
        ],
    )
    assert ok.status_code == 200, ok.text
    assert [item["count"] for item in ok.json()["allocation"]] == [1, 1]


def test_draw_and_scope_write_nothing_and_enforce_permissions(client, records, database):
    login(client)
    question = make_question(client, "权限题", [POINT_A])
    before = {
        "papers": snapshot_rows(database, "SELECT * FROM public.papers ORDER BY id"),
        "items": snapshot_rows(database, "SELECT * FROM public.paper_items ORDER BY id"),
        "questions": snapshot_rows(database, "SELECT * FROM public.questions ORDER BY id"),
    }
    assert scope(client, totalCount=1).status_code == 200
    assert draw(client).status_code == 200
    after = {
        "papers": snapshot_rows(database, "SELECT * FROM public.papers ORDER BY id"),
        "items": snapshot_rows(database, "SELECT * FROM public.paper_items ORDER BY id"),
        "questions": snapshot_rows(database, "SELECT * FROM public.questions ORDER BY id"),
    }
    assert after == before
    client.post(API + "/auth/logout", headers=headers(bootstrap(client)["csrfToken"]))
    login(client, "fixture.teacher.b")
    assert scope(client, totalCount=1).status_code == 200
    other = create_paper(client, title="乙的试卷")["paper"]
    client.post(API + "/auth/logout", headers=headers(bootstrap(client)["csrfToken"]))
    login(client)
    hidden = scope(client, exceptPaperId=other["id"], totalCount=1)
    assert_error(hidden, 404, "RESOURCE_NOT_FOUND")
    client.post(API + "/auth/logout", headers=headers(bootstrap(client)["csrfToken"]))
    login(client, "fixture.student")
    denied = client.post(
        API + "/teacher/papers/auto-assembly/scope",
        headers=headers(bootstrap(client)["csrfToken"]),
        json={"subject": "科学", "bookId": str(BOOK), "lessonIds": [str(LESSON)]},
    )
    assert_error(denied, 403, "FORBIDDEN")
    assert question["id"]


def test_recently_used_labels_hide_filter_and_pagination(client, records):
    login(client)
    first = make_question(client, "最近用过甲", [POINT_A])
    second = make_question(client, "最近用过乙", [POINT_A])
    unused = make_question(client, "尚未用过", [POINT_A])
    older = create_paper(
        client,
        [new_item(source=first["id"], content=first["content"], score=3.5)],
        title="旧练习卷",
    )["paper"]
    newer = create_paper(
        client,
        [new_item(source=first["id"], content=first["content"], score=3.5)],
        title="新练习卷",
    )["paper"]
    archived = create_paper(
        client,
        [new_item(source=second["id"], content=second["content"], score=3.5)],
        title="归档卷",
    )["paper"]
    request_write(
        client,
        "PATCH",
        f"/teacher/papers/{archived['id']}/status",
        {"status": "archived", "expectedUpdatedAt": archived["updatedAt"]},
    )
    listed = client.get(
        API + "/teacher/questions",
        params={
            "subject": "科学",
            "status": "active",
            "includeRecentlyUsed": "true",
            "exceptPaperId": newer["id"],
            "pageSize": 20,
            "page": 1,
            "keyword": "最近用过",
        },
    )
    assert listed.status_code == 200, listed.text
    assert_contract(listed, "QuestionPage")
    labels = {item["id"]: item.get("recentlyUsed") for item in listed.json()["items"]}
    # The current paper is excluded, so the older paper remains the latest hint.
    assert labels[first["id"]]["paperTitle"] == "旧练习卷"
    hidden = client.get(
        API + "/teacher/questions",
        params={
            "subject": "科学",
            "status": "active",
            "hideRecentlyUsed": "true",
            "includeRecentlyUsed": "true",
            "pageSize": 20,
        },
    )
    assert hidden.status_code == 200, hidden.text
    hidden_ids = {item["id"] for item in hidden.json()["items"]}
    assert first["id"] not in hidden_ids
    assert unused["id"] in hidden_ids
    assert second["id"] in hidden_ids
    assert older["id"] != newer["id"]
