"""Analysis packets match a plain recount and never aggregate answers by wide snapshot columns.

Grouping or sorting every answer row by a snapshot-derived column made large papers exceed
the 5-second statement timeout whenever planner statistics were stale or missing. The plan
check is independent of statistics and timing, so it fails for that query shape on any machine.
"""

from decimal import Decimal

from psycopg.types.json import Jsonb

from app.modules.analytics import repository as analytics
from app.modules.analytics.schemas import AnalysisFilters
from app.modules.cohort_analysis import repository as cohort
from app.modules.cohort_analysis.schemas import ClassAnalysisFilters

from .paper_support import create_paper, new_item
from .task_support import add_students, publish_ok
from .test_foundation_api import API, login

RANGE = {"subject": "科学", "from": "2000-01-01T00:00:00Z", "to": "2100-01-01T00:00:00Z"}
WIDE = ("question_snapshot", "stem", "knowledge")
KINDS = ["single", "multiple", "judge", "blank", "essay", "single"]
SCORES = [0.29, 2, 1, 1.5, 0.01, 1]


class Explaining:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=None):
        return self.connection.execute("EXPLAIN (VERBOSE, FORMAT JSON) " + sql, params)


def plan_keys(node):
    for name in ("Group Key", "Sort Key", "Presorted Key"):
        yield from node.get(name, [])
    for child in node.get("Plans", []):
        yield from plan_keys(child)


def wide_keys(packet):
    return [
        key for key in plan_keys(packet["QUERY PLAN"][0]["Plan"]) if any(w in key for w in WIDE)
    ]


def submit(database, teacher_id, task, paper, answers, scores):
    items = paper["items"]
    with database.connect() as conn:
        for student_id, contents in answers.items():
            recipient = conn.execute(
                "SELECT id FROM public.task_students WHERE task_id=%s AND student_id=%s",
                (task["taskId"], student_id),
            ).fetchone()["id"]
            conn.execute(
                """UPDATE public.task_students s SET status='draft',
                started_at=greatest(clock_timestamp(),t.published_at)
                FROM public.tasks t WHERE t.id=s.task_id AND s.id=%s""",
                (recipient,),
            )
            for item, content in zip(items, contents, strict=True):
                conn.execute(
                    """INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content)
                    VALUES(%s,%s,%s)""",
                    (recipient, item["paperItemId"], Jsonb(content)),
                )
            conn.execute(
                """UPDATE public.task_students SET status='submitted',
                submitted_at=greatest(clock_timestamp(),started_at),submission_source='student'
                WHERE id=%s""",
                (recipient,),
            )
            for item, score in zip(items, scores[student_id], strict=True):
                if score is not None:
                    conn.execute(
                        """UPDATE public.answer_records SET score=%s,graded_by=%s,
                        graded_at=clock_timestamp(),grading_source='teacher',version=version+1
                        WHERE task_student_id=%s AND paper_item_id=%s""",
                        (score, teacher_id, recipient, item["paperItemId"]),
                    )


def blank(content):
    values = content if isinstance(content, list) else [content]
    return all(not value.strip() for value in values)


def submitted_rows(database):
    with database.connect() as conn:
        return conn.execute(
            """SELECT a.paper_item_id,a.answer_content,a.score,s.task_id,s.class_id,s.student_id,
              i.score AS item_score,i.sort_order,i.question_snapshot->>'question_type' AS kind,
              i.question_snapshot->>'stem' AS stem,i.question_snapshot->'knowledge_snapshot' AS knowledge
            FROM public.answer_records a JOIN public.task_students s ON s.id=a.task_student_id
            JOIN public.paper_items i ON i.id=a.paper_item_id WHERE s.status='submitted'"""
        ).fetchall()


def total(values):
    return None if not values else str(sum(values, Decimal(0)))


def expected_questions(rows, paper, task_id, class_id=None):
    expected = []
    for item in paper["items"]:
        found = [
            row
            for row in rows
            if str(row["paper_item_id"]) == item["paperItemId"]
            and str(row["task_id"]) == task_id
            and (class_id is None or row["class_id"] == class_id)
        ]
        graded = [row["score"] for row in found if row["score"] is not None]
        kind = item["content"]["questionType"]
        options = {"judge": ["true", "false"], "single": ["A", "B"], "multiple": ["A", "B"]}
        picked = [row["answer_content"] for row in found]
        picked = [value if isinstance(value, list) else [value] for value in picked]
        expected.append(
            {
                "id": item["paperItemId"],
                "gradedCount": len(graded),
                "scoreSum": total(graded),
                "fullCount": sum(row["score"] == row["item_score"] for row in found),
                "unanswered": sum(blank(row["answer_content"]) for row in found),
                "optionCounts": {
                    option: sum(option in value for value in picked)
                    for option in options.get(kind, [])
                },
            }
        )
    return expected


def actual_questions(packet):
    return [
        {
            key: question[key]
            for key in ("id", "gradedCount", "scoreSum", "fullCount", "unanswered", "optionCounts")
        }
        for question in packet["questions"]
    ]


def expected_knowledge(rows, class_id):
    graded = [row for row in rows if row["class_id"] == class_id and row["score"] is not None]
    grouped = {}
    for row in graded:
        grouped.setdefault(row["paper_item_id"], []).append(row)
    return [
        {
            "paperItemId": str(item_id),
            "order": found[0]["sort_order"],
            "stem": found[0]["stem"],
            "knowledge": found[0]["knowledge"],
            "answerCount": len(found),
            "missCount": sum(row["score"] < row["item_score"] for row in found),
            "scoreSum": total([row["score"] for row in found]),
            "fullScoreSum": total([row["item_score"] for row in found]),
            "taskIds": sorted({str(row["task_id"]) for row in found}),
            "studentIds": sorted({str(row["student_id"]) for row in found}),
        }
        for item_id, found in sorted(
            grouped.items(), key=lambda pair: (pair[1][0]["sort_order"], str(pair[0]))
        )
    ]


def test_packets_match_a_plain_recount_without_wide_grouping_keys(client, records, database):
    teacher = records["teacher_a"]
    first = records["student"]
    second, third, fourth, _absent = add_students(database, records["class_a"], count=4)
    login(client)
    items = [
        new_item(kind, order=i, score=score)
        for i, (kind, score) in enumerate(zip(KINDS, SCORES), 1)
    ]
    paper = create_paper(client, items)["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"], records["class_b"]])
    submit(
        database,
        teacher,
        task,
        paper,
        {
            first: ["A", ["A", "B"], "true", ["温度", "质量"], "  ", ""],
            second: ["B", [], "false", ["", " "], "", ""],
            third: ["", ["A"], "", ["温度", ""], "\u3000", ""],
            fourth: ["A", ["B"], "true", ["温度", "质量"], " \n", ""],
        },
        {
            first: [0.29, 2, 1, 1.5, 0.01, None],
            second: [0, 1, 0, 0.75, None, None],
            third: [None] * 6,
            fourth: [0.29, None, 1, 0, 0, None],
        },
    )
    paper = client.get(API + f"/teacher/papers/{paper['id']}").json()
    again, _ = publish_ok(client, paper, [records["class_a"]], studentIds=[str(first)])
    submit(
        database,
        teacher,
        again,
        paper,
        {first: ["B", ["A"], "false", ["温度", "质量"], "解答", "A"]},
        {first: [0, 2, 0, 1.5, 0.01, 1]},
    )
    rows = submitted_rows(database)

    with database.connect() as conn:
        for class_id in (None, records["class_a"], records["class_b"]):
            filters = AnalysisFilters(classId=class_id)
            packet = analytics.analysis(conn, teacher, task["taskId"], filters)
            assert actual_questions(packet) == expected_questions(
                rows, paper, task["taskId"], class_id
            )
            assert (
                wide_keys(analytics.analysis(Explaining(conn), teacher, task["taskId"], filters))
                == []
            )
        filters = ClassAnalysisFilters.model_validate(RANGE)
        packet = cohort.class_analysis(conn, teacher, records["class_a"], filters)
        knowledge = [
            {**item, "taskIds": sorted(item["taskIds"]), "studentIds": sorted(item["studentIds"])}
            for item in packet["knowledge_items"]
        ]
        assert sorted(knowledge, key=lambda item: (item["order"], item["paperItemId"])) == (
            expected_knowledge(rows, records["class_a"])
        )
        assert (
            wide_keys(cohort.class_analysis(Explaining(conn), teacher, records["class_a"], filters))
            == []
        )

    # The recount covers each edge case the packets must keep exact.
    empty = expected_questions(rows, paper, task["taskId"], records["class_b"])
    assert all(
        q["gradedCount"] == 0 and q["scoreSum"] is None and q["unanswered"] == 0 for q in empty
    )
    whole = expected_questions(rows, paper, task["taskId"])
    assert (
        whole[5]["gradedCount"] == 0
        and whole[5]["scoreSum"] is None
        and whole[5]["unanswered"] == 4
    )
    assert whole[4]["unanswered"] == 4 and whole[4]["scoreSum"] == "0.01"
    assert whole[1]["scoreSum"] == "3.00" and whole[0]["fullCount"] == 2
