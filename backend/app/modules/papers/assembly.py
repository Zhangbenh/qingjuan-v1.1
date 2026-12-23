"""Read-only automatic paper assembly: counts, allocation and random draw."""

from __future__ import annotations

import math
import secrets
from collections import defaultdict
from uuid import UUID

from ...errors import ApiError
from ..questions.content import compact_face
from .recent import recently_used_map, require_own_paper

MAX_SCOPE_NODES = 100
MAX_EXCLUDE = 999
MAX_DRAW = 999


def field_error(field, code, message):
    raise ApiError(
        "VALIDATION_ERROR",
        fields=[{"field": field, "code": code, "message": message}],
    )


def allocate_counts(weights, total, caps):
    """Largest-remainder allocation that never exceeds each lesson cap."""
    keys = list(weights)
    result = {key: 0 for key in keys}
    if total <= 0:
        return result
    usable = [key for key in keys if caps.get(key, 0) > 0 and weights.get(key, 0) > 0]
    weight_sum = sum(weights[key] for key in usable)
    if not usable or weight_sum <= 0:
        return result
    raw = {key: total * weights[key] / weight_sum for key in usable}
    for key in usable:
        result[key] = min(caps[key], math.floor(raw[key]))
    remaining = total - sum(result.values())
    order = sorted(usable, key=lambda key: (-(raw[key] - math.floor(raw[key])), str(key)))
    progressed = True
    while remaining > 0 and progressed:
        progressed = False
        for key in order:
            if remaining <= 0:
                break
            if result[key] < caps[key]:
                result[key] += 1
                remaining -= 1
                progressed = True
    return result


def _max_flow_assign(pools, counts):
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


def feasible_counts(pools, counts):
    return _max_flow_assign(pools, counts)


def assign_questions(pools, counts, rng):
    """Return a random feasible lesson assignment, or None if impossible."""
    lessons = [lesson for lesson, count in counts.items() if count > 0]
    slots = []
    for lesson in lessons:
        slots.extend([lesson] * counts[lesson])
    rng.shuffle(slots)
    question_for_slot = {}
    slot_for_question = {}

    def search(slot_index, seen):
        lesson = slots[slot_index]
        candidates = list(pools.get(lesson, ()))
        rng.shuffle(candidates)
        for question in candidates:
            if question in seen:
                continue
            seen.add(question)
            owner = slot_for_question.get(question)
            if owner is None or search(owner, seen):
                slot_for_question[question] = slot_index
                question_for_slot[slot_index] = question
                return True
        return False

    for index in range(len(slots)):
        if not search(index, set()):
            return None
    return [(question_for_slot[index], slots[index]) for index in range(len(slots))]


def repair_allocation(pools, allocation, caps, total):
    current = dict(allocation)
    if feasible_counts(pools, current) and sum(current.values()) == total:
        return current
    keys = list(caps)
    # Drop infeasible extras, then fill remaining slots on lessons that still fit.
    while sum(current.values()) > 0 and not feasible_counts(pools, current):
        donors = [key for key in keys if current.get(key, 0) > 0]
        if not donors:
            break
        donor = max(donors, key=lambda key: (current[key], str(key)))
        current[donor] -= 1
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
            if feasible_counts(pools, trial):
                current = trial
                remaining -= 1
                progressed = True
    return current


def unique_ids(values, field, limit):
    result = []
    seen = set()
    for value in values or []:
        item = value if isinstance(value, UUID) else UUID(str(value))
        if item in seen:
            field_error(field, "duplicate", "编号不能重复。")
        seen.add(item)
        result.append(item)
    if len(result) > limit:
        field_error(field, "too_many", "一次提交的编号过多。")
    return result


def load_book(conn, book_id, subject):
    book = conn.execute(
        """SELECT id, subject, status FROM public.knowledge_nodes
           WHERE id=%s AND node_type='book'""",
        (book_id,),
    ).fetchone()
    if book is None or book["subject"] != subject:
        raise ApiError("RESOURCE_NOT_FOUND")
    return book


def resolve_lessons(conn, book_id, unit_ids, lesson_ids):
    units = unique_ids(unit_ids, "unitIds", MAX_SCOPE_NODES)
    lessons = unique_ids(lesson_ids, "lessonIds", MAX_SCOPE_NODES)
    if not units and not lessons:
        field_error("lessonIds", "required", "请选择至少一个单元或课时。")
    selected = {}
    if units:
        rows = conn.execute(
            """SELECT lesson.id, lesson.name, unit.id AS unit_id, unit.name AS unit_name
               FROM public.knowledge_nodes lesson
               JOIN public.knowledge_nodes unit ON unit.id=lesson.parent_id
               WHERE lesson.node_type='lesson' AND unit.node_type='unit'
                 AND unit.parent_id=%s AND unit.id=ANY(%s)
               ORDER BY unit.sort_order, unit.id, lesson.sort_order, lesson.id""",
            (book_id, units),
        ).fetchall()
        found_units = {row["unit_id"] for row in rows}
        if found_units != set(units):
            raise ApiError("RESOURCE_NOT_FOUND")
        for row in rows:
            selected[row["id"]] = row
    if lessons:
        rows = conn.execute(
            """SELECT lesson.id, lesson.name, unit.id AS unit_id, unit.name AS unit_name
               FROM public.knowledge_nodes lesson
               JOIN public.knowledge_nodes unit ON unit.id=lesson.parent_id
               WHERE lesson.node_type='lesson' AND unit.node_type='unit'
                 AND unit.parent_id=%s AND lesson.id=ANY(%s)
               ORDER BY unit.sort_order, unit.id, lesson.sort_order, lesson.id""",
            (book_id, lessons),
        ).fetchall()
        if {row["id"] for row in rows} != set(lessons):
            raise ApiError("RESOURCE_NOT_FOUND")
        for row in rows:
            selected[row["id"]] = row
    if not selected:
        field_error("lessonIds", "empty", "所选范围里没有课时。")
    return list(selected.values())


def lesson_question_pools(conn, subject, lesson_rows, exclude_ids):
    lesson_ids = [row["id"] for row in lesson_rows]
    exclude = list(exclude_ids)
    rows = conn.execute(
        """
        SELECT DISTINCT q.id AS question_id, lesson.id AS lesson_id
        FROM public.questions q
        JOIN public.question_knowledge_links link ON link.question_id=q.id
        JOIN public.knowledge_nodes point ON point.id=link.point_id
        JOIN public.knowledge_nodes lesson ON lesson.id=point.parent_id
        WHERE q.status='active' AND q.subject=%s
          AND lesson.id=ANY(%s)
          AND (cardinality(%s::uuid[])=0 OR q.id<>ALL(%s::uuid[]))
        """,
        (subject, lesson_ids, exclude, exclude),
    ).fetchall()
    pools = {row["id"]: set() for row in lesson_rows}
    question_lessons = defaultdict(set)
    for row in rows:
        pools[row["lesson_id"]].add(row["question_id"])
        question_lessons[row["question_id"]].add(row["lesson_id"])
    return pools, question_lessons


def load_questions(conn, question_ids):
    if not question_ids:
        return {}
    rows = conn.execute(
        "SELECT * FROM public.questions WHERE id=ANY(%s)",
        (list(question_ids),),
    ).fetchall()
    return {row["id"]: row for row in rows}


def stem_preview(record):
    preview = "\n".join(block["text"] for block in record["stem"] if block["type"] == "text")
    if not preview.strip() and any(block["type"] == "image" for block in record["stem"]):
        preview = "图片题干"
    return preview[:240]


class AssemblyService:
    def __init__(self, auth):
        self.auth = auth

    def scope(self, raw, csrf, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            require_own_paper(conn, user["id"], model.exceptPaperId)
            load_book(conn, model.bookId, model.subject)
            lessons = resolve_lessons(conn, model.bookId, model.unitIds, model.lessonIds)
            exclude = unique_ids(model.excludeQuestionIds, "excludeQuestionIds", MAX_EXCLUDE)
            pools, question_lessons = lesson_question_pools(conn, model.subject, lessons, exclude)
            unique_total = len(question_lessons)
            lesson_payload = [
                {
                    "lessonId": str(row["id"]),
                    "lessonName": row["name"],
                    "unitId": str(row["unit_id"]),
                    "unitName": row["unit_name"],
                    "usableCount": len(pools[row["id"]]),
                }
                for row in lessons
            ]
            caps = {str(row["id"]): len(pools[row["id"]]) for row in lessons}
            weights = dict(caps)
            pool_by_text = {str(lesson): {str(qid) for qid in ids} for lesson, ids in pools.items()}
            allocation = None
            if model.lessonCounts is not None:
                allocation = self._validated_manual(model, caps, pool_by_text, unique_total)
            elif model.totalCount is not None:
                if model.totalCount > unique_total:
                    field_error(
                        "totalCount",
                        "too_few",
                        f"所选范围目前只有{unique_total}道可用题，最多抽取{unique_total}道。",
                    )
                proposed = allocate_counts(weights, model.totalCount, caps)
                allocation = repair_allocation(pool_by_text, proposed, caps, model.totalCount)
                if sum(allocation.values()) != model.totalCount:
                    field_error(
                        "totalCount",
                        "too_few",
                        f"所选范围目前只有{unique_total}道可用题，最多抽取{unique_total}道。",
                    )
            return {
                "usableCount": unique_total,
                "maxCount": unique_total,
                "lessons": lesson_payload,
                "allocation": None
                if allocation is None
                else [
                    {"lessonId": lesson_id, "count": allocation.get(lesson_id, 0)}
                    for lesson_id in caps
                ],
            }

    def _validated_manual(self, model, caps, pools, unique_total):
        counts = {}
        for item in model.lessonCounts:
            lesson_id = str(item.lessonId)
            if lesson_id not in caps:
                field_error("lessonCounts", "unknown_lesson", "课时不在本次选择范围内。")
            if item.count < 0:
                field_error("lessonCounts", "negative", "每课题数不能为负数。")
            if item.count > caps[lesson_id]:
                field_error(
                    "lessonCounts",
                    "exceeds_lesson",
                    f"该课目前只有{caps[lesson_id]}道可用题。",
                )
            counts[lesson_id] = item.count
        if set(counts) != set(caps):
            field_error("lessonCounts", "incomplete", "请为每个已选课时填写题数。")
        total = sum(counts.values())
        if model.totalCount is not None and total != model.totalCount:
            field_error("lessonCounts", "sum_mismatch", "各课题数之和须等于本次抽题总数。")
        if total > unique_total or not feasible_counts(pools, counts):
            field_error(
                "lessonCounts",
                "too_few",
                f"按当前各课题数，去掉重复题目后最多只能抽出{unique_total}道。",
            )
        return counts

    def draw(self, raw, csrf, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            require_own_paper(conn, user["id"], model.exceptPaperId)
            load_book(conn, model.bookId, model.subject)
            lesson_ids = [item.lessonId for item in model.lessonCounts]
            lessons = resolve_lessons(conn, model.bookId, [], lesson_ids)
            lesson_by_id = {row["id"]: row for row in lessons}
            exclude = set(unique_ids(model.excludeQuestionIds, "excludeQuestionIds", MAX_EXCLUDE))
            replace_id = model.replaceQuestionId
            pools, question_lessons = lesson_question_pools(conn, model.subject, lessons, exclude)
            unique_total = len(question_lessons)
            caps = {row["id"]: len(pools[row["id"]]) for row in lessons}
            counts = {}
            for item in model.lessonCounts:
                if item.lessonId not in caps:
                    field_error("lessonCounts", "unknown_lesson", "课时不在本次选择范围内。")
                if item.count < 0 or item.count > caps[item.lessonId]:
                    field_error(
                        "lessonCounts",
                        "exceeds_lesson",
                        f"该课目前只有{caps[item.lessonId]}道可用题。",
                    )
                counts[item.lessonId] = item.count
            if set(counts) != set(caps):
                field_error("lessonCounts", "incomplete", "请为每个已选课时填写题数。")
            requested = sum(counts.values())
            if requested < 1:
                field_error("lessonCounts", "empty", "请至少抽取1道题。")
            if requested > MAX_DRAW:
                field_error("lessonCounts", "too_many", "一次最多抽取999道题。")

            reserved_rows = list(model.lockedQuestions) + list(model.keepQuestions)
            reserved = []
            reserved_ids = set()
            for item in reserved_rows:
                if item.questionId in reserved_ids:
                    field_error("keepQuestions", "duplicate", "保留的题目不能重复。")
                reserved_ids.add(item.questionId)
                reserved.append(item)
            if replace_id is not None:
                reserved = [item for item in reserved if item.questionId != replace_id]
                reserved_ids.discard(replace_id)
            if reserved_ids & exclude:
                field_error("keepQuestions", "already_in_paper", "已在本卷中的题目不能再次抽取。")
            for item in reserved:
                if item.lessonId not in pools or item.questionId not in pools[item.lessonId]:
                    field_error("keepQuestions", "unavailable", "有题目已不可用，请重新抽取。")

            rng = secrets.SystemRandom()
            drawn = []
            used = set(exclude) | reserved_ids

            if replace_id is not None:
                locked_ids = {item.questionId for item in model.lockedQuestions}
                if replace_id in locked_ids:
                    field_error("replaceQuestionId", "locked", "已锁定的题目不能更换。")
                current_lesson = model.replaceLessonId
                if current_lesson is None or current_lesson not in pools:
                    field_error("replaceLessonId", "required", "请指定要更换题目所属的课时。")
                candidates = [
                    qid for qid in pools[current_lesson] if qid not in used and qid != replace_id
                ]
                if not candidates:
                    field_error(
                        "replaceQuestionId",
                        "no_alternative",
                        "这道题暂时没有别的题目可以替换。",
                    )
                drawn_id = rng.choice(candidates)
                drawn.append((drawn_id, current_lesson))
                used.add(drawn_id)
                for item in reserved:
                    drawn.append((item.questionId, item.lessonId))
            else:
                locked_by_lesson = defaultdict(int)
                for item in reserved:
                    locked_by_lesson[item.lessonId] += 1
                    drawn.append((item.questionId, item.lessonId))
                remaining_counts = {}
                for lesson_id, count in counts.items():
                    left = count - locked_by_lesson[lesson_id]
                    if left < 0:
                        field_error("lockedQuestions", "exceeds_lesson", "锁定题目超过该课题数。")
                    remaining_counts[lesson_id] = left
                remaining_pools = {
                    lesson_id: {qid for qid in pool if qid not in used}
                    for lesson_id, pool in pools.items()
                }
                remaining_unique = len({qid for pool in remaining_pools.values() for qid in pool})
                need = sum(remaining_counts.values())
                assigned = (
                    [] if need == 0 else assign_questions(remaining_pools, remaining_counts, rng)
                )
                if need > remaining_unique or assigned is None:
                    max_count = len(reserved) + remaining_unique
                    field_error(
                        "lessonCounts",
                        "too_few",
                        f"所选范围目前最多可抽取{min(unique_total, max_count)}道题。",
                    )
                drawn.extend(assigned)

            records = load_questions(conn, [qid for qid, _ in drawn])
            recent = recently_used_map(
                conn,
                user["id"],
                model.subject,
                [qid for qid, _ in drawn],
                model.exceptPaperId,
            )
            items = []
            for question_id, lesson_id in drawn:
                record = records.get(question_id)
                if record is None or record["status"] != "active":
                    field_error("lessonCounts", "unavailable", "有题目已不可用，请重新抽取。")
                lesson = lesson_by_id[lesson_id]
                items.append(
                    {
                        "questionId": str(question_id),
                        "lessonId": str(lesson_id),
                        "lessonName": lesson["name"],
                        "unitId": str(lesson["unit_id"]),
                        "unitName": lesson["unit_name"],
                        "questionType": record["question_type"],
                        "stemPreview": stem_preview(record),
                        "face": compact_face(record),
                        "defaultScore": None
                        if record["default_score"] is None
                        else float(record["default_score"]),
                        "recentlyUsed": recent.get(str(question_id)),
                    }
                )
            return {"items": items, "total": len(items)}
