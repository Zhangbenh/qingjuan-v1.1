"""V3 package authoring keeps exact question values and retires V2."""

import json
import sys
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_upload_package as builder
from app.errors import ApiError
from app.modules.question_import_jobs.package import parse_v3


def reviewed(tmp_path, score):
    document, _ = builder.example()
    item = document["questions"][2]
    item["request"]["defaultScore"] = Decimal(score)
    item["request"]["content"]["knowledgeTags"] = ["旧名称不能猜归属"]
    item["request"]["content"]["knowledgePointIds"] = [str(uuid4())]
    (tmp_path / "questions.json").write_text(builder.exact_json({"questions": [item]}))


def test_retired_v2_cannot_be_used_to_build_an_upload(tmp_path):
    document, assets = builder.example()
    document["version"] = 2
    output = tmp_path / "version2.zip"
    with pytest.raises(ValueError, match="只生成版本3"):
        builder.write_zip(output, document, assets)
    assert not output.exists()
    (tmp_path / "questions.json").write_text(builder.exact_json(document))
    with pytest.raises(ValueError, match="版本2导入包已停用"):
        builder.from_reviewed(tmp_path, str(uuid4()))


def test_conversion_preserves_and_rejects_overprecision(tmp_path):
    reviewed(tmp_path, "0.100000000000000000001")
    document, assets = builder.from_reviewed(tmp_path, str(uuid4()))
    assert document["questions"][0]["request"]["defaultScore"] == Decimal(
        "0.100000000000000000001"
    )
    with pytest.raises(ApiError) as failure:
        builder.write_zip(tmp_path / "invalid.zip", document, assets)
    assert failure.value.code == "INVALID_IMPORT_PACKAGE"
    assert not (tmp_path / "invalid.zip").exists()


def test_valid_decimal_roundtrip_and_source_preservation(tmp_path):
    reviewed(tmp_path, "4.35")
    before = (tmp_path / "questions.json").read_bytes()
    document, assets = builder.from_reviewed(tmp_path, str(uuid4()))
    output = tmp_path / "valid.zip"
    builder.write_zip(output, document, assets)
    with output.open("rb") as source, parse_v3(source) as package:
        assert package.version == 3
        assert package.questions[0].request["defaultScore"] == Decimal("4.35")
        assert "knowledgePointIds" not in package.questions[0].request["content"]
        assert "knowledgeTags" not in package.questions[0].request["content"]
    assert (tmp_path / "questions.json").read_bytes() == before
    assert json.loads(builder.exact_json({"score": Decimal("4.35")})) == {"score": 4.35}
