"""The optional list face remains faithful to ordinary questions and bounds long ones."""

from .question_support import create_question, question_payload, uploaded_image
from .roster_support import read_ok
from .test_foundation_api import API, assert_error, login
from .test_question_drafts import create_draft

QUESTIONS = "/teacher/questions"


def image_blocks(client):
    return [
        {"type": "image", "mediaId": uploaded_image(client)["mediaId"], "alt": label}
        for label in ("实验图", "记录图", "左边选项图", "右边选项图")
    ]


def text_block(text):
    return {"type": "text", "text": text}


def test_face_opt_in_preserves_four_choice_question_and_empty_draft(client):
    login(client)
    images = image_blocks(client)
    payload = question_payload()
    payload["content"]["stem"] = [images[0], text_block("观察\n记录。"), images[1]]
    payload["content"]["options"] = [
        {"id": "A", "content": [text_block("选择甲")]},
        {"id": "B", "content": [images[2]]},
        {"id": "C", "content": [text_block("选择丙"), images[3]]},
        {"id": "D", "content": [text_block("选择丁")]},
    ]
    created = create_question(client, payload)

    baseline = read_ok(client, QUESTIONS, "QuestionPage")
    assert "face" not in baseline["items"][0]
    assert read_ok(client, QUESTIONS, "QuestionPage", includeFace="false") == baseline
    rich = read_ok(client, QUESTIONS, "QuestionPage", includeFace="true")
    expected_face = {
        "stem": payload["content"]["stem"],
        "options": payload["content"]["options"],
        "blankCount": 0,
        "truncated": False,
    }
    assert rich["items"][0].pop("face") == expected_face
    assert rich == baseline
    assert {"referenceAnswer", "rubric"} <= created["content"].keys()
    assert_error(
        client.get(API + QUESTIONS, params={"includeFace": "yes"}), 422, "VALIDATION_ERROR"
    )

    create_draft(client)
    drafts = read_ok(client, QUESTIONS, "QuestionPage", status="draft", includeFace="true")
    assert drafts["items"][0]["face"] == {
        "stem": [],
        "options": [],
        "blankCount": None,
        "truncated": False,
    }

    client.cookies.clear()
    login(client, "fixture.teacher.b")
    shared = read_ok(client, QUESTIONS, "QuestionPage", status="all", includeFace="true")
    assert [row["face"] for row in shared["items"]] == [expected_face]
    assert read_ok(client, QUESTIONS, "QuestionPage", status="draft")["items"] == []


def test_long_face_bounds_text_options_and_images_and_keeps_detail_complete(client):
    login(client)
    payload = question_payload()
    images = image_blocks(client)
    long_alt = {**images[0], "alt": "图" * 150}
    payload["content"]["stem"] = [text_block("题" * 4500), long_alt, *images[1:], images[0]]
    payload["content"]["options"] = [
        {"id": label, "content": [text_block(label + "项" * 449)]} for label in "ABCDEFGHI"
    ]
    payload["content"]["options"][0]["content"] = [text_block("A" + "项" * 9)] * 5
    created = create_question(client, payload)

    page = read_ok(client, QUESTIONS, "QuestionPage", includeFace="true")
    assert read_ok(client, QUESTIONS, "QuestionPage", includeFace="true") == page
    face = page["items"][0]["face"]
    assert face["truncated"] is True
    assert [item["id"] for item in face["options"]] == list("ABCDEFGH")
    assert len(face["options"][0]["content"]) == 4
    for option in face["options"]:
        assert option["content"][0]["text"].startswith(option["id"])
    assert face["stem"][1:] == [{**long_alt, "alt": "图" * 120}, *images[1:]]
    blocks = face["stem"] + [block for item in face["options"] for block in item["content"]]
    assert sum(len(block["text"]) for block in blocks if block["type"] == "text") == 2000
    detail = read_ok(client, QUESTIONS + "/" + created["id"], "QuestionReadDetail")
    assert detail["content"] == created["content"]
