"""Keep A55 as a historical V1 receipt lookup and remove the V2 write contract."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V2_PACKAGE_SCHEMAS = {
    "QuestionImportPackage",
    "ImportPackageQuestion",
    "ImportQuestionCreateRequest",
    "ImportQuestionContent",
    "ImportQuestionWriteContent",
    *(
        f"Import{kind}Question{write}Content"
        for kind in ("Single", "Multiple", "Judge", "Blank", "Essay")
        for write in ("", "Write")
    ),
}


def apply_import_retirement(spec):
    """Update only the legacy upload contract and its obsolete schemas."""
    legacy = spec["paths"]["/teacher/questions/import"]["post"]
    legacy["summary"] = "核对已登记的 V1 原包回执"
    legacy["description"] = (
        "仅接受已经成功登记或导入的原版V1 ZIP。教师会话、来源及CSRF必检。"
        "按教师、批次编号和原内容摘要查询，匹配时返回200，新增题目和图片均为0。"
        "同批次换内容返回409，未成功登记的V1包返回422 IMPORT_VERSION_CONVERSION_REQUIRED。"
        "V2包含原先成功过的包一律返回422 INVALID_IMPORT_PACKAGE，fieldErrors定位到version。"
        "新题请使用A69上传V3 ZIP。"
    )
    legacy["responses"].pop("201", None)
    legacy["responses"]["200"]["description"] = "已登记的 V1 原包回执，新增题目和图片均为0"
    schemas = spec["components"]["schemas"]
    for name in V2_PACKAGE_SCHEMAS:
        schemas.pop(name, None)
    result = schemas["QuestionImportResult"]
    result.pop("allOf", None)
    for field, value in (
        ("replayed", True),
        ("createdQuestionCount", 0),
        ("createdMediaCount", 0),
    ):
        result["properties"][field]["const"] = value
    conversion = spec["x-error-catalog"]["IMPORT_VERSION_CONVERSION_REQUIRED"]
    conversion["message"] = "版本1导入包需转换为版本3"
    conversion["clientAction"] = "未登记的旧包按V3规范重新制包。已登记的V1原包可以核对回执。"


def main():
    spec_path = ROOT / "docs/openapi.json"
    spec = json.loads(spec_path.read_text())
    apply_import_retirement(spec)
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
