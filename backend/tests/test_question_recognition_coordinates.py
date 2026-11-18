"""Declared supplier coordinates are adapted, never inferred from numeric ranges."""

from io import BytesIO

import pytest
from PIL import Image

from .question_support import image_bytes
from .recognition_support import (
    FakeProvider,
    inline_vision_result,
    recognition_settings,  # noqa: F401 -- pytest fixture
    vision_result,
)
from .roster_support import snapshot_rows
from .test_foundation_api import API, login
from .test_question_recognitions import count_questions, read_job, upload


@pytest.fixture(autouse=True)
def supplier(client, app):
    fake = FakeProvider()
    app.state.recognitions.provider = fake
    return fake


def test_declared_thousand_coordinates_from_real_attempt_produce_expected_crop(
    client, app, supplier
):
    login(client)
    raw = inline_vision_result(score=2)
    raw["coordinateSystem"] = "normalized_1000"
    # Retain the exact bbox and source dimensions observed in real attempt 3;
    # use fictional text and a synthetic image, never a live database fixture.
    raw["question"]["stem"][1]["bbox"] = [30, 250, 870, 610]
    supplier.results = [raw]
    job = upload(client, images=[image_bytes(size=(1100, 808))]).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["status"] == "succeeded"
    assert item["originalResult"]["coordinateSystem"] == "normalized_1000"
    assert item["originalResult"]["question"]["stem"][1]["bbox"] == [30, 250, 870, 610]
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    block = draft["content"]["stem"][1]
    assert block["type"] == "image" and "bbox" not in block
    response = client.get(API + "/media/" + block["mediaId"] + "/content")
    assert response.status_code == 200
    with Image.open(BytesIO(response.content)) as crop:
        assert crop.size == (924, 291)
    assert raw["question"]["stem"][1]["bbox"] == [30, 250, 870, 610]


@pytest.mark.parametrize(
    ("system", "box"),
    [
        (None, [30, 250, 870, 610]),
        ("normalized_1", [30, 250, 870, 610]),
        ("pixels", [30, 250, 870, 610]),
        ("normalized_1000", [-1, 250, 870, 610]),
        ("normalized_1000", [30, 250, 1001, 610]),
        ("normalized_1000", [30.5, 250, 870, 610]),
        ("normalized_1000", [True, 250, 870, 610]),
        ("normalized_1000", [870, 250, 30, 610]),
        ("normalized_1000", [30, 610, 870, 250]),
        ("normalized_1000", [30, 250, 30, 610]),
        ("normalized_1000", [30, 250, 870]),
        ("normalized_1000", ["30", 250, 870, 610]),
    ],
)
def test_no_guessed_coordinate_system_or_invalid_thousand_box(
    client, app, supplier, database, system, box
):
    login(client)
    raw = inline_vision_result()
    if system is not None:
        raw["coordinateSystem"] = system
    raw["question"]["stem"][1]["bbox"] = box
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert job["status"] == "failed" and count_questions(database) == 0
    assert job["items"][0]["error"]["code"] == "RECOGNITION_INVALID_RESULT"
    assert snapshot_rows(database, "SELECT count(*) AS n FROM public.media_files")[0]["n"] == 0


@pytest.mark.parametrize("system", [None, "normalized_1", "normalized_1000"])
def test_legacy_region_references_use_declared_coordinates(client, app, supplier, system):
    login(client)
    raw = vision_result()
    if system is not None:
        raw["coordinateSystem"] = system
    if system == "normalized_1000":
        raw["regions"][0]["bbox"] = [0, 0, 1000, 1000]
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert job["status"] == "completed"
    image = job["items"][0]["latestResult"]["content"]["stem"][1]
    response = client.get(API + "/media/" + image["mediaId"] + "/content")
    with Image.open(BytesIO(response.content)) as crop:
        assert crop.size == (8, 6)
