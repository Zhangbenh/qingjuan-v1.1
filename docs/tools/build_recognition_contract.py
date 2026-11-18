"""Extend the current contract with incomplete drafts and direct image recognition."""

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
p = ROOT / "docs/openapi.json"
spec = json.loads(p.read_text())
s = spec["components"]["schemas"]


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def nullable(value):
    return {"anyOf": [value, {"type": "null"}]}


def obj(fields, required=None):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": fields,
        "required": list(fields) if required is None else required,
    }


label = {"type": "string", "minLength": 1, "maxLength": 100}
points = {
    "type": "array",
    "items": ref("UUID"),
    "minItems": 0,
    "maxItems": 20,
    "uniqueItems": True,
}
blocks = {"type": "array", "items": ref("ContentBlock"), "maxItems": 200}
s["DraftQuestionOption"] = obj(
    {
        "id": {
            "type": "string",
            "pattern": "^[A-Za-z0-9_-]+$",
            "minLength": 1,
            "maxLength": 16,
        },
        "content": blocks,
    },
    ["id"],
)
draft_fields = {
    "questionType": nullable(ref("QuestionType")),
    "subject": {"type": "string", "minLength": 1, "maxLength": 64},
    "stem": blocks,
    "options": {"type": "array", "items": ref("DraftQuestionOption"), "maxItems": 20},
    "blankCount": {"type": ["integer", "null"], "minimum": 0, "maximum": 999},
    "referenceAnswer": {
        "anyOf": [
            {"type": "string", "maxLength": 20000},
            {
                "type": "array",
                "items": {"type": "string", "maxLength": 20000},
                "maxItems": 999,
            },
            {"type": "null"},
        ]
    },
    "rubric": {"type": "string", "maxLength": 10000},
    "knowledgePointIds": points,
}
s["DraftQuestionWriteContent"] = obj(draft_fields, ["subject"])
s["DraftQuestionContent"] = obj(
    copy.deepcopy(draft_fields)
    | {
        "knowledgeGroups": ref("KnowledgeGroups"),
        "knowledgeTags": copy.deepcopy(
            s["QuestionSummary"]["properties"]["knowledgeTags"]
        ),
    }
)
s["DraftQuestionCreateRequest"] = obj(
    {
        "status": {"type": "string", "const": "draft"},
        "content": ref("DraftQuestionWriteContent"),
        "defaultScore": nullable(ref("PositiveScore")),
    },
    ["status", "content"],
)
s["ActiveQuestionCreateRequest"] = copy.deepcopy(s["QuestionCreateRequest"])
s["ActiveQuestionCreateRequest"]["properties"]["status"] = {
    "type": "string",
    "const": "active",
    "default": "active",
}
s["QuestionCreateCommand"] = {
    "oneOf": [ref("ActiveQuestionCreateRequest"), ref("DraftQuestionCreateRequest")]
}
s["DraftQuestionUpdateRequest"] = obj(
    {
        "content": ref("DraftQuestionWriteContent"),
        "defaultScore": nullable(ref("PositiveScore")),
        "expectedUpdatedAt": ref("Timestamp"),
    },
    ["content", "expectedUpdatedAt"],
)
s["QuestionSaveCommand"] = {
    "anyOf": [ref("QuestionUpdateRequest"), ref("DraftQuestionUpdateRequest")],
    "description": "服务器读取实际状态后选用校验；草稿可不完整，active仍须完整。客户端不得在更新中改变状态。",
}
actions = {
    "type": "array",
    "items": {
        "type": "string",
        "enum": ["read", "edit", "archive", "restore", "activate", "delete"],
    },
    "uniqueItems": True,
}
for name in ["QuestionSummary", "QuestionDetail"]:
    s[name]["properties"]["allowedActions"] = actions
s["QuestionSummary"]["properties"].update(
    questionType=nullable(ref("QuestionType")),
    defaultScore=nullable(ref("PositiveScore")),
    status={"type": "string", "enum": ["draft", "active", "archived"]},
    knowledgePointIds=points,
)
s["QuestionSummary"]["allOf"] = [
    {
        "if": {"properties": {"status": {"const": "draft"}}},
        "else": {
            "properties": {
                "questionType": ref("QuestionType"),
                "defaultScore": ref("PositiveScore"),
                "knowledgePointIds": {"minItems": 1},
            }
        },
    }
]
s["DraftQuestionDetail"] = copy.deepcopy(s["QuestionDetail"])
s["DraftQuestionDetail"]["properties"].update(
    content=ref("DraftQuestionContent"),
    defaultScore=nullable(ref("PositiveScore")),
    status={"type": "string", "const": "draft"},
)
s["QuestionReadDetail"] = {"oneOf": [ref("QuestionDetail"), ref("DraftQuestionDetail")]}
s["QuestionDeleteResult"] = obj(
    {"id": ref("UUID"), "deleted": {"type": "boolean", "const": True}}
)
s["KnowledgeSuggestion"] = obj(
    {
        "pointId": ref("UUID"),
        "name": label,
        "reason": {"type": "string"},
        "evidence": {"type": "string"},
        "evidenceSource": {
            "type": "string",
            "enum": ["printed_text", "visual_observation"],
        },
        "observationId": {"type": "string"},
        "evidenceId": {"type": "string"},
    },
    ["pointId", "name", "reason", "evidence"],
)
s["RecognitionVisualObservation"] = obj(
    {
        "id": {"type": "string", "minLength": 1, "maxLength": 64},
        "location": {
            "type": "string",
            "pattern": "^(stem|option:[A-Za-z0-9_-]{1,16})$",
        },
        "text": {"type": "string", "minLength": 1, "maxLength": 2000},
        "mediaIds": {
            "type": "array",
            "items": ref("UUID"),
            "minItems": 1,
            "maxItems": 4,
        },
    }
)
s["RecognitionKnowledgeDiagnostics"] = obj(
    {
        "candidateCount": {"type": "integer", "minimum": 0, "maximum": 20},
        "candidates": {
            "type": "array",
            "maxItems": 20,
            "items": obj(
                {
                    "pointId": ref("UUID"),
                    "name": label,
                    "lesson": label,
                }
            ),
        },
        "rawResult": nullable({}),
        "status": {
            "type": "string",
            "enum": ["completed", "no_candidates", "unavailable", "invalid_response"],
        },
        "rejected": {
            "type": "array",
            "maxItems": 20,
            "items": obj(
                {
                    "index": {"type": "integer", "minimum": 0, "maximum": 19},
                    "code": {"type": "string"},
                    "message": {"type": "string"},
                }
            ),
        },
        "anchors": {
            "type": "array",
            "maxItems": 60,
            "items": obj(
                {
                    "id": {"type": "string"},
                    "source": {
                        "type": "string",
                        "enum": ["printed_text", "visual_observation"],
                    },
                    "text": {"type": "string", "maxLength": 1000},
                    "observationId": {"type": "string"},
                },
                ["id", "source", "text"],
            ),
        },
    }
)
s["RecognitionKnowledgeDiagnostics"]["required"].remove("anchors")

result = obj(
    {
        "content": ref("DraftQuestionWriteContent"),
        "defaultScore": nullable(ref("PositiveScore")),
    }
)
s["RecognizedQuestionResult"] = result
s["RecognitionQualityResolution"] = obj({
    "actorId":ref("UUID"),"at":ref("Timestamp"),"note":{"type":"string","maxLength":1000},
    "kind":{"type":"string","enum":["teacher_verified"]},"contentHash":{"type":"string"},
})
s["RecognitionQualityIssue"] = obj({
    "id":ref("UUID"),"code":{"type":"string"},"field":{"type":"string","maxLength":250},
    "location":{"type":"string"},"message":{"type":"string","maxLength":1500},
    "severity":{"type":"string","enum":["blocking","warning"]},"requiresEdit":{"type":"boolean"},
    "state":{"type":"string","enum":["open","resolved","acknowledged"]},
    "source":{"type":"string","enum":["rule","model","system"]},
    "regionIds":{"type":"array","items":{"type":"string"},"maxItems":8},
    "resolution":nullable(ref("RecognitionQualityResolution")),
},["id","code","field","location","message","severity","requiresEdit","state","source","regionIds"])
s["RecognitionQualityRegion"] = obj({
    "id":{"type":"string"},"label":{"type":"string"},"location":{"type":"string"},
    "kind":{"type":"string","enum":["image","text","candidate"]},
    "field":{"type":"string"},"blockIndex":{"type":"integer","minimum":0,"maximum":199},
    "bbox":{"type":"array","items":{"type":"number","minimum":0,"maximum":1},"minItems":4,"maxItems":4},
    "mediaIds":{"type":"array","items":ref("UUID"),"maxItems":4},
},["id","label","location","kind"])
s["RecognitionQualityAttempt"] = obj({
    "attempt":{"type":"integer","minimum":0,"maximum":2},"stage":{"type":"string","enum":["review","repair"]},
    "outcome":{"type":"string","enum":["passed","issues","invalid","unavailable"]},
    "changes":{"type":"array","items":{"type":"string"},"maxItems":20},"message":{"type":"string","maxLength":1500},
},["attempt","stage","outcome"])
s["RecognitionQuality"] = obj({
    "version":{"type":"integer","const":1},"revision":ref("UUID"),
    "status":{"type":"string","enum":["pending","needs_review","checked"]},
    "contentHash":{"type":"string","pattern":"^[0-9a-f]{64}$"},
    "reviewedContentHash":nullable({"type":"string","pattern":"^[0-9a-f]{64}$"}),
    "issues":{"type":"array","items":ref("RecognitionQualityIssue"),"maxItems":60},
    "regions":{"type":"array","items":ref("RecognitionQualityRegion"),"maxItems":60},
    "attempts":{"type":"array","items":ref("RecognitionQualityAttempt"),"maxItems":6},
    "reviewedAt":nullable(ref("Timestamp")),
    "sourceResolution":obj({"actorId":ref("UUID"),"at":ref("Timestamp"),"note":{"type":"string"},"contentHash":{"type":"string"}}),
},["version","revision","status","contentHash","reviewedContentHash","issues","regions","attempts","reviewedAt"])
s["RecognitionQualityReviewRequest"] = obj({
    "expectedRevision":ref("UUID"),"issueIds":{"type":"array","items":ref("UUID"),"maxItems":60,"uniqueItems":True},
    "confirmSource":{"type":"boolean"},"note":{"type":"string","maxLength":1000},
},["expectedRevision"])
s["DraftQuestionUpdateRequest"]["properties"]["qualityReview"] = nullable(ref("RecognitionQualityReviewRequest"))

item_fields = {
    "itemKey": label,
    "fileId": ref("UUID"),
    "fileName": {"type": "string", "minLength": 1, "maxLength": 255},
    "status": {
        "type": "string",
        "enum": ["pending", "running", "succeeded", "failed", "discarded"],
    },
    "questionId": nullable(ref("UUID")),
    "sourceUrl": {"type": "string"},
    "originalResult": nullable({"type": "object"}),
    "latestResult": nullable(ref("RecognizedQuestionResult")),
    "suggestions": {
        "type": "array",
        "items": ref("KnowledgeSuggestion"),
        "maxItems": 20,
    },
    "warnings": {"type": "array", "items": {"type": "string"}},
    "error": nullable({"type": "object"}),
    "answerSource": nullable(
        {"type": "string", "enum": ["extracted", "ai_suggested", "unknown"]}
    ),
    "basedOnUpdatedAt": nullable(ref("Timestamp")),
    "visualObservations": {
        "type": "array",
        "maxItems": 20,
        "items": ref("RecognitionVisualObservation"),
    },
    "knowledgeDiagnostics": nullable(ref("RecognitionKnowledgeDiagnostics")),
    "lastRecognitionResult": nullable({"type": "object"}),
    "quality": nullable(ref("RecognitionQuality")),
    "suggestedQuality": nullable(ref("RecognitionQuality")),
}
s["RecognitionItem"] = obj(item_fields, [k for k in item_fields if k not in {"quality","suggestedQuality"}])
s["QuestionRecognitionContext"] = obj(
    copy.deepcopy(item_fields) | {"jobId": ref("UUID")}, [k for k in item_fields if k not in {"quality","suggestedQuality"}] + ["jobId"]
)
for name in ["QuestionDetail", "DraftQuestionDetail"]:
    s[name]["properties"].update(
        recognition=ref("QuestionRecognitionContext"),
        confirmedBy=ref("UUID"),
        confirmedAt=ref("Timestamp"),
    )
job_status = {
    "type": "string",
    "enum": ["queued", "running", "completed", "partially_failed", "failed"],
}
summary = {
    "id": ref("UUID"),
    "requestId": ref("UUID"),
    "subject": {"type": "string", "minLength": 1, "maxLength": 64},
    "bookId": ref("UUID"),
    "status": job_status,
    **{
        key: {"type": "integer", "minimum": 0}
        for key in [
            "totalImages",
            "succeededImages",
            "failedImages",
            "discardedImages",
            "draftCount",
            "activeCount",
        ]
    },
    "createdAt": ref("Timestamp"),
    "updatedAt": ref("Timestamp"),
}
s["RecognitionJobSummary"] = obj(summary)
s["RecognitionServiceState"] = obj(
    {"configured": {"type": "boolean"}, "model": {"type": "string"}}
)
s["RecognitionJobDetail"] = obj(
    copy.deepcopy(summary)
    | {
        "runId": ref("UUID"),
        "runKind": {
            "type": "string",
            "enum": ["initial", "retry_failed", "recognize", "knowledge", "quality"],
        },
        "service": ref("RecognitionServiceState"),
        "items": {
            "type": "array",
            "items": ref("RecognitionItem"),
            "minItems": 1,
            "maxItems": 10,
        },
    }
)
s["RecognitionJobPage"] = obj(
    {
        "items": {"type": "array", "items": ref("RecognitionJobSummary")},
        "page": {"type": "integer", "minimum": 1},
        "pageSize": {"type": "integer", "minimum": 1, "maximum": 100},
        "total": {"type": "integer", "minimum": 0},
        "service": ref("RecognitionServiceState"),
    }
)
s["RecognitionUploadRequest"] = obj(
    {
        "requestId": ref("UUID"),
        "subject": {"type": "string", "minLength": 1, "maxLength": 64},
        "bookId": ref("UUID"),
        "files": {
            "type": "array",
            "minItems": 1,
            "maxItems": 10,
            "items": {"type": "string", "format": "binary"},
        },
    }
)
s["RecognitionRunRequest"] = obj(
    {
        "requestId": ref("UUID"),
        "mode": {"type": "string", "enum": ["retry_failed", "recognize", "knowledge", "quality"]},
        "itemKeys": {
            "type": ["array", "null"],
            "items": label,
            "minItems": 1,
            "maxItems": 10,
            "uniqueItems": True,
            "description": "省略时retry_failed选失败项，其他模式选全部非丢弃项；knowledge要求已有题目。",
        },
        "expectedUpdatedAt": ref("Timestamp"),
    },
    ["requestId", "mode", "expectedUpdatedAt"],
)


def body(name, mime="application/json"):
    return {"required": True, "content": {mime: {"schema": ref(name)}}}


def param(name, location="query", schema=None, required=False):
    return {
        "name": name,
        "in": location,
        "required": required,
        "schema": schema or ref("UUID"),
    }


def operation(code, title, output, *, status=200, request=None, parameters=None):
    write = request is not None or code == "A61"
    common = [400, 401, 403, 404, 409, 413, 415, 422, 429, 500, 503]
    item = {
        "operationId": code,
        "summary": title,
        "tags": ["图片识题"],
        "parameters": parameters or [],
        "responses": {
            str(v): {"$ref": f"#/components/responses/CommonError{v}"} for v in common
        },
    }
    if write:
        item["parameters"] = (
            copy.deepcopy(spec["paths"]["/teacher/media"]["post"]["parameters"])
            + item["parameters"]
        )
    item["responses"][str(status)] = {
        "description": "成功",
        "content": {"application/json": {"schema": ref(output)}},
    }
    item["x-error-codes"] = [
        "SESSION_REQUIRED",
        "SESSION_EXPIRED",
        "SESSION_REVOKED",
        "ACCOUNT_DISABLED",
        "FORBIDDEN",
        "RESOURCE_NOT_FOUND",
        "UPDATE_CONFLICT",
        "STATE_CONFLICT",
        "VALIDATION_ERROR",
        "DEPENDENCY_UNAVAILABLE",
        "INTERNAL_ERROR",
    ]
    if write:
        item["x-error-codes"] += ["CSRF_INVALID", "ORIGIN_NOT_ALLOWED"]
    if request:
        item["requestBody"] = request
    return item


paths = spec["paths"]
paths["/teacher/questions"]["post"]["requestBody"] = body("QuestionCreateCommand")
paths["/teacher/questions/{questionId}"]["put"]["requestBody"] = body(
    "QuestionSaveCommand"
)
for path, method in [
    ("/teacher/questions", "post"),
    ("/teacher/questions/{questionId}", "get"),
    ("/teacher/questions/{questionId}", "put"),
]:
    for response in paths[path][method]["responses"].values():
        if "content" in response and "application/json" in response["content"]:
            response["content"]["application/json"]["schema"] = ref(
                "QuestionReadDetail"
            )
for parameter in paths["/teacher/questions"]["get"]["parameters"]:
    if parameter.get("name") == "status":
        parameter["schema"] = {
            "type": "string",
            "enum": ["draft", "active", "archived", "all"],
            "default": "active",
        }
paths["/teacher/questions/{questionId}"]["delete"] = operation(
    "A61",
    "删除本人草稿",
    "QuestionDeleteResult",
    parameters=[
        param("questionId", "path", required=True),
        param("expectedUpdatedAt", schema=ref("Timestamp"), required=True),
    ],
)
create = operation(
    "A62",
    "上传题图创建识别任务",
    "RecognitionJobDetail",
    status=201,
    request=body("RecognitionUploadRequest", "multipart/form-data"),
)
create["responses"]["200"] = {
    "description": "相同请求编号及输入重放原任务",
    "content": {"application/json": {"schema": ref("RecognitionJobDetail")}},
}
create["x-error-codes"] += [
    "RATE_LIMITED",
    "INVALID_KNOWLEDGE_SELECTION",
    "RECOGNITION_NOT_CONFIGURED",
    "RECOGNITION_CONFLICT",
    "INVALID_IMAGE",
    "PAYLOAD_TOO_LARGE",
    "UNSUPPORTED_MEDIA_TYPE",
]
create["x-upload-limits"] = {
    "maxRequestBytes": 51 * 1024**2,
    "maxFileBytes": 10 * 1024**2,
    "maxTotalFileBytes": 50 * 1024**2,
    "maxFiles": 10,
    "maxPixels": 25000000,
}
paths["/teacher/question-recognitions"] = {
    "post": create,
    "get": operation(
        "A63",
        "查询本人图片识别任务",
        "RecognitionJobPage",
        parameters=[
            param("page", schema={"type": "integer", "minimum": 1, "default": 1}),
            param(
                "pageSize",
                schema={"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            ),
            param("status", schema=job_status),
            param("requestId"),
        ],
    ),
}
paths["/teacher/question-recognitions/{jobId}"] = {
    "get": operation(
        "A64",
        "读取识别进度与建议",
        "RecognitionJobDetail",
        parameters=[param("jobId", "path", required=True)],
    )
}
paths["/teacher/question-recognitions/{jobId}/runs"] = {
    "post": operation(
        "A65",
        "主动重试识别或知识点推荐",
        "RecognitionJobDetail",
        status=202,
        request=body("RecognitionRunRequest"),
        parameters=[param("jobId", "path", required=True)],
    )
}
paths["/teacher/question-recognitions/{jobId}/runs"]["post"]["x-error-codes"] += [
    "INVALID_JSON",
    "RECOGNITION_NOT_CONFIGURED",
    "RECOGNITION_CONFLICT",
]
files = operation(
    "A66",
    "鉴权读取识别原图",
    "RecognitionJobDetail",
    parameters=[
        param("jobId", "path", required=True),
        param("fileId", "path", required=True),
    ],
)
files["responses"]["200"] = {
    "description": "私有原始图片字节；private,no-store与nosniff",
    "content": {
        mime: {"schema": {"type": "string", "format": "binary"}}
        for mime in ["image/png", "image/jpeg", "image/webp"]
    },
}
paths["/teacher/question-recognitions/{jobId}/files/{fileId}"] = {"get": files}
for code, status, message in [
    ("RECOGNITION_NOT_CONFIGURED", 503, "图片识题服务尚未配置"),
    ("RECOGNITION_CONFLICT", 409, "识别请求编号已用于不同内容"),
    ("RECOGNITION_INVALID_RESULT", 422, "识别结果需人工处理"),
]:
    spec["x-error-catalog"][code] = {
        "httpStatus": status,
        "message": message,
        "clientAction": "保留原图和已保存草稿，核对配置或原任务后主动重试，不自动重复调用。",
    }
    enum = s["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
    if code not in enum:
        enum.append(code)
spec["info"]["description"] = (
    "2026-11-12契约：66个目标操作，图片识题直接生成draft；完整题面、旧试卷快照和A55保持严格。已实现范围见后端说明与实际验收。"
)
for path, method, codes in [
    ("/teacher/questions/{questionId}","put",["QUALITY_REVIEW_CONFLICT"]),
    ("/teacher/questions/{questionId}/status","patch",["QUESTION_REVIEW_REQUIRED"]),
]:
    operation = spec["paths"][path][method]
    operation.setdefault("x-error-codes",[])
    for code in codes:
        if code not in operation["x-error-codes"]: operation["x-error-codes"].append(code)
for code in ["QUESTION_REVIEW_REQUIRED","QUALITY_REVIEW_CONFLICT"]:
    enum = s["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
    if code not in enum: enum.append(code)
    spec["x-error-catalog"][code] = {"httpStatus":409,"message":"需要原图核对或质量版本已变化","clientAction":"保留输入，读取最新质量状态；修正问题并明确记录核对后再确认。"}

from archive_recognition_contract import apply_archive

apply_archive(spec)
p.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")
print("Updated drafts and A61—A66 recognition contract")
