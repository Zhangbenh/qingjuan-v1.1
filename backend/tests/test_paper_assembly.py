"""Automatic assembly and recently-used labels stay read-only and permissioned."""

from __future__ import annotations

from uuid import uuid4

from app.modules.papers.assembly import allocate_counts, feasible_counts, repair_allocation

from .knowledge_support import MATH_POINT, POINT_A, POINT_B, kid
from .paper_support import create_paper, new_item
from .question_support import create_question, question_payload
from .roster_support import request_write, snapshot_rows
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login
from .test_knowledge import patch_node

BOOK = kid("sciencebook")
UNIT = kid("scienceunit")
LESSON = kid("sciencelesson")
MATH_LESSON = kid("mathlesson")


def add_lesson(database, teacher, name="第2课验证课", unit=UNIT):
    lesson, point = uuid4(), uuid4()
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,created_by,updated_by) VALUES(%s,'lesson',%s,%s,%s,%s)",
            (lesson, unit, name, teacher, teacher),
        )
        conn.execute(
            "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,content_scope,description,boundary,source_refs,created_by,updated_by) VALUES(%s,'point',%s,%s,'textbook','验证内容','','[]',%s,%s)",
            (point, lesson, name + "点", teacher, teacher),
        )
    return lesson, point


def add_book_lesson(database, teacher, grade=6):
    book, unit, lesson, point = uuid4(), uuid4(), uuid4(), uuid4()
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,subject,publisher,edition,grade_level,volume,created_by,updated_by) VALUES(%s,'book',NULL,'六年级上册','科学','验证出版社','验证版',%s,'上册',%s,%s)",
            (book, grade, teacher, teacher),
        )
        for node, kind, parent, label in [
            (unit, "unit", book, "跨册单元"),
            (lesson, "lesson", unit, "跨册课时"),
        ]:
            conn.execute(
                "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,created_by,updated_by) VALUES(%s,%s,%s,%s,%s,%s)",
                (node, kind, parent, label, teacher, teacher),
            )
        conn.execute(
            "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,content_scope,description,boundary,source_refs,created_by,updated_by) VALUES(%s,'point',%s,'跨册点','textbook','验证内容','','[]',%s,%s)",
            (point, lesson, teacher, teacher),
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
        "lessonIds": [str(LESSON)],
        **changes,
    }
    return request_write(client, "POST", "/teacher/papers/auto-assembly/scope", body)


def draw(client, **changes):
    body = {
        "subject": "科学",
        "lessonCounts": [{"lessonId": str(LESSON), "count": 1}],
        **changes,
    }
    return request_write(client, "POST", "/teacher/papers/auto-assembly/draw", body)


def test_allocation_minimum_one_caps_and_short_total():
    allocated = allocate_counts({"a": 5, "b": 3, "c": 2}, 5, {"a": 5, "b": 3, "c": 2})
    assert sum(allocated.values()) == 5
    assert all(allocated[key] >= 1 for key in allocated)
    assert allocated["a"] >= allocated["b"] >= allocated["c"]
    capped = allocate_counts({"a": 1, "b": 9}, 8, {"a": 1, "b": 9})
    assert capped == {"a": 1, "b": 7}
    short = allocate_counts({"small": 1, "large": 9, "empty": 0}, 1, {"small": 1, "large": 9, "empty": 0})
    assert short == {"small": 0, "large": 1, "empty": 0}
    zero = allocate_counts({"a": 0, "b": 4}, 2, {"a": 0, "b": 4})
    assert zero == {"a": 0, "b": 2}
    pools = {"a": {"q1"}, "b": {"q1", "q2"}}
    repaired = repair_allocation(pools, {"a": 1, "b": 1}, {"a": 1, "b": 2}, 2, {"a": 1, "b": 1})
    assert sum(repaired.values()) == 2
    assert feasible_counts(pools, repaired)
    assert repaired["a"] + repaired["b"] == 2
    kept = repair_allocation(
        {"a": {"q1", "q3"}, "b": {"q2", "q3"}},
        {"a": 2, "b": 0},
        {"a": 2, "b": 2},
        2,
        {"a": 1, "b": 1},
    )
    assert kept["a"] >= 1 and kept["b"] >= 1
    assert feasible_counts({"a": {"q1", "q3"}, "b": {"q2", "q3"}}, kept)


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
    allocation = {item["lessonId"]: item["count"] for item in body["allocation"]}
    assert sum(allocation.values()) == 3
    assert allocation[str(LESSON)] >= 1 and allocation[str(lesson_b)] >= 1
    drawn = draw(
        client,
        lessonCounts=[
            {"lessonId": str(LESSON), "count": 2},
            {"lessonId": str(lesson_b), "count": 1},
        ],
    )
    assert drawn.status_code == 200, drawn.text
    assert_contract(drawn, "AutoAssemblyDraw")
    ids = [item["questionId"] for item in drawn.json()["items"]]
    assert len(ids) == len(set(ids)) == 3
    assert set(ids) <= {first["id"], shared["id"], second["id"]}
    item = drawn.json()["items"][0]
    assert item["stem"] and item["referenceAnswer"] is not None
    assert "explanation" in item


def test_minimum_one_short_total_zero_usable_and_locked_floor(client, records, database):
    login(client)
    lesson_b, point_b = add_lesson(database, records["teacher_a"])
    lesson_c, _point_c = add_lesson(database, records["teacher_a"], "第3课空课")
    questions_a = [make_question(client, f"甲{index}", [POINT_A]) for index in range(4)]
    make_question(client, "乙1", [point_b])
    short = scope(
        client,
        lessonIds=[str(LESSON), str(lesson_b), str(lesson_c)],
        totalCount=1,
    )
    assert short.status_code == 200, short.text
    allocation = {item["lessonId"]: item["count"] for item in short.json()["allocation"]}
    assert allocation[str(LESSON)] == 1
    assert allocation[str(lesson_b)] == 0
    assert allocation[str(lesson_c)] == 0
    even = scope(
        client,
        lessonIds=[str(LESSON), str(lesson_b)],
        totalCount=3,
    )
    even_counts = {item["lessonId"]: item["count"] for item in even.json()["allocation"]}
    assert even_counts[str(LESSON)] >= 1 and even_counts[str(lesson_b)] >= 1
    locked = scope(
        client,
        lessonIds=[str(LESSON), str(lesson_b)],
        totalCount=3,
        lockedQuestions=[{"questionId": questions_a[0]["id"], "lessonId": str(LESSON)}],
    )
    assert locked.status_code == 200, locked.text
    locked_counts = {item["lessonId"]: item["count"] for item in locked.json()["allocation"]}
    assert locked_counts[str(LESSON)] >= 1
    drawn = draw(
        client,
        lessonCounts=[
            {"lessonId": str(LESSON), "count": 2},
            {"lessonId": str(lesson_b), "count": 1},
        ],
        lockedQuestions=[{"questionId": questions_a[0]["id"], "lessonId": str(LESSON)}],
    )
    assert drawn.status_code == 200, drawn.text
    assert questions_a[0]["id"] in [item["questionId"] for item in drawn.json()["items"]]


def test_scope_accepts_lessons_from_several_books_and_rejects_wrong_or_inactive(
    client, records, database
):
    other_lesson, other_point = add_book_lesson(database, records["teacher_a"])
    login(client)
    make_question(client, "本册题", [POINT_A])
    make_question(client, "跨册题", [other_point])
    mixed = scope(client, lessonIds=[str(LESSON), str(other_lesson)], totalCount=2)
    assert mixed.status_code == 200, mixed.text
    assert {item["bookName"] for item in mixed.json()["lessons"]} == {"五年级上册", "六年级上册"}
    wrong = scope(client, lessonIds=[str(MATH_LESSON)], totalCount=1)
    assert_error(wrong, 422, "VALIDATION_ERROR")
    inactive = patch_node(client, LESSON, status="inactive")
    assert inactive.status_code == 200, inactive.text
    denied = scope(client, lessonIds=[str(LESSON)], totalCount=1)
    assert_error(denied, 422, "VALIDATION_ERROR")
    restored = patch_node(client, LESSON, status="active")
    assert restored.status_code == 200, restored.text
    assert MATH_POINT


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
    zero = scope(
        client,
        lessonIds=[str(LESSON), str(lesson_b)],
        totalCount=2,
        lessonCounts=[
            {"lessonId": str(LESSON), "count": 2},
            {"lessonId": str(lesson_b), "count": 0},
        ],
    )
    assert zero.status_code == 200, zero.text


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
        json={"subject": "科学", "lessonIds": [str(LESSON)]},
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
