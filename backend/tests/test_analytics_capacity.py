"""Dense upper-bound packet check in the disposable database (normal triggers)."""

from time import perf_counter

from .paper_support import create_paper, new_item
from .task_support import add_students, publish_ok
from .test_foundation_api import API, login


def test_dense_999_questions_100_submitted_students_use_page_bounded_reads(
    client, records, database
):
    database.require_disposable()
    add_students(database, records["class_a"], count=99)
    login(client)
    paper = create_paper(client, [new_item("essay", order=i, score=0.01) for i in range(1, 1000)])[
        "paper"
    ]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    with database.connect() as conn:
        conn.execute(
            """UPDATE public.task_students s SET status='draft',
            started_at=greatest(clock_timestamp(),t.published_at)
            FROM public.tasks t WHERE s.task_id=t.id AND t.id=%s""",
            (task["taskId"],),
        )
        conn.execute(
            """INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content)
            SELECT s.id,i.id,to_jsonb('容量验证答案'::text) FROM public.task_students s
            JOIN public.tasks t ON t.id=s.task_id JOIN public.paper_items i ON i.paper_id=t.paper_id
            WHERE t.id=%s""",
            (task["taskId"],),
        )
        conn.execute(
            """UPDATE public.task_students SET status='submitted',
            submitted_at=greatest(clock_timestamp(),started_at),submission_source='student'
            WHERE task_id=%s""",
            (task["taskId"],),
        )
    began = perf_counter()
    response = client.get(API + f"/teacher/tasks/{task['taskId']}/analysis")
    assert response.status_code == 200, response.text
    analysis_seconds = perf_counter() - began
    data = response.json()
    assert data["stats"]["submitted"] == data["stats"]["pending"] == 100
    assert len(data["questions"]) == 999
    began = perf_counter()
    response = client.get(
        API + f"/teacher/tasks/{task['taskId']}/results", params={"pageSize": 100}
    )
    assert response.status_code == 200, response.text
    matrix_seconds = perf_counter() - began
    matrix = response.json()
    assert len(matrix["items"]) == 100 and len(matrix["questions"]) == 999
    assert all(len(row["cells"]) == 999 for row in matrix["items"])
    assert all(
        cell["answerId"] is not None and cell["gradingState"] == "pending"
        for row in matrix["items"]
        for cell in row["cells"]
    )
    # Backend's real application connection keeps its 5-second SQL timeout.
    print(f"dense capacity: analysis={analysis_seconds:.3f}s matrix={matrix_seconds:.3f}s")
