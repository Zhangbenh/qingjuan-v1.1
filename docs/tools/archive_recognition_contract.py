"""Keep archived recognition routes explicit in the current API contract."""
from __future__ import annotations

import json
from pathlib import Path

ARCHIVED_IDS = {f"A{number}" for number in range(62, 67)}
MESSAGE = "图片识题已归档，请使用手工录题或ZIP导入"


def apply_archive(spec):
    schemas = spec["components"]["schemas"]
    enum = schemas["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
    if "RECOGNITION_ARCHIVED" not in enum:
        enum.append("RECOGNITION_ARCHIVED")
    spec["x-error-catalog"]["RECOGNITION_ARCHIVED"] = {
        "httpStatus": 503,
        "message": MESSAGE,
        "clientAction": "返回题库，使用手工录题或标准ZIP导入；当前版本不重试识别。已有草稿可按普通手工草稿校对、保存和确认。",
    }
    safety_errors = {
        "SESSION_REQUIRED", "SESSION_EXPIRED", "SESSION_REVOKED", "ACCOUNT_DISABLED",
        "FORBIDDEN", "CSRF_INVALID", "ORIGIN_NOT_ALLOWED", "INVALID_JSON",
        "VALIDATION_ERROR", "PAYLOAD_TOO_LARGE", "UNSUPPORTED_MEDIA_TYPE",
        "DEPENDENCY_UNAVAILABLE", "INTERNAL_ERROR", "RECOGNITION_ARCHIVED",
    }
    for methods in spec["paths"].values():
        for operation in methods.values():
            code = operation["operationId"]
            if code in ARCHIVED_IDS:
                operation["summary"] = "已归档：" + operation["summary"].removeprefix("已归档：")
                operation["description"] = (
                    "2026-11-17起归档，当前版本不可用。通过现有会话、角色、来源和CSRF检查后，"
                    "返回503 RECOGNITION_ARCHIVED，不读取或保存识题任务、原图，不调用供应商。"
                    "下方请求模型保留供历史客户端定位；恢复需先修改代码和重新验收。"
                )
                operation["deprecated"] = True
                operation["x-runtime-status"] = "archived"
                operation["x-archived-at"] = "2026-11-17"
                operation["x-error-codes"] = [
                    item for item in operation.get("x-error-codes", []) if item in safety_errors
                ]
                if "RECOGNITION_ARCHIVED" not in operation["x-error-codes"]:
                    operation["x-error-codes"].append("RECOGNITION_ARCHIVED")
                operation["responses"] = {
                    status: value for status, value in operation["responses"].items()
                    if not status.startswith("2")
                    and any(
                        str(spec["x-error-catalog"][item]["httpStatus"]) == status
                        for item in operation["x-error-codes"]
                    )
                }
                operation["responses"]["503"] = {"$ref": "#/components/responses/CommonError503"}
            if code == "A09":
                errors = operation.setdefault("x-error-codes", [])
                if "QUALITY_REVIEW_CONFLICT" in errors:
                    errors.remove("QUALITY_REVIEW_CONFLICT")
                if "RECOGNITION_ARCHIVED" not in errors:
                    errors.append("RECOGNITION_ARCHIVED")
            if code == "A10":
                errors = operation.setdefault("x-error-codes", [])
                if "QUESTION_REVIEW_REQUIRED" in errors:
                    errors.remove("QUESTION_REVIEW_REQUIRED")
    for name in ("QuestionDetail", "DraftQuestionDetail"):
        schemas[name]["properties"]["recognition"].update(
            deprecated=True,
            description="历史识题来源模型，归档期间A07省略此可选字段；数据库中的来源和历史质量记录仍保留。",
        )
    schemas["DraftQuestionUpdateRequest"]["properties"]["qualityReview"].update(
        deprecated=True,
        description="历史识题质量核对命令，当前归档。提交非空核对命令返回503 RECOGNITION_ARCHIVED。手工编辑草稿时省略此字段。",
    )
    spec.pop("x-implementation-notes", None)
    requirements = spec.get("x-implementation-prerequisites", [])
    spec["x-implementation-prerequisites"] = [
        "当前63项业务操作执行真实身份、对象权限、CSRF、状态、跨字段校验和事务规则；A62—A66已归档并返回不可用错误。" if item.startswith("A01—A68") else item
        for item in requirements
    ]
    operation_ids = [operation["operationId"] for methods in spec["paths"].values() for operation in methods.values()]
    retained = len(operation_ids)
    available = retained - len(ARCHIVED_IDS)
    last_id = max(operation_ids)
    spec["info"]["description"] = (
        f"2026-11-17契约：保留A01—{last_id}共{retained}个操作编号，其中{available}项当前可用，"
        "图片识题A62—A66共5项已归档并返回503 RECOGNITION_ARCHIVED。"
        "题库手工草稿和标准ZIP批量导入继续可用，班级与年级学情2项另行预留。"
    )
    spec["x-implementation-prerequisites"] = [item.replace("当前63项业务操作", f"当前{available}项业务操作") for item in spec.get("x-implementation-prerequisites", [])]
    spec["x-runtime-inventory"] = {
        "available": available,
        "archivedOperationIds": sorted(ARCHIVED_IDS),
        "archiveDocument": "question-recognition-archive.md",
    }
    if "/teacher/question-import-jobs" in spec["paths"]:
        from build_import_matching_contract import apply_import_matching
        apply_import_matching(spec)
    return spec


def main():
    path = Path(__file__).resolve().parents[1] / "openapi.json"
    spec = apply_archive(json.loads(path.read_text()))
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")
    print(f"Archived A62—A66; retained {spec['x-runtime-inventory']['available']} available operations and historical request models")


if __name__ == "__main__":
    main()
