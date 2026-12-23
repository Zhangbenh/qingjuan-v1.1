from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier, Event

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.papers import repository

from .paper_support import create_paper, delete_paper, new_item, paper_snapshot, save_body
from .roster_support import read_ok, request_write, snapshot_rows
from .support import ORIGIN
from .test_foundation_api import API, assert_error, login


@pytest.mark.parametrize("operation", ["create", "copy", "replace", "reorder", "subject", "delete"])
def test_partial_paper_writes_fully_roll_back_including_item_ids_and_timestamps(
    client, database, monkeypatch, operation
):
    login(client)
    paper = create_paper(client, [new_item(order=1), new_item(order=2)])["paper"]
    tables = {
        table: snapshot_rows(database, f"SELECT * FROM public.{table} ORDER BY id")
        for table in ("papers", "paper_items")
    }
    hook = (
        "delete_item"
        if operation == "delete"
        else "update_item"
        if operation == "reorder"
        else "create_item"
    )
    original = getattr(repository, hook)

    def fail_after_partial_write(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("verification database partial-write fault")

    monkeypatch.setattr(repository, hook, fail_after_partial_write)
    if operation == "create":
        response = request_write(
            client,
            "POST",
            "/teacher/papers",
            {
                "title": "不应出现的半张卷",
                "subject": "科学",
                "items": [new_item()],
            },
        )
    elif operation == "copy":
        response = request_write(
            client,
            "POST",
            f"/teacher/papers/{paper['id']}/copy",
            {
                "expectedUpdatedAt": paper["updatedAt"],
            },
        )
    elif operation == "delete":
        response = delete_paper(client, paper["id"], paper["updatedAt"])
    else:
        items = deepcopy(paper["items"])
        changes = {"title": "同事务的标题修改"}
        if operation == "replace":
            items = [items[0], new_item(order=2)]
        elif operation == "reorder":
            items.reverse()
            for index, item in enumerate(items, 1):
                item["order"] = index
        else:
            changes["subject"] = "数学"
            for item in items:
                item["content"]["subject"] = "数学"
                from .knowledge_support import MATH_POINT

                item["content"]["knowledgePointIds"] = [str(MATH_POINT)]
        response = request_write(
            client,
            "PUT",
            f"/teacher/papers/{paper['id']}",
            save_body(paper, items=items, **changes),
        )
    assert_error(response, 500, "INTERNAL_ERROR")
    for table, before in tables.items():
        assert snapshot_rows(database, f"SELECT * FROM public.{table} ORDER BY id") == before


@pytest.mark.parametrize("other_operation", ["save", "archive", "delete"])
def test_competing_whole_paper_operations_have_one_atomic_winner(
    client, database, settings, other_operation
):
    login(client)
    paper = create_paper(client, [new_item(order=1), new_item(order=2)])["paper"]
    barrier = Barrier(2)
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other)

        def first():
            barrier.wait(timeout=5)
            items = deepcopy(paper["items"])
            items[0]["score"] = 8
            return request_write(
                client,
                "PUT",
                f"/teacher/papers/{paper['id']}",
                save_body(paper, title="并发保存甲", items=items),
            )

        def second():
            barrier.wait(timeout=5)
            if other_operation == "delete":
                return delete_paper(other, paper["id"], paper["updatedAt"])
            if other_operation == "archive":
                return request_write(
                    other,
                    "PATCH",
                    f"/teacher/papers/{paper['id']}/status",
                    {
                        "status": "archived",
                        "expectedUpdatedAt": paper["updatedAt"],
                    },
                )
            return request_write(
                other, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, title="并发保存乙")
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            left, right = executor.submit(first), executor.submit(second)
            responses = [left.result(timeout=20), right.result(timeout=20)]
    assert sum(response.status_code == 200 for response in responses) == 1
    loser = next(response for response in responses if response.status_code != 200)
    if loser.status_code == 404:
        assert other_operation == "delete" and responses[1].status_code == 200
        assert_error(loser, 404, "RESOURCE_NOT_FOUND")
        assert paper_snapshot(database, paper["id"]) == {"paper": [], "items": []}
        return
    assert_error(loser, 409, "UPDATE_CONFLICT")
    current = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    assert len(current["items"]) == 2
    assert {row["paperItemId"] for row in current["items"]} == {
        row["paperItemId"] for row in paper["items"]
    }
    assert current["title"] in {paper["title"], "并发保存甲", "并发保存乙"}
    assert [row["order"] for row in current["items"]] == [1, 2]
    if current["title"] == "并发保存甲":
        assert current["fullScore"] == 8.29
    else:
        assert current["fullScore"] == 0.58


def test_paper_detail_holds_parent_snapshot_while_loading_items(
    client, database, records, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item(order=1), new_item(order=2)])["paper"]
    read_locked, release_read, writer_started, writer_done = Event(), Event(), Event(), Event()
    original = repository.find_paper

    def controlled_find(conn, paper_id, actor_id, *, lock=False, **kwargs):
        if lock == "share":
            result = original(conn, paper_id, actor_id, lock=lock, **kwargs)
            read_locked.set()
            assert release_read.wait(timeout=5)
            return result
        if lock is True:
            writer_started.set()
        return original(conn, paper_id, actor_id, lock=lock, **kwargs)

    monkeypatch.setattr(repository, "find_paper", controlled_find)

    def save():
        # Bypass the same-account auth lock so this tests the paper's own read boundary.
        # The mutation still follows the repository rule: parent before children.
        try:
            with database.connect() as connection:
                repository.find_paper(connection, paper["id"], records["teacher_a"], lock=True)
                for item in paper["items"]:
                    repository.delete_item(connection, item["paperItemId"])
                repository.update_paper(connection, paper["id"], "已清空的新版本", "科学", "", None)
        finally:
            writer_done.set()

    with ThreadPoolExecutor(max_workers=2) as executor:
        read_future = executor.submit(client.get, API + f"/teacher/papers/{paper['id']}")
        try:
            assert read_locked.wait(timeout=5)
            write_future = executor.submit(save)
            assert writer_started.wait(timeout=5)
            assert not writer_done.wait(timeout=0.1)
        finally:
            release_read.set()
        read_response = read_future.result(timeout=10)
        write_future.result(timeout=10)
    assert read_response.status_code == 200 and read_response.json() == paper
    current = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    assert current["questionCount"] == 0
    assert current["fullScore"] == 0
    assert current["items"] == []
