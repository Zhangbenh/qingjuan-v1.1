"""Student analysis helpers only create fixtures in disposable databases."""

from .paper_support import create_paper, new_item
from .task_support import publish_ok, seed_recipient_answers
from .test_foundation_api import API, assert_contract

BASE = "/teacher/learning/students"
RANGE = {"subject": "科学", "from": "2000-01-01T00:00:00Z", "to": "2100-01-01T00:00:00Z"}


def selection(client, **params):
    response = client.get(API + BASE, params=params)
    assert response.status_code == 200, response.text
    assert_contract(response, "LearningStudentPage")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-trace-id"]
    return response.json()


def analysis(client, student, **params):
    response = client.get(API + BASE + f"/{student}", params=RANGE | params)
    assert response.status_code == 200, response.text
    assert_contract(response, "StudentLearningAnalysis")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-trace-id"]
    return response.json()


def published(
    client, records, database, *, maxima=(5,), scores=None, items=None, title="学生分析验证"
):
    paper = create_paper(
        client,
        items or [new_item("essay", order=i, score=value) for i, value in enumerate(maxima, 1)],
        title=title,
    )["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]], title=title)
    if scores is not None:
        seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: scores})
    return task, paper


def stable(value):
    return {key: data for key, data in value.items() if key != "asOf"}
