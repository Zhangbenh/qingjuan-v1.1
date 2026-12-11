from __future__ import annotations

from copy import deepcopy

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.main import create_app

from .paper_support import (
    create_paper,
    history_rows,
    new_item,
    paper_snapshot,
    publish_paper_history,
    save_body,
)
from .question_support import (
    create_question,
    image_bytes,
    media_rows,
    question_payload,
    stored_files,
    uploaded_image,
)
from .roster_support import read_ok, request_write
from .support import ORIGIN
from .test_foundation_api import assert_error, login


def image_block(image):
    return {"type": "image", "mediaId": image["mediaId"], "alt": "真实原始配图"}


def test_media_pool_is_this_paper_own_uploads_and_its_actual_source_not_other_readable_papers(
    client, database, records, settings
):
    login(client)
    own = uploaded_image(client)
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        old = uploaded_image(other, image_bytes(color=(11, 12, 13)))
        unrelated = uploaded_image(other, image_bytes(color=(21, 22, 23)))
    source = create_question(client, question_payload("essay"))
    # A trusted imported bank snapshot can legitimately refer to another uploader.
    # This fixture is created only inside the disposable verification database.
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.questions SET stem=%s WHERE id=%s",
            (
                Jsonb([{"type": "image", "media_id": old["mediaId"], "alt": "真实原始配图"}]),
                source["id"],
            ),
        )
    source = read_ok(client, f"/teacher/questions/{source['id']}", "QuestionDetail")
    paper = create_paper(client, [new_item(source=source["id"], content=source["content"])])[
        "paper"
    ]
    assert client.get(old["contentUrl"]).content == image_bytes(color=(11, 12, 13))
    before = paper_snapshot(database, paper["id"])
    # An image already used by an active bank question can be placed in a new paper.
    bank_item = new_item()
    bank_item["content"]["stem"] = [image_block(old)]
    reused = request_write(
        client,
        "POST",
        "/teacher/papers",
        {"title": "选用题库配图", "subject": "科学", "items": [bank_item]},
    )
    assert reused.status_code == 201, reused.text
    # An upload that no bank question uses stays private to its uploader.
    hidden = new_item(source=source["id"])
    hidden["content"]["stem"] = [image_block(unrelated)]
    assert_error(
        request_write(
            client,
            "POST",
            "/teacher/papers",
            {"title": "不得借阅未引用图片", "subject": "科学", "items": [hidden]},
        ),
        404,
        "RESOURCE_NOT_FOUND",
    )
    assert paper_snapshot(database, paper["id"]) == before
    # An uploader can use their own upload without a source question.
    manual = new_item()
    manual["content"]["stem"] = [image_block(own)]
    assert create_paper(client, [manual])["paper"]["items"][0]["sourceQuestionId"] is None

    # A currently readable own source may add its real current image, even archived.
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.questions SET stem=%s WHERE id=%s",
            (
                Jsonb([{"type": "image", "media_id": unrelated["mediaId"], "alt": "真实原始配图"}]),
                source["id"],
            ),
        )
    changed_source = read_ok(client, f"/teacher/questions/{source['id']}", "QuestionDetail")
    archived_source = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{source['id']}/status",
        {
            "status": "archived",
            "expectedUpdatedAt": changed_source["updatedAt"],
        },
    )
    assert archived_source.status_code == 200
    changed_items = deepcopy(paper["items"])
    changed_items[0]["content"]["stem"].append(image_block(unrelated))
    saved = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, items=changed_items)
    )
    assert saved.status_code == 200, saved.text
    paper = saved.json()["paper"]
    # Old pool is per whole paper, so moving an old image to a new manual item is valid.
    addition = new_item(order=2, key="manual-old-image")
    addition["content"]["stem"] = [image_block(old)]
    saved = request_write(
        client,
        "PUT",
        f"/teacher/papers/{paper['id']}",
        save_body(paper, items=[*paper["items"], addition]),
    )
    assert saved.status_code == 200, saved.text
    paper = saved.json()["paper"]

    # Publishing, then copying/archiving the frozen snapshot cannot rewrite task answers
    # or duplicate original bytes. Neither copy nor old-image reads re-query the bank.
    publish_paper_history(database, records, paper)
    locked = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    history, files, metadata = (
        history_rows(database),
        stored_files(settings.media_root),
        media_rows(database),
    )
    copied = request_write(
        client,
        "POST",
        f"/teacher/papers/{paper['id']}/copy",
        {
            "expectedUpdatedAt": locked["updatedAt"],
        },
    )
    assert copied.status_code == 201, copied.text
    assert [item["content"] for item in copied.json()["items"]] == [
        item["content"] for item in paper["items"]
    ]
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/papers/{paper['id']}/status",
        {
            "status": "archived",
            "expectedUpdatedAt": locked["updatedAt"],
        },
    )
    assert archived.status_code == 200
    for image, expected in [
        (old, image_bytes(color=(11, 12, 13))),
        (unrelated, image_bytes(color=(21, 22, 23))),
    ]:
        response = client.get(image["contentUrl"])
        assert response.status_code == 200 and response.content == expected
        assert response.headers["cache-control"] == "private, no-store"
    assert history_rows(database) == history
    assert stored_files(settings.media_root) == files
    assert media_rows(database) == metadata


def test_existing_foreign_source_keeps_old_snapshot_and_bank_images_can_be_reused(
    client, database, settings
):
    login(client)
    old = uploaded_image(client)
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=true WHERE login_name=%s", ("fixture.teacher.b",)
        )
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        private = uploaded_image(other, image_bytes(color=(31, 32, 33)))
        loose = uploaded_image(other, image_bytes(color=(41, 42, 43)))
        payload = question_payload("essay")
        payload["content"]["stem"] = [image_block(private)]
        foreign_source = create_question(other, payload)
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=false WHERE login_name=%s", ("fixture.teacher.b",)
        )
    item = new_item()
    item["content"]["stem"] = [image_block(old)]
    paper = create_paper(client, [item])["paper"]
    # A legacy cross-author source remains traceable without granting current source access.
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.paper_items SET source_question_id=%s WHERE id=%s",
            (
                foreign_source["id"],
                paper["items"][0]["paperItemId"],
            ),
        )
    paper = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    valid = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, title="保留历史来源")
    )
    assert valid.status_code == 200
    paper = valid.json()["paper"]
    before = paper_snapshot(database, paper["id"])
    blocked = deepcopy(paper["items"])
    blocked[0]["content"]["stem"].append(image_block(loose))
    assert_error(
        request_write(
            client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, items=blocked)
        ),
        404,
        "RESOURCE_NOT_FOUND",
    )
    assert paper_snapshot(database, paper["id"]) == before
    reused = deepcopy(paper["items"])
    reused[0]["content"]["stem"].append(image_block(private))
    saved = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, items=reused)
    )
    assert saved.status_code == 200, saved.text
    assert any(
        block.get("mediaId") == private["mediaId"]
        for block in saved.json()["paper"]["items"][0]["content"]["stem"]
    )
