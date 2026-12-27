"""Read-only automatic paper assembly: counts, allocation and random draw."""

from __future__ import annotations

import math
import secrets
from collections import defaultdict, deque
from uuid import UUID

from ...errors import ApiError
from ..questions.content import _api_blocks, compact_face
from .recent import recently_used_map, require_own_paper

MAX_SCOPE_NODES = 500
MAX_EXCLUDE = 999
MAX_DRAW = 999


def field_error(field, code, message):
    raise ApiError(
        "VALIDATION_ERROR",
        fields=[{"field": field, "code": code, "message": message}],
    )


def _largest_remainder(weights, total, caps, floors):
    keys = list(weights)
    result = {key: min(caps.get(key, 0), max(0, floors.get(key, 0))) for key in keys}
    remaining = total - sum(result.values())
    if remaining <= 0:
        return result
    usable = [key for key in keys if caps.get(key, 0) > result[key] and weights.get(key, 0) > 0]
    weight_sum = sum(weights[key] for key in usable)
    if not usable or weight_sum <= 0:
        return result
    raw = {key: remaining * weights[key] / weight_sum for key in usable}
    for key in usable:
        extra = min(caps[key] - result[key], math.floor(raw[key]))
        result[key] += extra
    leftover = total - sum(result.values())
    order = sorted(usable, key=lambda key: (-(raw[key] - math.floor(raw[key])), str(key)))
    progressed = True
    while leftover > 0 and progressed:
        progressed = False
        for key in order:
            if leftover <= 0:
                break
            if result[key] < caps[key]:
                result[key] += 1
                leftover -= 1
                progressed = True
    return result


def allocate_counts(weights, total, caps, floors=None):
    """Give every usable knowledge point one question first, then split the rest by usable counts."""
    keys = list(weights)
    result = {key: 0 for key in keys}
    if total <= 0:
        return result
    reserved = {
        key: min(caps.get(key, 0), max(0, (floors or {}).get(key, 0)))
        for key in keys
    }
    usable = [key for key in keys if caps.get(key, 0) > 0]
    if not usable:
        return result
    locked_total = sum(reserved.values())
    if locked_total >= total:
        leftover = total
        for key in sorted(usable, key=lambda item: (-reserved[item], -caps[item], str(item))):
            take = min(reserved[key], leftover)
            result[key] = take
            leftover -= take
        return result
    if total < len(usable):
        chosen = set(sorted(usable, key=lambda key: (-caps[key], str(key)))[:total])
        for key in usable:
            result[key] = 1 if key in chosen else 0
        for key, floor in reserved.items():
            if floor > result.get(key, 0):
                result[key] = min(caps[key], floor)
        overflow = sum(result.values()) - total
        if overflow > 0:
            donors = sorted(
                [key for key in keys if result[key] > reserved.get(key, 0)],
                key=lambda key: (caps[key], str(key)),
            )
            for key in donors:
                while overflow > 0 and result[key] > reserved.get(key, 0):
                    result[key] -= 1
                    overflow -= 1
        return result
    floors_now = {key: max(1, reserved[key]) if key in usable else 0 for key in keys}
    return _largest_remainder(weights, total, caps, floors_now)


class _CountMatcher:
    """Keep one point-question matching while requested counts change."""

    def __init__(self, pools):
        self.pools = {point: tuple(questions) for point, questions in pools.items()}
        self.owner = {}
        self.matched = defaultdict(set)
        self.held = defaultdict(int)
        self.edge_visits = 0

    def feasible(self, counts):
        target = {point: count for point, count in counts.items() if count > 0}
        for point in list(self.held):
            want = target.get(point, 0)
            while self.held[point] > want:
                self._release(point)
        for point, want in target.items():
            while self.held[point] < want:
                if not self._augment(point):
                    return False
        return True

    def _release(self, point):
        question = next(iter(self.matched[point]))
        self.matched[point].remove(question)
        del self.owner[question]
        self.held[point] -= 1

    def _augment(self, start):
        parent_question = {}
        reached_by = {start: None}
        queue = deque([start])
        free = None
        while queue and free is None:
            point = queue.popleft()
            for question in self.pools.get(point, ()):
                self.edge_visits += 1
                if question in parent_question:
                    continue
                parent_question[question] = point
                owner = self.owner.get(question)
                if owner is None:
                    free = question
                    break
                if owner not in reached_by:
                    reached_by[owner] = question
                    queue.append(owner)
        if free is None:
            return False
        question = free
        while True:
            point = parent_question[question]
            given_up = reached_by[point]
            if given_up is not None:
                self.matched[point].remove(given_up)
            self.matched[point].add(question)
            self.owner[question] = point
            if given_up is None:
                self.held[point] += 1
                return True
            question = given_up


# Last repair_allocation work, used by the scale regression test.
repair_work = {"full_builds": 0, "edge_visits": 0}


def feasible_counts(pools, counts):
    return _CountMatcher(pools).feasible(counts)


def max_drawable_counts(pools, counts):
    """Largest drawable total that stays within each point count and never reuses a question."""
    caps = {point: max(0, int(count)) for point, count in counts.items()}
    current = {point: 0 for point in caps}
    changed = True
    while changed:
        changed = False
        for point in sorted(caps, key=str):
            if current[point] >= caps[point]:
                continue
            trial = dict(current)
            trial[point] += 1
            if feasible_counts(pools, trial):
                current = trial
                changed = True
    return sum(current.values())


def shared_question_counts(pools, counts):
    owners = defaultdict(int)
    for point, count in counts.items():
        if count <= 0:
            continue
        for question in pools.get(point, ()):
            owners[question] += 1
    return any(total > 1 for total in owners.values())


def manual_count_limit_message(pools, counts, unique_total):
    drawable = max_drawable_counts(pools, counts)
    if shared_question_counts(pools, counts) and drawable < unique_total:
        return (
            f"按当前各知识点题数，最多只能抽出{drawable}道。"
            "有的题目同时属于两个知识点，同一张试卷里一道题不能用两次。"
        )
    return f"按当前各知识点题数，去掉重复题目后最多只能抽出{drawable}道。"


def assign_questions(pools, counts, rng):
    """Return a random feasible knowledge-point assignment, or None if impossible."""
    points = [point for point, count in counts.items() if count > 0]
    slots = []
    for point in points:
        slots.extend([point] * counts[point])
    rng.shuffle(slots)
    question_for_slot = {}
    slot_for_question = {}

    def search(slot_index, seen):
        point = slots[slot_index]
        candidates = list(pools.get(point, ()))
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


def repair_allocation(pools, allocation, caps, total, floors=None):
    current = dict(allocation)
    floors = {key: max(0, (floors or {}).get(key, 0)) for key in caps}
    keys = list(caps)
    matcher = _CountMatcher(pools)
    repair_work["full_builds"] = 1
    repair_work["edge_visits"] = 0
    if not (matcher.feasible(current) and sum(current.values()) == total):
        current = _repair_infeasible(matcher, current, caps, total, floors, keys)
    result = _restore_floors(matcher, current, caps, total, floors, keys)
    repair_work["edge_visits"] = matcher.edge_visits
    return result


def _repair_infeasible(matcher, current, caps, total, floors, keys):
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

    # Drop extras above the reserved minimum first, then drop a minimum only if needed.
    while sum(current.values()) > 0 and not matcher.feasible(current):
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
            if matcher.feasible(trial):
                current = trial
                remaining -= 1
                progressed = True
    return current


def _restore_floors(matcher, allocation, caps, total, floors, keys):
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
                if other != key and current.get(other, 0) > max(floors.get(other, 0), 1 if prefer_one and caps.get(other, 0) > 0 else 0)
            ]
            if not donors:
                break
            donor = max(donors, key=lambda item: (current[item], str(item)))
            trial = dict(current)
            trial[donor] -= 1
            trial[key] = trial.get(key, 0) + 1
            if sum(trial.values()) == total and matcher.feasible(trial):
                current = trial
            else:
                break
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


def resolve_points(conn, subject, point_ids, grade_level=None):
    points = unique_ids(point_ids, "pointIds", MAX_SCOPE_NODES)
    if not points:
        field_error("pointIds", "required", "请选择至少一个知识点。")
    rows = conn.execute(
        """SELECT point.id, point.name, point.status AS point_status,
                  lesson.id AS lesson_id, lesson.name AS lesson_name, lesson.status AS lesson_status,
                  unit.id AS unit_id, unit.name AS unit_name, unit.status AS unit_status,
                  book.id AS book_id, book.name AS book_name, book.subject, book.status AS book_status,
                  book.grade_level
           FROM public.knowledge_nodes point
           JOIN public.knowledge_nodes lesson ON lesson.id=point.parent_id
           JOIN public.knowledge_nodes unit ON unit.id=lesson.parent_id
           JOIN public.knowledge_nodes book ON book.id=unit.parent_id
           WHERE point.node_type='point' AND lesson.node_type='lesson'
             AND unit.node_type='unit' AND book.node_type='book'
             AND point.id=ANY(%s)
           ORDER BY book.sort_order, book.id, unit.sort_order, unit.id,
                    lesson.sort_order, lesson.id, point.sort_order, point.id""",
        (points,),
    ).fetchall()
    found = {row["id"]: row for row in rows}
    if set(found) != set(points):
        raise ApiError("RESOURCE_NOT_FOUND")
    for row in rows:
        if row["subject"] != subject:
            field_error("pointIds", "wrong_subject", "知识点不属于本试卷学科。")
        if grade_level is not None and row["grade_level"] != grade_level:
            field_error("pointIds", "wrong_grade", "知识点不属于本试卷年级。")
        if (
            row["point_status"] != "active"
            or row["lesson_status"] != "active"
            or row["unit_status"] != "active"
            or row["book_status"] != "active"
        ):
            field_error("pointIds", "inactive", "停用的知识点不能用于自动组卷。")
    return rows


def point_question_pools(conn, subject, point_rows, exclude_ids):
    point_ids = [row["id"] for row in point_rows]
    exclude = list(exclude_ids)
    rows = conn.execute(
        """
        SELECT DISTINCT q.id AS question_id, point.id AS point_id
        FROM public.questions q
        JOIN public.question_knowledge_links link ON link.question_id=q.id
        JOIN public.knowledge_nodes point ON point.id=link.point_id
        WHERE q.status='active' AND q.subject=%s
          AND point.id=ANY(%s)
          AND (cardinality(%s::uuid[])=0 OR q.id<>ALL(%s::uuid[]))
        """,
        (subject, point_ids, exclude, exclude),
    ).fetchall()
    pools = {row["id"]: set() for row in point_rows}
    question_points = defaultdict(set)
    for row in rows:
        pools[row["point_id"]].add(row["question_id"])
        question_points[row["question_id"]].add(row["point_id"])
    return pools, question_points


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
            points = resolve_points(conn, model.subject, model.pointIds, model.gradeLevel)
            exclude = unique_ids(model.excludeQuestionIds, "excludeQuestionIds", MAX_EXCLUDE)
            pools, question_points = point_question_pools(conn, model.subject, points, exclude)
            unique_total = len(question_points)
            point_payload = [
                {
                    "pointId": str(row["id"]),
                    "pointName": row["name"],
                    "lessonId": str(row["lesson_id"]),
                    "lessonName": row["lesson_name"],
                    "unitId": str(row["unit_id"]),
                    "unitName": row["unit_name"],
                    "bookId": str(row["book_id"]),
                    "bookName": row["book_name"],
                    "usableCount": len(pools[row["id"]]),
                }
                for row in points
            ]
            caps = {str(row["id"]): len(pools[row["id"]]) for row in points}
            weights = dict(caps)
            pool_by_text = {str(point): {str(qid) for qid in ids} for point, ids in pools.items()}
            locked_floors = self._locked_floors(model.lockedQuestions, pools, caps)
            allocation = None
            if model.pointCounts is not None:
                allocation = self._validated_manual(
                    model, caps, pool_by_text, unique_total, locked_floors
                )
            elif model.totalCount is not None:
                if model.totalCount > unique_total:
                    field_error(
                        "totalCount",
                        "too_few",
                        f"所选范围目前只有{unique_total}道可用题，最多抽取{unique_total}道。",
                    )
                if sum(locked_floors.values()) > model.totalCount:
                    field_error(
                        "totalCount",
                        "below_locked",
                        "题目数量不能少于已锁定的题目数。",
                    )
                proposed = allocate_counts(weights, model.totalCount, caps, locked_floors)
                allocation = repair_allocation(
                    pool_by_text, proposed, caps, model.totalCount, locked_floors
                )
                if sum(allocation.values()) != model.totalCount:
                    field_error(
                        "totalCount",
                        "too_few",
                        f"所选范围目前只有{unique_total}道可用题，最多抽取{unique_total}道。",
                    )
            return {
                "usableCount": unique_total,
                "maxCount": unique_total,
                "points": point_payload,
                "allocation": None
                if allocation is None
                else [
                    {"pointId": point_id, "count": allocation.get(point_id, 0)}
                    for point_id in caps
                ],
            }

    def _locked_floors(self, locked_questions, pools, caps):
        floors = {point_id: 0 for point_id in caps}
        seen = set()
        for item in locked_questions or []:
            question_id = item.questionId
            point_id = item.pointId
            if question_id in seen:
                field_error("lockedQuestions", "duplicate", "锁定的题目不能重复。")
            seen.add(question_id)
            key = str(point_id)
            if key not in caps or question_id not in pools.get(point_id, ()):
                field_error("lockedQuestions", "unavailable", "有锁定题目已不在当前出题范围。")
            floors[key] += 1
            if floors[key] > caps[key]:
                field_error("lockedQuestions", "exceeds_point", "锁定题目超过该知识点可用题数。")
        return floors

    def _validated_manual(self, model, caps, pools, unique_total, locked_floors):
        counts = {}
        for item in model.pointCounts:
            point_id = str(item.pointId)
            if point_id not in caps:
                field_error("pointCounts", "unknown_point", "知识点不在本次选择范围内。")
            if item.count < 0:
                field_error("pointCounts", "negative", "每知识点题数不能为负数。")
            if item.count > caps[point_id]:
                field_error(
                    "pointCounts",
                    "exceeds_point",
                    f"该知识点目前只有{caps[point_id]}道可用题。",
                )
            if item.count < locked_floors.get(point_id, 0):
                field_error(
                    "pointCounts",
                    "below_locked",
                    "该知识点题数不能少于已锁定的题目数。",
                )
            counts[point_id] = item.count
        if set(counts) != set(caps):
            field_error("pointCounts", "incomplete", "请为每个已选知识点填写题数。")
        total = sum(counts.values())
        if model.totalCount is not None and total != model.totalCount:
            field_error("pointCounts", "sum_mismatch", "各知识点题数之和须等于本次抽题总数。")
        if total > unique_total or not feasible_counts(pools, counts):
            field_error(
                "pointCounts",
                "too_few",
                manual_count_limit_message(pools, counts, unique_total),
            )
        return counts

    def draw(self, raw, csrf, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            require_own_paper(conn, user["id"], model.exceptPaperId)
            point_ids = [item.pointId for item in model.pointCounts]
            points = resolve_points(conn, model.subject, point_ids, model.gradeLevel)
            point_by_id = {row["id"]: row for row in points}
            exclude = set(unique_ids(model.excludeQuestionIds, "excludeQuestionIds", MAX_EXCLUDE))
            replace_id = model.replaceQuestionId
            pools, question_points = point_question_pools(conn, model.subject, points, exclude)
            unique_total = len(question_points)
            caps = {row["id"]: len(pools[row["id"]]) for row in points}
            counts = {}
            for item in model.pointCounts:
                if item.pointId not in caps:
                    field_error("pointCounts", "unknown_point", "知识点不在本次选择范围内。")
                if item.count < 0 or item.count > caps[item.pointId]:
                    field_error(
                        "pointCounts",
                        "exceeds_point",
                        f"该知识点目前只有{caps[item.pointId]}道可用题。",
                    )
                counts[item.pointId] = item.count
            if set(counts) != set(caps):
                field_error("pointCounts", "incomplete", "请为每个已选知识点填写题数。")
            locked_needed = defaultdict(int)
            for item in model.lockedQuestions:
                locked_needed[item.pointId] += 1
            for point_id, needed in locked_needed.items():
                if counts.get(point_id, 0) < needed:
                    field_error("lockedQuestions", "below_locked", "该知识点题数不能少于已锁定的题目数。")
            requested = sum(counts.values())
            if requested < 1:
                field_error("pointCounts", "empty", "请至少抽取1道题。")
            if requested > MAX_DRAW:
                field_error("pointCounts", "too_many", "一次最多抽取999道题。")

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
                if item.pointId not in pools or item.questionId not in pools[item.pointId]:
                    field_error("keepQuestions", "unavailable", "有题目已不可用，请重新抽取。")

            rng = secrets.SystemRandom()
            drawn = []
            used = set(exclude) | reserved_ids

            if replace_id is not None:
                locked_ids = {item.questionId for item in model.lockedQuestions}
                if replace_id in locked_ids:
                    field_error("replaceQuestionId", "locked", "已锁定的题目不能更换。")
                current_point = model.replacePointId
                if current_point is None or current_point not in pools:
                    field_error("replacePointId", "required", "请指定要更换题目所属的知识点。")
                candidates = [
                    qid for qid in pools[current_point] if qid not in used and qid != replace_id
                ]
                if not candidates:
                    field_error(
                        "replaceQuestionId",
                        "no_alternative",
                        "这道题暂时没有别的题目可以替换。",
                    )
                drawn_id = rng.choice(candidates)
                drawn.append((drawn_id, current_point))
                used.add(drawn_id)
                for item in reserved:
                    drawn.append((item.questionId, item.pointId))
            else:
                locked_by_point = defaultdict(int)
                for item in reserved:
                    locked_by_point[item.pointId] += 1
                    drawn.append((item.questionId, item.pointId))
                remaining_counts = {}
                for point_id, count in counts.items():
                    left = count - locked_by_point[point_id]
                    if left < 0:
                        field_error("lockedQuestions", "exceeds_point", "锁定题目超过该知识点题数。")
                    remaining_counts[point_id] = left
                remaining_pools = {
                    point_id: {qid for qid in pool if qid not in used}
                    for point_id, pool in pools.items()
                }
                remaining_unique = len({qid for pool in remaining_pools.values() for qid in pool})
                need = sum(remaining_counts.values())
                assigned = (
                    [] if need == 0 else assign_questions(remaining_pools, remaining_counts, rng)
                )
                if need > remaining_unique or assigned is None:
                    max_count = len(reserved) + remaining_unique
                    field_error(
                        "pointCounts",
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
            for question_id, point_id in drawn:
                record = records.get(question_id)
                if record is None or record["status"] != "active":
                    field_error("pointCounts", "unavailable", "有题目已不可用，请重新抽取。")
                point = point_by_id[point_id]
                items.append(
                    {
                        "questionId": str(question_id),
                        "pointId": str(point_id),
                        "pointName": point["name"],
                        "lessonId": str(point["lesson_id"]),
                        "lessonName": point["lesson_name"],
                        "unitId": str(point["unit_id"]),
                        "unitName": point["unit_name"],
                        "questionType": record["question_type"],
                        "stemPreview": stem_preview(record),
                        "face": compact_face(record),
                        "stem": _api_blocks(record["stem"]),
                        "options": [
                            {"id": option["id"], "content": _api_blocks(option["content"])}
                            for option in record["options"]
                        ],
                        "blankCount": record["blank_count"],
                        "referenceAnswer": record["reference_answer"],
                        "rubric": record["rubric"] or "",
                        "explanation": record.get("explanation") or "",
                        "defaultScore": None
                        if record["default_score"] is None
                        else float(record["default_score"]),
                        "recentlyUsed": recent.get(str(question_id)),
                    }
                )
            return {"items": items, "total": len(items)}
