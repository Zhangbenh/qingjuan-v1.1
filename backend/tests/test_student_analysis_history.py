"""Identity boundaries and immutable publication/knowledge snapshots."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .dashboard_support import historical_task
from .grading_support import confirm_grade, grading_rows, save_draft
from .knowledge_support import POINT_A, POINT_B, POINT_C, kid, seed_legacy_browser_paper
from .paper_support import create_paper, new_item
from .question_support import question_payload
from .roster_support import snapshot_rows
from .student_analysis_support import analysis, published, selection, stable
from .support import ORIGIN
from .task_support import publication_rows, publish_ok, seed_recipient_answers, teach
from .test_foundation_api import API, login


@pytest.fixture(autouse=True)
def teacher_a_reads_as_an_ordinary_teacher(database, records):
    """These cases describe a teaching teacher. Administrators see every class."""
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=true WHERE id=%s", (records["teacher_empty"],)
        )
        connection.execute(
            "UPDATE public.users SET is_admin=false WHERE id=%s", (records["teacher_a"],)
        )


def node_rows(result):
    return {row["nodeId"]: row for row in result["knowledge"]}


def test_visible_student_does_not_grant_another_publishers_grades(
    client, records, database, settings
):
    login(client)
    with TestClient(create_app(settings), base_url=ORIGIN) as teacher_b:
        login(teacher_b, "fixture.teacher.b")
        paper = create_paper(teacher_b, [new_item("essay", score=5)])["paper"]
        task, _ = publish_ok(teacher_b, paper, [records["class_b"]])
        seed_recipient_answers(database, task, paper, submitted_scores={records["student_b"]: [5]})
        assert analysis(teacher_b, records["student_b"])["stats"]["averageRate"] == 100
    result = analysis(client, records["student_b"])
    assert result["student"]["identitySource"] == "current"
    assert result["stats"]["assigned"] == 0 and result["knowledge"] == []
    assert selection(client)["subjects"] == []


def test_transfer_archive_and_rename_keep_only_authorized_historical_identity(
    client, records, database, settings
):
    login(client)
    task, _ = published(client, records, database, scores=[4])
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.users SET name='新姓名',identity_number='NEW-001' WHERE id=%s",
            (records["student"],),
        )
        conn.execute("UPDATE public.classes SET name='新班名' WHERE id=%s", (records["class_a"],))
    current = analysis(client, records["student"])
    assert current["student"]["name"] == "新姓名"
    assert current["student"]["number"] == "NEW-001"
    assert current["student"]["currentClass"]["name"] == "新班名"
    assert current["student"]["historicalClass"]["name"] == "验证一班"
    assert current["items"][0]["student"]["name"] == "验证学生"
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE class_id=%s AND left_at IS NULL",
            (records["class_a"],),
        )
        conn.execute(
            "UPDATE public.classes SET status='archived' WHERE id=%s", (records["class_a"],)
        )
        conn.execute(
            "INSERT INTO public.class_members(class_id,user_id) VALUES(%s,%s)",
            (records["class_private"], records["student"]),
        )
    history = analysis(client, records["student"])
    assert history["student"]["identitySource"] == "history"
    assert history["student"]["name"] == "验证学生"
    assert history["student"]["number"] == "FIXTURE-001"
    assert history["student"]["currentClass"] is None
    assert history["stats"]["averageRate"] == 80
    assert history["items"][0]["taskId"] == task["taskId"]
    candidates = selection(client, classId=records["class_a"])
    assert [row["studentId"] for row in candidates["items"]] == [str(records["student"])]
    choice = next(row for row in candidates["classes"] if row["classId"] == str(records["class_a"]))
    assert choice["name"] == "验证一班" and choice["historical"] and not choice["current"]
    assert selection(client, keyword="新姓名")["total"] == 0
    teach(database, records["teacher_b"], records["class_private"])
    with TestClient(create_app(settings), base_url=ORIGIN) as teacher_b:
        login(teacher_b, "fixture.teacher.b")
        visible = analysis(teacher_b, records["student"])
        assert visible["student"]["name"] == "新姓名"
        assert visible["stats"]["assigned"] == 0


def test_partial_formal_zero_and_grading_drafts_do_not_become_complete_grades(
    client, records, database
):
    login(client)
    task, _ = published(client, records, database, maxima=(5, 5), scores=[0, None])
    before = analysis(client, records["student"])
    assert before["stats"] == {
        "assigned": 1,
        "submitted": 1,
        "pending": 1,
        "graded": 0,
        "averageRate": None,
    }
    assert before["items"][0]["totalScore"] is None
    assert before["items"][0]["gradedCount"] == 1
    assert before["knowledgeCoverage"]["gradedAnswers"] == 1
    assert before["knowledge"][0]["rate"] == 0
    answers = grading_rows(database, task)[0]["answers"]
    draft = save_draft(client, task, answers[1]["answerId"], score=5)
    assert draft.status_code == 200, draft.text
    assert stable(analysis(client, records["student"])) == stable(before)
    confirmed = confirm_grade(
        client, task, answers[1]["answerId"], 0, version=draft.json()["answer"]["version"]
    )
    assert confirmed.status_code == 200, confirmed.text
    after = analysis(client, records["student"])
    assert after["stats"]["graded"] == 1 and after["stats"]["averageRate"] == 0
    assert after["items"][0]["totalScore"] == 0
    # An editing draft on a confirmed grade keeps the original formal zero.
    draft = save_draft(
        client, task, answers[1]["answerId"], score=5, version=confirmed.json()["answer"]["version"]
    )
    assert draft.status_code == 200, draft.text
    assert stable(analysis(client, records["student"])) == stable(after)


def test_multi_point_frozen_ancestors_dedup_and_repeated_publications(client, records, database):
    login(client)
    multi = deepcopy(question_payload("essay")["content"])
    multi["knowledgePointIds"] = [str(POINT_A), str(POINT_B)]
    single = deepcopy(multi)
    single["knowledgePointIds"] = [str(POINT_A)]
    paper = create_paper(
        client,
        [new_item(order=1, score=5, content=multi), new_item(order=2, score=5, content=single)],
    )["paper"]
    first = historical_task(database, records, paper, published_at=datetime(2025, 1, 1, tzinfo=UTC))
    second = historical_task(
        database, records, paper, published_at=datetime(2025, 2, 1, tzinfo=UTC)
    )
    for task in (first, second):
        seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: [2, 3]})
    before = analysis(client, records["student"])
    nodes = node_rows(before)
    assert before["stats"]["averageRate"] == 50
    assert before["knowledgeCoverage"] == {
        "gradedAnswers": 4,
        "classifiedAnswers": 4,
        "unclassifiedAnswers": 0,
        "unclassifiedTasks": 0,
    }
    assert nodes[str(POINT_A)]["answerCount"] == 4
    assert nodes[str(POINT_A)]["scoreSum"] == 10
    assert nodes[str(POINT_A)]["fullScoreSum"] == 20
    assert nodes[str(POINT_B)]["answerCount"] == 2
    assert nodes[str(POINT_B)]["rate"] == 40
    for key in ("sciencebook", "scienceunit", "sciencelesson"):
        assert nodes[str(kid(key))]["answerCount"] == 4
        assert nodes[str(kid(key))]["taskCount"] == 2
        assert nodes[str(kid(key))]["rate"] == 50
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.knowledge_nodes SET name='当前目录新名称',status='inactive' WHERE id=%s",
            (POINT_A,),
        )
    assert stable(analysis(client, records["student"])) == stable(before)


def test_latest_in_scope_frozen_name_and_legacy_unclassified_coverage(client, records, database):
    login(client)
    first_paper = create_paper(client, [new_item(score=0.03)])["paper"]
    first = historical_task(
        database, records, first_paper, published_at=datetime(2025, 1, 1, tzinfo=UTC)
    )
    seed_recipient_answers(
        database, first, first_paper, submitted_scores={records["student"]: [0.01]}
    )
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.knowledge_nodes SET name='观察（新版）' WHERE id=%s", (POINT_A,)
        )
    second_paper = create_paper(client, [new_item(score=0.03)])["paper"]
    second = historical_task(
        database, records, second_paper, published_at=datetime(2025, 2, 1, tzinfo=UTC)
    )
    seed_recipient_answers(
        database, second, second_paper, submitted_scores={records["student"]: [0.02]}
    )
    all_result = analysis(client, records["student"])
    assert all_result["stats"]["averageRate"] == 50
    assert node_rows(all_result)[str(POINT_A)]["name"] == "观察（新版）"
    old_result = analysis(client, records["student"], to="2025-02-01T00:00:00Z")
    assert old_result["stats"]["averageRate"] == 33.33
    assert node_rows(old_result)[str(POINT_A)]["name"] == "观察"
    legacy = seed_legacy_browser_paper(database, records)
    # Read the existing compatible draft through the API; no inference from text tags.
    legacy_paper = client.get(API + f"/teacher/papers/{legacy['paperId']}").json()
    task = historical_task(
        database, records, legacy_paper, published_at=datetime(2025, 3, 1, tzinfo=UTC)
    )
    seed_recipient_answers(database, task, legacy_paper, submitted_scores={records["student"]: [0]})
    result = analysis(client, records["student"])
    assert result["stats"]["graded"] == 3
    assert result["knowledgeCoverage"] == {
        "gradedAnswers": 3,
        "classifiedAnswers": 2,
        "unclassifiedAnswers": 1,
        "unclassifiedTasks": 1,
    }
    assert node_rows(result)[str(POINT_A)]["answerCount"] == 2


def test_publication_time_half_open_range_stable_ties_and_get_never_writes(
    client, records, database
):
    login(client)
    paper = create_paper(client, [new_item(score=1)])["paper"]
    instant = datetime(2025, 1, 1, 0, 0, 0, 123456, tzinfo=UTC)
    tasks = [
        historical_task(database, records, paper, published_at=instant + timedelta(seconds=i))
        for i in (0, 0, 1)
    ]
    for task in tasks:
        seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: [1]})
    before = publication_rows(database)
    members = snapshot_rows(database, "SELECT * FROM public.class_members ORDER BY id")
    result = analysis(
        client,
        records["student"],
        **{
            "from": instant.isoformat().replace("+00:00", "Z"),
            "to": (instant + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
        },
    )
    assert result["total"] == 2
    assert [row["taskId"] for row in result["items"]] == sorted(
        task["taskId"] for task in tasks[:2]
    )
    empty = analysis(client, records["student"], subject="数学")
    assert empty["total"] == 0 and empty["stats"]["averageRate"] is None
    selection(client)
    assert publication_rows(database) == before
    assert snapshot_rows(database, "SELECT * FROM public.class_members ORDER BY id") == members


def test_latest_unstarted_snapshot_renames_existing_contribution_without_new_nodes(
    client, records, database
):
    login(client)
    first_paper = create_paper(client, [new_item(score=5)])["paper"]
    first = historical_task(
        database, records, first_paper, published_at=datetime(2025, 1, 1, tzinfo=UTC)
    )
    seed_recipient_answers(database, first, first_paper, submitted_scores={records["student"]: [4]})
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.knowledge_nodes SET name='新版冻结名称' WHERE id=%s", (POINT_A,)
        )
    content = deepcopy(question_payload("essay")["content"])
    content["knowledgePointIds"] = [str(POINT_A), str(POINT_C)]
    second_paper = create_paper(client, [new_item(score=5, content=content)])["paper"]
    historical_task(database, records, second_paper, published_at=datetime(2025, 2, 1, tzinfo=UTC))
    result = analysis(client, records["student"])
    nodes = node_rows(result)
    assert result["stats"] == {
        "assigned": 2,
        "submitted": 1,
        "pending": 0,
        "graded": 1,
        "averageRate": 80,
    }
    assert nodes[str(POINT_A)]["name"] == "新版冻结名称"
    assert nodes[str(POINT_A)]["answerCount"] == 1 and nodes[str(POINT_A)]["scoreSum"] == 4
    assert str(POINT_C) not in nodes
    assert result["knowledgeCoverage"]["gradedAnswers"] == 1
    old = analysis(client, records["student"], to="2025-02-01T00:00:00Z")
    assert node_rows(old)[str(POINT_A)]["name"] == "观察"
