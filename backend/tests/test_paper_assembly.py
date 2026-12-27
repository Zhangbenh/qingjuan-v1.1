"""Automatic assembly and recently-used labels stay read-only and permissioned."""

from __future__ import annotations

import random
from collections import defaultdict
from uuid import uuid4

from app.modules.papers import assembly
from app.modules.papers.assembly import allocate_counts, feasible_counts, repair_allocation

from .knowledge_support import MATH_POINT, POINT_A, POINT_B, POINT_C, kid
from .paper_support import create_paper, new_item, save_body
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
        "pointIds": [str(POINT_A)],
        **changes,
    }
    return request_write(client, "POST", "/teacher/papers/auto-assembly/scope", body)


def draw(client, **changes):
    body = {
        "subject": "科学",
        "pointCounts": [{"pointId": str(POINT_A), "count": 1}],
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


def _reference_max_flow(pools, counts):
    """Old full max-flow check, kept only as the differential reference."""
    lessons = [lesson for lesson, count in counts.items() if count > 0]
    questions = sorted({qid for lesson in lessons for qid in pools.get(lesson, ())})
    source, sink = ("s",), ("t",)
    graph = defaultdict(dict)

    def add(left, right, capacity):
        graph[left][right] = graph[left].get(right, 0) + capacity
        graph[right].setdefault(left, 0)

    for lesson in lessons:
        add(source, ("l", lesson), counts[lesson])
        for question in pools.get(lesson, ()):
            add(("l", lesson), ("q", question), 1)
    for question in questions:
        add(("q", question), sink, 1)

    flow = 0
    needed = sum(counts[lesson] for lesson in lessons)
    while True:
        parent = {source: None}
        queue = [source]
        for node in queue:
            for nxt, capacity in graph[node].items():
                if capacity > 0 and nxt not in parent:
                    parent[nxt] = node
                    queue.append(nxt)
                    if nxt == sink:
                        break
            if sink in parent:
                break
        if sink not in parent:
            break
        increment = needed - flow
        node = sink
        while parent[node] is not None:
            increment = min(increment, graph[parent[node]][node])
            node = parent[node]
        node = sink
        while parent[node] is not None:
            graph[parent[node]][node] -= increment
            graph[node][parent[node]] += increment
            node = parent[node]
        flow += increment
        if flow >= needed:
            return True
    return flow >= needed


def _reference_repair(pools, allocation, caps, total, floors=None):
    current = dict(allocation)
    floors = {key: max(0, (floors or {}).get(key, 0)) for key in caps}
    keys = list(caps)
    if not (_reference_max_flow(pools, current) and sum(current.values()) == total):
        current = _reference_repair_infeasible(pools, current, caps, total, floors, keys)
    return _reference_restore_floors(pools, current, caps, total, floors, keys)


def _reference_repair_infeasible(pools, current, caps, total, floors, keys):
    current = dict(current)

    def drop_one(prefer_above_floor):
        donors = [
            key
            for key in keys
            if current.get(key, 0) > (floors.get(key, 0) if prefer_above_floor else 0)
        ]
        if not donors:
            return False
        donor = max(donors, key=lambda key: (current[key], str(key)))
        current[donor] -= 1
        return True

    while sum(current.values()) > 0 and not _reference_max_flow(pools, current):
        if not drop_one(True) and not drop_one(False):
            break
    remaining = total - sum(current.values())
    order = sorted(keys, key=lambda key: (-caps.get(key, 0), str(key)))
    progressed = True
    while remaining > 0 and progressed:
        progressed = False
        for key in order:
            if remaining <= 0:
                break
            if current.get(key, 0) >= caps.get(key, 0):
                continue
            trial = dict(current)
            trial[key] = trial.get(key, 0) + 1
            if _reference_max_flow(pools, trial):
                current = trial
                remaining -= 1
                progressed = True
    return current


def _reference_restore_floors(pools, allocation, caps, total, floors, keys):
    current = dict(allocation)
    eligible = [key for key in keys if caps.get(key, 0) > 0]
    prefer_one = total >= len(eligible)
    wanted = [
        key
        for key in keys
        if caps.get(key, 0) > 0
        and current.get(key, 0) < max(floors.get(key, 0), 1 if prefer_one else 0)
    ]
    for key in sorted(wanted, key=lambda item: (-caps.get(item, 0), str(item))):
        need = max(floors.get(key, 0), 1 if prefer_one else 0)
        while current.get(key, 0) < need:
            donors = [
                other
                for other in keys
                if other != key
                and current.get(other, 0)
                > max(floors.get(other, 0), 1 if prefer_one and caps.get(other, 0) > 0 else 0)
            ]
            if not donors:
                break
            donor = max(donors, key=lambda item: (current[item], str(item)))
            trial = dict(current)
            trial[donor] -= 1
            trial[key] = trial.get(key, 0) + 1
            if sum(trial.values()) == total and _reference_max_flow(pools, trial):
                current = trial
            else:
                break
    return current


def _random_overlapping_pools(rng, lessons, questions, share):
    pools = {f"L{index}": set() for index in range(lessons)}
    for question in range(questions):
        links = 1 if rng.random() > share else rng.randint(2, min(4, lessons))
        for index in rng.sample(range(lessons), links):
            pools[f"L{index}"].add(f"Q{question}")
    return pools


def _clustered_pools(lessons, exclusive, shared, fanout):
    pools = {f"L{index}": set() for index in range(lessons)}
    number = 0
    for index in range(lessons):
        for _ in range(exclusive):
            pools[f"L{index}"].add(f"Q{number}")
            number += 1
    for shared_index in range(shared):
        question = f"S{shared_index}"
        start = (shared_index * fanout) % lessons
        for offset in range(fanout):
            pools[f"L{(start + offset) % lessons}"].add(question)
    return pools


def test_repair_matches_previous_allocation_on_overlapping_pools():
    compared = 0
    for seed in range(60):
        rng = random.Random(seed)
        lessons = rng.randint(2, 8)
        questions = rng.randint(4, 28)
        pools = _random_overlapping_pools(rng, lessons, questions, rng.choice((0.25, 0.6, 1.0)))
        caps = {key: len(pool) for key, pool in pools.items()}
        unique = len({question for pool in pools.values() for question in pool})
        if unique == 0:
            continue
        floors = {key: 0 for key in caps}
        if seed % 2 == 0:
            for key, cap in caps.items():
                floors[key] = rng.randint(0, min(2, cap))
            if sum(floors.values()) > unique:
                floors = {key: 0 for key in caps}
        totals = {
            unique,
            max(1, unique - 1),
            max(1, unique - 2),
            max(1, unique // 2),
            min(unique, max(1, lessons)),
        }
        for total in sorted(totals):
            if total < sum(floors.values()):
                continue
            proposed = allocate_counts(caps, total, caps, floors)
            expected = _reference_repair(pools, proposed, caps, total, floors)
            actual = repair_allocation(pools, proposed, caps, total, floors)
            assert actual == expected
            assert feasible_counts(pools, actual) == _reference_max_flow(pools, actual)
            compared += 1
    clustered = _clustered_pools(16, 4, 24, 3)
    caps = {key: len(pool) for key, pool in clustered.items()}
    unique = len({question for pool in clustered.values() for question in pool})
    floors = {key: 1 if index < 6 else 0 for index, key in enumerate(sorted(caps))}
    for total, locked in (
        (unique, None),
        (unique - 1, None),
        (unique - 2, floors),
        (unique, floors),
    ):
        if locked and total < sum(locked.values()):
            continue
        proposed = allocate_counts(caps, total, caps, locked)
        expected = _reference_repair(clustered, proposed, caps, total, locked)
        actual = repair_allocation(clustered, proposed, caps, total, locked)
        assert actual == expected
        compared += 1
    assert compared > 200


def test_repair_near_maximum_reuses_one_matching(monkeypatch):
    pools = _clustered_pools(56, 14, 216, 4)
    caps = {key: len(pool) for key, pool in pools.items()}
    unique = len({question for pool in pools.values() for question in pool})
    assert unique == 1000
    calls = {"count": 0}
    real = assembly.feasible_counts

    def counted(checked_pools, counts):
        calls["count"] += 1
        return real(checked_pools, counts)

    monkeypatch.setattr(assembly, "feasible_counts", counted)
    floors = {key: 1 if index < 40 else 0 for index, key in enumerate(sorted(caps))}
    for total, locked in ((unique, None), (unique - 2, None), (unique - 8, floors)):
        proposed = allocate_counts(caps, total, caps, locked)
        assert not _reference_max_flow(pools, proposed)
        repaired = repair_allocation(pools, proposed, caps, total, locked)
        assert sum(repaired.values()) == total
        assert real(pools, repaired)
        if locked:
            assert all(repaired[key] >= locked[key] for key in caps)
        assert calls["count"] == 0
        assert assembly.repair_work["full_builds"] == 1
        assert assembly.repair_work["edge_visits"] < 200_000
    manual = repair_allocation(pools, allocate_counts(caps, unique, caps), caps, unique)
    started_calls = calls["count"]
    assert assembly.feasible_counts(pools, manual)
    assert calls["count"] == started_calls + 1


def test_scope_counts_unique_questions_linked_to_two_points(client, records, database):
    login(client)
    _lesson_b, point_b = add_lesson(database, records["teacher_a"])
    first = make_question(client, "第一点题", [POINT_A])
    shared = make_question(client, "跨点题", [POINT_A, point_b])
    second = make_question(client, "第二点题", [point_b])
    response = scope(
        client,
        pointIds=[str(POINT_A), str(point_b)],
        totalCount=3,
    )
    assert response.status_code == 200, response.text
    assert_contract(response, "AutoAssemblyScope")
    body = response.json()
    assert body["usableCount"] == 3
    counts = {item["pointId"]: item["usableCount"] for item in body["points"]}
    assert counts[str(POINT_A)] == 2
    assert counts[str(point_b)] == 2
    allocation = {item["pointId"]: item["count"] for item in body["allocation"]}
    assert sum(allocation.values()) == 3
    assert allocation[str(POINT_A)] >= 1 and allocation[str(point_b)] >= 1
    drawn = draw(
        client,
        pointCounts=[
            {"pointId": str(POINT_A), "count": 2},
            {"pointId": str(point_b), "count": 1},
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
    _lesson_b, point_b = add_lesson(database, records["teacher_a"])
    _lesson_c, point_c = add_lesson(database, records["teacher_a"], "第3课空课")
    questions_a = [make_question(client, f"甲{index}", [POINT_A]) for index in range(4)]
    make_question(client, "乙1", [point_b])
    short = scope(
        client,
        pointIds=[str(POINT_A), str(point_b), str(point_c)],
        totalCount=1,
    )
    assert short.status_code == 200, short.text
    allocation = {item["pointId"]: item["count"] for item in short.json()["allocation"]}
    assert allocation[str(POINT_A)] == 1
    assert allocation[str(point_b)] == 0
    assert allocation[str(point_c)] == 0
    even = scope(
        client,
        pointIds=[str(POINT_A), str(point_b)],
        totalCount=3,
    )
    even_counts = {item["pointId"]: item["count"] for item in even.json()["allocation"]}
    assert even_counts[str(POINT_A)] >= 1 and even_counts[str(point_b)] >= 1
    locked = scope(
        client,
        pointIds=[str(POINT_A), str(point_b)],
        totalCount=3,
        lockedQuestions=[{"questionId": questions_a[0]["id"], "pointId": str(POINT_A)}],
    )
    assert locked.status_code == 200, locked.text
    locked_counts = {item["pointId"]: item["count"] for item in locked.json()["allocation"]}
    assert locked_counts[str(POINT_A)] >= 1
    drawn = draw(
        client,
        pointCounts=[
            {"pointId": str(POINT_A), "count": 2},
            {"pointId": str(point_b), "count": 1},
        ],
        lockedQuestions=[{"questionId": questions_a[0]["id"], "pointId": str(POINT_A)}],
    )
    assert drawn.status_code == 200, drawn.text
    assert questions_a[0]["id"] in [item["questionId"] for item in drawn.json()["items"]]


def test_scope_accepts_points_from_several_books_and_rejects_wrong_or_inactive(
    client, records, database
):
    _other_lesson, other_point = add_book_lesson(database, records["teacher_a"])
    login(client)
    make_question(client, "本册题", [POINT_A])
    make_question(client, "跨册题", [other_point])
    mixed = scope(client, pointIds=[str(POINT_A), str(other_point)], totalCount=2)
    assert mixed.status_code == 200, mixed.text
    assert {item["bookName"] for item in mixed.json()["points"]} == {"五年级上册", "六年级上册"}
    wrong = scope(client, pointIds=[str(MATH_POINT)], totalCount=1)
    assert_error(wrong, 422, "VALIDATION_ERROR")
    inactive = patch_node(client, POINT_A, status="inactive")
    assert inactive.status_code == 200, inactive.text
    denied = scope(client, pointIds=[str(POINT_A)], totalCount=1)
    assert_error(denied, 422, "VALIDATION_ERROR")
    restored = patch_node(client, POINT_A, status="active")
    assert restored.status_code == 200, restored.text
    assert MATH_LESSON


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
        pointCounts=[{"pointId": str(POINT_A), "count": 2}],
        excludeQuestionIds=[active[0]["id"]],
        exceptPaperId=paper["id"],
        lockedQuestions=[{"questionId": active[1]["id"], "pointId": str(POINT_A)}],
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
    drawn = draw(client, pointCounts=[{"pointId": str(POINT_A), "count": 1}])
    assert drawn.status_code == 200
    swap = draw(
        client,
        pointCounts=[{"pointId": str(POINT_A), "count": 1}],
        keepQuestions=[],
        replaceQuestionId=only["id"],
        replacePointId=str(POINT_A),
    )
    assert_error(swap, 422, "VALIDATION_ERROR")
    assert "没有别的题目可以替换" in swap.json()["error"]["fieldErrors"][0]["message"]


def test_shared_question_limit_reports_drawable_count_not_pool_size(client, records, database):
    login(client)
    _lesson_a, point_a = add_lesson(database, records["teacher_a"], name="共用题甲课")
    _lesson_b, point_b = add_lesson(database, records["teacher_a"], name="共用题乙课")
    _lesson_c, point_c = add_lesson(database, records["teacher_a"], name="共用题丙课")
    shared = make_question(client, "两知识点共用题", [point_a, point_b])
    exclusive = make_question(client, "丙点独占题", [point_c])
    blocked = scope(
        client,
        pointIds=[str(point_a), str(point_b), str(point_c)],
        totalCount=2,
        pointCounts=[
            {"pointId": str(point_a), "count": 1},
            {"pointId": str(point_b), "count": 1},
            {"pointId": str(point_c), "count": 0},
        ],
    )
    assert_error(blocked, 422, "VALIDATION_ERROR")
    message = blocked.json()["error"]["fieldErrors"][0]["message"]
    assert "最多只能抽出1道" in message
    assert "同时属于两个知识点" in message
    assert "去掉重复题目后最多只能抽出2道" not in message
    assert shared["id"] and exclusive["id"]
    ok = scope(
        client,
        pointIds=[str(point_a), str(point_b), str(point_c)],
        totalCount=2,
        pointCounts=[
            {"pointId": str(point_a), "count": 1},
            {"pointId": str(point_b), "count": 0},
            {"pointId": str(point_c), "count": 1},
        ],
    )
    assert ok.status_code == 200, ok.text


def test_manual_point_counts_cannot_exceed_or_silently_shrink(client, records, database):
    login(client)
    _lesson_b, point_b = add_lesson(database, records["teacher_a"])
    make_question(client, "甲点1", [POINT_A])
    make_question(client, "甲点2", [POINT_A])
    make_question(client, "乙点1", [point_b])
    too_many = scope(
        client,
        pointIds=[str(POINT_A), str(point_b)],
        totalCount=3,
        pointCounts=[
            {"pointId": str(POINT_A), "count": 3},
            {"pointId": str(point_b), "count": 0},
        ],
    )
    assert_error(too_many, 422, "VALIDATION_ERROR")
    ok = scope(
        client,
        pointIds=[str(POINT_A), str(point_b)],
        totalCount=2,
        pointCounts=[
            {"pointId": str(POINT_A), "count": 1},
            {"pointId": str(point_b), "count": 1},
        ],
    )
    assert ok.status_code == 200, ok.text
    assert [item["count"] for item in ok.json()["allocation"]] == [1, 1]
    zero = scope(
        client,
        pointIds=[str(POINT_A), str(point_b)],
        totalCount=2,
        pointCounts=[
            {"pointId": str(POINT_A), "count": 2},
            {"pointId": str(point_b), "count": 0},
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
        json={"subject": "科学", "pointIds": [str(POINT_A)]},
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


def test_question_list_grade_filter_counts_shared_questions_and_pages(client, records, database):
    login(client)
    lesson_b, point_b = add_book_lesson(database, records["teacher_a"])
    grade5 = [make_question(client, f"五年级题{index}", [POINT_A]) for index in range(3)]
    grade6 = make_question(client, "六年级题", [point_b])
    shared = make_question(client, "跨年级题", [POINT_A, point_b])
    unfiltered = client.get(
        API + "/teacher/questions",
        params={"subject": "科学", "status": "active", "pageSize": 100, "keyword": "年级题"},
    )
    assert unfiltered.status_code == 200, unfiltered.text
    unfiltered_ids = {item["id"] for item in unfiltered.json()["items"]}
    assert {item["id"] for item in grade5} | {grade6["id"], shared["id"]} <= unfiltered_ids
    filtered = client.get(
        API + "/teacher/questions",
        params={
            "subject": "科学",
            "status": "active",
            "pageSize": 2,
            "page": 1,
            "gradeLevel": 5,
            "keyword": "年级题",
        },
    )
    assert filtered.status_code == 200, filtered.text
    body = filtered.json()
    assert body["pageSize"] == 2
    assert body["total"] == 4
    assert len(body["items"]) == 2
    page2 = client.get(
        API + "/teacher/questions",
        params={
            "subject": "科学",
            "status": "active",
            "pageSize": 2,
            "page": 2,
            "gradeLevel": 5,
            "keyword": "年级题",
        },
    )
    assert page2.status_code == 200, page2.text
    ids = {item["id"] for item in body["items"] + page2.json()["items"]}
    assert ids == {item["id"] for item in grade5} | {shared["id"]}
    assert grade6["id"] not in ids
    sixth = client.get(
        API + "/teacher/questions",
        params={"subject": "科学", "status": "active", "pageSize": 100, "gradeLevel": 6, "keyword": "年级题"},
    )
    assert sixth.status_code == 200, sixth.text
    assert {item["id"] for item in sixth.json()["items"]} == {grade6["id"], shared["id"]}
    assert sixth.json()["total"] == 2
    bad = client.get(API + "/teacher/questions", params={"gradeLevel": 0})
    assert_error(bad, 422, "VALIDATION_ERROR")
    assert lesson_b


def test_assembly_grade_rejects_other_grade_points_and_paper_keeps_old_questions(
    client, records, database
):
    login(client)
    _lesson_b, point_b = add_book_lesson(database, records["teacher_a"])
    fifth = make_question(client, "五年级可抽题", [POINT_A])
    sixth = make_question(client, "六年级旧题", [point_b])
    denied = scope(client, pointIds=[str(point_b)], totalCount=1, gradeLevel=5)
    assert_error(denied, 422, "VALIDATION_ERROR")
    assert "知识点不属于本试卷年级" in denied.json()["error"]["fieldErrors"][0]["message"]
    allowed = scope(client, pointIds=[str(POINT_A)], totalCount=1, gradeLevel=5)
    assert allowed.status_code == 200, allowed.text
    drawn = draw(
        client,
        pointCounts=[{"pointId": str(point_b), "count": 1}],
        gradeLevel=5,
    )
    assert_error(drawn, 422, "VALIDATION_ERROR")
    open_scope = scope(client, pointIds=[str(point_b)], totalCount=1)
    assert open_scope.status_code == 200, open_scope.text
    created = create_paper(
        client,
        [
            new_item(
                source=sixth["id"],
                content=sixth["content"],
                score=2,
            )
        ],
        title="含其他年级旧题",
    )["paper"]
    assert created["items"][0]["sourceQuestionId"] == sixth["id"]
    saved = request_write(
        client,
        "PUT",
        f"/teacher/papers/{created['id']}",
        save_body(created, gradeLevel=5),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["paper"]["gradeLevel"] == 5
    assert saved.json()["paper"]["items"][0]["sourceQuestionId"] == sixth["id"]
    assert fifth["id"]


def test_manual_point_count_cannot_go_below_locked_questions(client, records):
    login(client)
    questions = [make_question(client, f"锁定下限{index}", [POINT_A]) for index in range(3)]
    below = scope(
        client,
        pointIds=[str(POINT_A)],
        totalCount=1,
        pointCounts=[{"pointId": str(POINT_A), "count": 1}],
        lockedQuestions=[
            {"questionId": questions[0]["id"], "pointId": str(POINT_A)},
            {"questionId": questions[1]["id"], "pointId": str(POINT_A)},
        ],
    )
    assert_error(below, 422, "VALIDATION_ERROR")
    drawn = draw(
        client,
        pointCounts=[{"pointId": str(POINT_A), "count": 1}],
        lockedQuestions=[
            {"questionId": questions[0]["id"], "pointId": str(POINT_A)},
            {"questionId": questions[1]["id"], "pointId": str(POINT_A)},
        ],
    )
    assert_error(drawn, 422, "VALIDATION_ERROR")


def test_swap_stays_inside_the_same_knowledge_point(client, records):
    login(client)
    first = make_question(client, "观察题甲", [POINT_A])
    second = make_question(client, "观察题乙", [POINT_A])
    other = make_question(client, "控制变量题", [POINT_B])
    drawn = draw(
        client,
        pointCounts=[
            {"pointId": str(POINT_A), "count": 1},
            {"pointId": str(POINT_B), "count": 1},
        ],
    )
    assert drawn.status_code == 200, drawn.text
    items = {item["pointId"]: item for item in drawn.json()["items"]}
    current = items[str(POINT_A)]
    kept = items[str(POINT_B)]
    swapped = draw(
        client,
        pointCounts=[
            {"pointId": str(POINT_A), "count": 1},
            {"pointId": str(POINT_B), "count": 1},
        ],
        keepQuestions=[{"questionId": kept["questionId"], "pointId": str(POINT_B)}],
        replaceQuestionId=current["questionId"],
        replacePointId=str(POINT_A),
    )
    assert swapped.status_code == 200, swapped.text
    replacement = next(item for item in swapped.json()["items"] if item["questionId"] != kept["questionId"])
    assert replacement["pointId"] == str(POINT_A)
    assert replacement["questionId"] in {first["id"], second["id"]}
    assert replacement["questionId"] != current["questionId"]
    assert other["id"] == kept["questionId"] or other["id"] != replacement["questionId"]


def test_scope_accepts_more_than_one_hundred_points(client, records, database):
    login(client)
    point_ids = [POINT_A, POINT_B, POINT_C]
    teacher = records["teacher_a"]
    with database.connect() as conn:
        for index in range(120):
            point = uuid4()
            conn.execute(
                "INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,content_scope,description,boundary,source_refs,created_by,updated_by) VALUES(%s,'point',%s,%s,'textbook','验证内容','','[]',%s,%s)",
                (point, LESSON, f"扩容点{index}", teacher, teacher),
            )
            point_ids.append(point)
    make_question(client, "扩容题", [POINT_A])
    response = scope(client, pointIds=[str(point) for point in point_ids], totalCount=1)
    assert response.status_code == 200, response.text
    assert_contract(response, "AutoAssemblyScope")
    body = response.json()
    assert len(body["points"]) == len(point_ids)
    assert len(point_ids) > 100
    drawn = draw(
        client,
        pointCounts=[{"pointId": str(point), "count": 1 if point == POINT_A else 0} for point in point_ids],
    )
    assert drawn.status_code == 200, drawn.text
    assert drawn.json()["total"] == 1
