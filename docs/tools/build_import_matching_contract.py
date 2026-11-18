"""Add V3 ZIP draft import with independently reviewed knowledge matching."""
from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def obj(fields, required=None):
    return {"type": "object", "additionalProperties": False, "properties": fields,
            "required": list(fields) if required is None else required}


def nullable(value):
    return {"anyOf": [value, {"type": "null"}]}


def apply_import_matching(spec):
    s = spec["components"]["schemas"]
    string = {"type": "string"}
    label = {"type": "string", "minLength": 1, "maxLength": 100}
    count = {"type": "integer", "minimum": 0}
    job_states = ["queued", "running", "completed", "partially_failed", "failed"]
    item_states = ["queued", "running", "matched", "failed", "discarded", "confirmed"]
    # V3 differs only by the absence of knowledgePointIds. Full five-type
    # validation, images and exact decimal score validation remain unchanged.
    def v3_refs(value):
        if isinstance(value, dict):
            return {k: ("#/components/schemas/Matching" + v.split("/")[-1][len("Import"):]
                        if k == "$ref" and v.split("/")[-1] in names else v3_refs(v))
                    for k, v in value.items()}
        if isinstance(value, list):
            return [v3_refs(v) for v in value]
        return value
    names = {"ImportQuestionWriteContent", "ImportQuestionCreateRequest", "ImportPackageQuestion"}
    names.update("Import" + t + "QuestionWriteContent" for t in ["Single", "Multiple", "Judge", "Blank", "Essay"])
    for name in names:
        if name not in s:
            # Current contracts already keep the V3 models after retiring V2.
            assert "Matching" + name[len("Import"):] in s
            continue
        schema = v3_refs(copy.deepcopy(s[name]))
        if "properties" in schema and "knowledgePointIds" in schema["properties"]:
            schema["properties"].pop("knowledgePointIds")
            schema["required"].remove("knowledgePointIds")
        if name.endswith("QuestionCreateRequest"):
            schema["description"] = "题面、答案及分值完整；不接受status或knowledgePointIds，服务器创建普通draft。"
        s["Matching" + name[len("Import"):]] = schema
    s["QuestionMatchingImportPackage"] = obj({
        "version": {"type": "integer", "const": 3}, "packageId": ref("UUID"),
        "questions": {"type": "array", "minItems": 1, "maxItems": 100, "items": ref("MatchingPackageQuestion")},
    })
    s["QuestionImportMatchingError"] = obj({"code": label, "message": {"type": "string", "minLength": 1, "maxLength": 2000}})
    s["QuestionImportMatchingSuggestion"] = obj({
        "knowledgePointId": ref("UUID"), "path": {"type": "array", "items": string},
        "reason": string, "evidence": string,
    })
    s["QuestionImportMatchingBook"] = obj({
        "id": ref("UUID"), "name": string, "subject": string,
        "gradeLevel": {"type": "integer", "minimum": 1, "maximum": 12}, "volume": string,
    })
    s["QuestionImportJobSummary"] = obj({
        "id": ref("UUID"), "packageId": ref("UUID"), "bookId": ref("UUID"),
        "book": ref("QuestionImportMatchingBook"), "status": {"type": "string", "enum": job_states},
        "runId": ref("UUID"), "runKind": {"type": "string", "enum": ["initial", "retry_failed", "rematch"]},
        **{name: count for name in ["questionCount", "mediaCount", "matchedCount", "failedCount", "draftCount", "activeCount", "discardedCount"]},
        "createdAt": ref("Timestamp"), "updatedAt": ref("Timestamp"),
        "error": nullable(ref("QuestionImportMatchingError")), "matchingAvailable": {"type": "boolean"},
    })
    s["QuestionImportJobSummary"]["properties"]["matchedCount"] = {**count, "description": "AI已正常处理的题数，包含返回疑点且无可靠建议的结果；教师确认后仍保留此事实。"}
    s["QuestionImportJobSummary"]["properties"]["failedCount"] = {**count, "description": "当前匹配运行失败项；教师手动确认不抹除AI失败事实。"}
    s["QuestionImportMatchingItem"] = obj({
        "id": ref("UUID"), "importKey": label, "sourceNumber": nullable(label),
        "questionId": nullable(ref("UUID")),
        "questionStatus": {"type": ["string", "null"], "enum": ["draft", "active", "archived", None]},
        "status": {"type": "string", "enum": item_states}, "runId": ref("UUID"),
        "basedOnUpdatedAt": nullable(ref("Timestamp")),
        "suggestions": {"type": "array", "maxItems": 20, "items": ref("QuestionImportMatchingSuggestion")},
        "warnings": {"type": "array", "items": string}, "error": nullable(ref("QuestionImportMatchingError")),
        "usage": {"type": "object", "additionalProperties": True, "description": "顶层为当前轮已知用量；runs按runId保存最多101轮去重账本，totalCallCount/totalKnownTokens/hasUncertainUsage聚合历史，未知计费不伪造为0。"}, "attemptCount": count,
    })
    s["QuestionImportJobDetail"] = copy.deepcopy(s["QuestionImportJobSummary"])
    s["QuestionImportJobDetail"]["properties"].update({
        "items": {"type": "array", "minItems": 1, "maxItems": 100, "items": ref("QuestionImportMatchingItem")},
        "model": string, "promptVersion": string,
    })
    s["QuestionImportJobDetail"]["required"] += ["items", "model", "promptVersion"]
    s["QuestionImportMatchingContext"] = obj({
        "jobId": ref("UUID"), "importKey": label, "sourceNumber": nullable(label),
        "bookId": ref("UUID"), "runId": ref("UUID"), "basedOnUpdatedAt": nullable(ref("Timestamp")),
        "status": {"type": "string", "enum": item_states},
        "suggestions": {"type": "array", "maxItems": 20, "items": ref("QuestionImportMatchingSuggestion")},
        "warnings": {"type": "array", "items": string}, "error": nullable(ref("QuestionImportMatchingError")),
        "stale": {"type": "boolean"}, "matchingAvailable": {"type": "boolean"},
    })
    for name in ["QuestionDetail", "DraftQuestionDetail"]:
        s[name]["properties"]["importMatching"] = ref("QuestionImportMatchingContext")
    s["QuestionKnowledgeMatchingReview"] = obj({"runId": ref("UUID"), "basedOnUpdatedAt": ref("Timestamp")})
    s["DraftQuestionUpdateRequest"]["properties"]["knowledgeMatchingReview"] = ref("QuestionKnowledgeMatchingReview")
    s["QuestionImportJobCreated"] = obj({"job": ref("QuestionImportJobDetail"), "replayed": {"type": "boolean"}, "createdQuestionCount": count, "createdMediaCount": count})
    s["QuestionImportJobCreated"]["allOf"] = [{"if": {"properties": {"replayed": {"const": True}}}, "then": {"properties": {"createdQuestionCount": {"const": 0}, "createdMediaCount": {"const": 0}}}}]
    s["QuestionImportJobRunResult"] = obj({"job": ref("QuestionImportJobDetail"), "replayed": {"type": "boolean"}, "acceptedRunId": ref("UUID")})
    s["QuestionImportJobPage"] = obj({
        "items": {"type": "array", "maxItems": 100, "items": ref("QuestionImportJobSummary")},
        "page": {"type": "integer", "minimum": 1}, "pageSize": {"type": "integer", "minimum": 1, "maximum": 100}, "total": count,
    })
    s["QuestionImportJobUploadRequest"] = obj({"file": {"type": "string", "format": "binary"}, "bookId": ref("UUID")})
    s["QuestionImportJobRunRequest"] = obj({
        "requestId": ref("UUID"), "action": {"type": "string", "enum": ["retry_failed", "rematch"]},
        "importKeys": {"type": "array", "minItems": 0, "maxItems": 100, "uniqueItems": True, "items": label, "default": [], "description": "省略或空数组表示全部当前可处理项；显式选中的题必须全部符合条件。"},
    }, ["requestId", "action"])
    errors = {
        "MATCHING_REVIEW_CONFLICT": (409, "知识点建议或题目基线已变化", "保留输入，重新读取批次及题目；不更新令牌自动重试。"),
        "MATCHING_RUN_CONFLICT": (409, "同一匹配请求编号已用于其他操作", "核对原动作和题号；独立的新操作使用新requestId。"),
        "MATCHING_RUN_LIMIT": (409, "批次主动匹配次数达到100次上限", "保留现有草稿和建议，改为手工选择知识点。"),
        "MATCHING_NOT_CONFIGURED": (503, "AI知识点匹配服务尚未配置", "仍可查看和手工完成草稿；由本机配置后主动重试。"),
    }
    for old in ["IMPORT_MATCHING_CONFLICT", "IMPORT_BOOK_MISMATCH"]:
        spec["x-error-catalog"].pop(old, None)
        error_values = s["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
        if old in error_values:
            error_values.remove(old)
        for methods in spec["paths"].values():
            for op in methods.values():
                if old in op.get("x-error-codes", []):
                    op["x-error-codes"].remove(old)
    for code, (status, message, action) in errors.items():
        spec["x-error-catalog"][code] = {"httpStatus": status, "message": message, "clientAction": action}
        enum = s["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
        if code not in enum:
            enum.append(code)
    get_base = spec["paths"]["/teacher/questions"]["get"]
    post_base = spec["paths"]["/teacher/questions/import"]["post"]
    get_codes = ["SESSION_REQUIRED", "SESSION_EXPIRED", "SESSION_REVOKED", "ACCOUNT_DISABLED", "FORBIDDEN", "RESOURCE_NOT_FOUND", "VALIDATION_ERROR", "DEPENDENCY_UNAVAILABLE", "INTERNAL_ERROR"]
    write_codes = list(dict.fromkeys(post_base["x-error-codes"] + ["RESOURCE_NOT_FOUND", "STATE_CONFLICT", "MATCHING_REVIEW_CONFLICT", "MATCHING_RUN_CONFLICT", "MATCHING_RUN_LIMIT", "MATCHING_NOT_CONFIGURED", "INVALID_KNOWLEDGE_SELECTION"]))
    def operation(code, summary, response, write=False, path=False, body=None, upload=False, create=False):
        codes = write_codes if write else get_codes
        op = {"operationId": code, "summary": summary, "tags": ["题库知识点匹配"], "security": [{"cookieAuth": []}],
              "parameters": copy.deepcopy(post_base["parameters"] if write else []), "x-error-codes": codes,
              "responses": {str(spec["x-error-catalog"][key]["httpStatus"]): {"$ref": "#/components/responses/CommonError" + str(spec["x-error-catalog"][key]["httpStatus"])} for key in codes}}
        if path:
            op["parameters"].append({"name": "jobId", "in": "path", "required": True, "schema": ref("UUID")})
        for status in [200, 202] if write else [200]:
            op["responses"][str(status)] = {"description": "新建批次或运行已接受" if status == 202 else "读取成功或原请求重放", "headers": copy.deepcopy(get_base["responses"]["200"]["headers"]), "content": {"application/json": {"schema": ref(response)}}}
        if body:
            op["requestBody"] = {"required": True, "content": {"multipart/form-data" if upload else "application/json": {"schema": ref(body)}}}
        return op
    create = operation("A69", "上传V3 ZIP并保存草稿、启动知识点匹配", "QuestionImportJobCreated", write=True, body="QuestionImportJobUploadRequest", upload=True)
    create["description"] = "仅file与bookId。先全量校验完整题面，再同事务保存全部普通草稿、媒体及批次映射。AI只更新建议，教师采用后A09保存，A10逐题确认。服务器固定册书，按教师/packageId幂等；原包原册书重放不新建题、不重启AI。内容、册书或既有历史回执占用同批次编号时返回409。V2包返回422 INVALID_IMPORT_PACKAGE。模型未配置仍保存草稿并明确不可匹配。未知写结果使用原包和原册书核对重试。"
    create["x-upload-limits"] = copy.deepcopy(post_base["x-upload-limits"])
    create["x-upload-limits"]["allowedFields"] = ["file", "bookId"]
    listing = operation("A70", "查询本人ZIP知识点匹配批次", "QuestionImportJobPage")
    listing["parameters"] = copy.deepcopy(get_base["parameters"][:2]) + [
        {"name": "bookId", "in": "query", "required": False, "schema": ref("UUID")},
        {"name": "status", "in": "query", "required": False, "schema": {"type": "string", "enum": job_states}},
    ]
    listing["description"] = "本人批次，按创建时间倒序和编号稳定排序；仅范围内筛选、分页。匹配进度与当前草稿/可用/丢弃数量分别返回。"
    detail = operation("A71", "读取匹配批次、逐题建议及疑点", "QuestionImportJobDetail", path=True)
    detail["description"] = "只读本人批次，返回原题号到题库编号映射及独立AI建议；不返回其他教师任务、密钥或原始供应商请求。"
    run = operation("A72", "主动重试失败项或重新匹配", "QuestionImportJobRunResult", write=True, path=True, body="QuestionImportJobRunRequest")
    run["description"] = "requestId在批次内稳定重放，同编号变参数409；acceptedRunId始终返回该请求最初登记的运行编号，job是当前批次状态。每批最多100次主动新运行。仅未确认、未丢弃草稿可执行；运行忙时409。原题号不变，不重新建题，不覆盖教师正文或已选知识点。runId及题目更新时间隔离迟到响应。未配置AI返回503，未知计费结果不自动重发。"
    # A69 saves drafts even without an AI key; only A72 rejects missing configuration.
    create["x-error-codes"] = [code for code in create["x-error-codes"] if code not in {"IMPORT_VERSION_CONVERSION_REQUIRED", "STATE_CONFLICT", "MATCHING_REVIEW_CONFLICT", "MATCHING_RUN_CONFLICT", "MATCHING_RUN_LIMIT", "MATCHING_NOT_CONFIGURED"}]
    run["x-error-codes"] = [code for code in run["x-error-codes"] if code not in {"INVALID_IMPORT_PACKAGE", "IMPORT_PACKAGE_CONFLICT", "IMPORT_VERSION_CONVERSION_REQUIRED", "MATCHING_REVIEW_CONFLICT"}]
    spec["paths"]["/teacher/question-import-jobs"] = {"post": create, "get": listing}
    spec["paths"]["/teacher/question-import-jobs/{jobId}"] = {"get": detail}
    spec["paths"]["/teacher/question-import-jobs/{jobId}/runs"] = {"post": run}
    for path, method in [("/teacher/questions/{questionId}", "put"), ("/teacher/questions/{questionId}/status", "patch")]:
        op = spec["paths"][path][method]
        extra_codes = ["MATCHING_REVIEW_CONFLICT", "INVALID_KNOWLEDGE_SELECTION"] if method == "put" else ["INVALID_QUESTION", "STATE_CONFLICT", "INVALID_KNOWLEDGE_SELECTION"]
        if method == "patch" and "MATCHING_REVIEW_CONFLICT" in op["x-error-codes"]:
            op["x-error-codes"].remove("MATCHING_REVIEW_CONFLICT")
        for code in extra_codes:
            if code not in op["x-error-codes"]:
                op["x-error-codes"].append(code)
            status = str(spec["x-error-catalog"][code]["httpStatus"])
            op["responses"][status] = {"$ref": "#/components/responses/CommonError" + status}
    return spec


def write_schema(spec):
    definitions = {}
    def local(value):
        if isinstance(value, dict):
            if "$ref" in value:
                name = value["$ref"].split("/")[-1]
                if name not in definitions:
                    definitions[name] = {}
                    definitions[name] = local(spec["components"]["schemas"][name])
                return {"$ref": "#/$defs/" + name}
            return {k: local(v) for k, v in value.items() if k != "discriminator"}
        if isinstance(value, list):
            return [local(v) for v in value]
        return value
    result = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "https://qingjuan.invalid/schemas/question-import-v3.schema.json", "title": "青卷V3 ZIP知识点待匹配导入包", **local(spec["components"]["schemas"]["QuestionMatchingImportPackage"]), "$defs": definitions}
    (ROOT / "docs/question-import-v3.schema.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


def main():
    path = ROOT / "docs/openapi.json"
    spec = apply_import_matching(json.loads(path.read_text()))
    from archive_recognition_contract import apply_archive
    apply_archive(spec)
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")
    write_schema(spec)
    print("Updated A69—A72, V3 schema and matching contexts; image recognition remains archived")


if __name__ == "__main__":
    main()
