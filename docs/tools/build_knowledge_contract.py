"""Add the four directory operations and separate knowledge read/write contracts."""

from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
path = ROOT / "docs/openapi.json"
spec = json.loads(path.read_text())
schemas = spec["components"]["schemas"]


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def obj(properties, required=None, **extra):
    return dict(
        type="object",
        additionalProperties=False,
        properties=properties,
        required=list(properties) if required is None else required,
        **extra,
    )


def array(items, **extra):
    return dict(type="array", items=items, **extra)


point_ids = array(
    ref("UUID"),
    minItems=1,
    maxItems=20,
    uniqueItems=True,
    description="仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。",
)
atomic_name = {
    "type": "string",
    "minLength": 1,
    "maxLength": 50,
    "pattern": r"^[^\s/\\]+$",
}
tags = array(
    atomic_name,
    uniqueItems=True,
    readOnly=True,
    description="服务器按四层生成的独立名称列表；同名仅兼容显示去重，不用于保存、筛选或统计。无空白，不拼接路径，不设旧的20标签总数上限。",
)
scope = {
    "type": "string",
    "enum": ["textbook", "textbook_extension", "project_extension"],
}
source_ref = obj(
    {
        "title": {"type": "string", "minLength": 1, "maxLength": 200},
        "url": {
            "type": "string",
            "minLength": 1,
            "maxLength": 2000,
            "pattern": r"^https?://[^\s]+$",
        },
        "location": {"type": "string", "maxLength": 200},
    }
)
schemas["KnowledgeSourceRef"] = source_ref
base_node = {
    "id": ref("UUID"),
    "nodeType": {"type": "string", "enum": ["book", "unit", "lesson", "point"]},
    "parentId": {"anyOf": [ref("UUID"), {"type": "null"}]},
    "name": atomic_name,
    "sortOrder": {"type": "integer", "minimum": 1, "maximum": 2147483647},
    "status": {"type": "string", "enum": ["active", "inactive"]},
    "effectiveActive": {"type": "boolean", "description": "自身和全部祖先均启用。"},
    "selectable": {
        "type": "boolean",
        "description": "第四级且整条链启用，才允许新增选择。",
    },
    "createdAt": ref("Timestamp"),
    "updatedAt": ref("Timestamp"),
}
book_identity = {
    "subject": {"type": "string", "minLength": 1, "maxLength": 50},
    "publisher": {"type": "string", "minLength": 1, "maxLength": 100},
    "edition": {"type": "string", "minLength": 1, "maxLength": 100},
    "gradeLevel": {"type": "integer", "minimum": 1, "maximum": 12},
    "volume": {"type": "string", "enum": ["上册", "下册", "全一册"]},
}
point_fields = {
    "contentScope": scope,
    "description": {"type": "string", "minLength": 1, "maxLength": 2000},
    "boundary": {"type": ["string", "null"], "maxLength": 2000},
    "sourceRefs": array(ref("KnowledgeSourceRef"), maxItems=20),
}
for kind in ("book", "unit", "lesson", "point"):
    fields = copy.deepcopy(base_node)
    fields["nodeType"] = {"type": "string", "const": kind}
    fields["parentId"] = {"type": "null"} if kind == "book" else ref("UUID")
    fields.update(
        copy.deepcopy(
            book_identity if kind == "book" else point_fields if kind == "point" else {}
        )
    )
    schemas["Knowledge" + kind.title() + "Node"] = obj(fields)
schemas["KnowledgeNode"] = {
    "oneOf": [
        ref("Knowledge" + kind.title() + "Node")
        for kind in ("book", "unit", "lesson", "point")
    ]
}
schemas["KnowledgePermissions"] = obj({"canManage": {"type": "boolean"}})
schemas["KnowledgeNodeList"] = obj(
    {
        "items": array(ref("KnowledgeNode")),
        "permissions": ref("KnowledgePermissions"),
    }
)
schemas["KnowledgeQuestionCounts"] = obj(
    {key: {"type": "integer", "minimum": 0} for key in ("active", "archived", "total")},
    description="题库题目按编号去重；total等于active与archived之和，不含卷内历史副本。",
)
schemas["KnowledgeNodeUsage"] = obj(
    {
        "nodeId": ref("UUID"),
        "nodeUpdatedAt": ref("Timestamp"),
        "asOf": ref("Timestamp"),
        "coveredPointCount": {
            "type": "integer",
            "minimum": 0,
            "description": "本点自身或该节点的全部后代具体点，含停用。",
        },
        "selectablePointCount": {
            "type": "integer",
            "minimum": 0,
            "description": "覆盖点中自身及全部祖先启用的数量。",
        },
        "myQuestions": ref("KnowledgeQuestionCounts"),
        "catalogQuestions": {
            "anyOf": [ref("KnowledgeQuestionCounts"), {"type": "null"}],
            "description": "仅维护教师返回全库汇总；普通教师固定null。不返回其他教师题目编号或内容。",
        },
    },
    description="所有字段来自同一读取快照。asOf是查看时统计，不是冻结关联数量的令牌；nodeUpdatedAt仅用于目录编辑并发保护。",
)
schemas["KnowledgeGroups"] = obj(
    {
        plural: array(ref("Knowledge" + kind.title() + "Node"), uniqueItems=True)
        for kind, plural in (
            ("book", "books"),
            ("unit", "units"),
            ("lesson", "lessons"),
            ("point", "points"),
        )
    }
)
mutable = dict(
    name=atomic_name,
    sortOrder={"type": "integer", "minimum": 1, "maximum": 2147483647, "default": 1},
    status={"type": "string", "enum": ["active", "inactive"], "default": "active"},
    **point_fields,
)
schemas["KnowledgeNodeCreateRequest"] = obj(
    dict(
        nodeType=base_node["nodeType"],
        parentId=base_node["parentId"],
        **mutable,
        **book_identity,
    ),
    ["nodeType", "parentId", "name"],
)
schemas["KnowledgeNodeCreateRequest"]["description"] = (
    "册书必须提供全部身份字段；非册书禁止身份字段。具体点必须提供contentScope和description，其余层禁止具体点字段。教师和编号由服务器确定。"
)
schemas["KnowledgeNodePatchRequest"] = obj(
    dict(**mutable, expectedUpdatedAt=ref("Timestamp")), ["name", "expectedUpdatedAt"]
)
schemas["KnowledgeNodePatchRequest"]["description"] = (
    "完整保存可变字段；点必须带contentScope和description。身份、类型、上级不可修改。停用不释放名称，目录不提供删除。"
)

# Optional typed fields may be explicitly null. Conditional rules still require
# the identity of a book and the substantive fields of a point.
create = schemas["KnowledgeNodeCreateRequest"]
for key in [*book_identity, *point_fields]:
    create["properties"][key] = {
        "anyOf": [copy.deepcopy(create["properties"][key]), {"type": "null"}]
    }
for key, definition in point_fields.items():
    schemas["KnowledgeNodePatchRequest"]["properties"][key] = {
        "anyOf": [copy.deepcopy(definition), {"type": "null"}]
    }
create["allOf"] = [
    {
        "if": {"properties": {"nodeType": {"const": "book"}}, "required": ["nodeType"]},
        "then": {
            "required": list(book_identity),
            "properties": {"parentId": {"type": "null"}, **book_identity},
        },
        "else": {
            "properties": {
                "parentId": ref("UUID"),
                **{key: {"type": "null"} for key in book_identity},
            }
        },
    },
    {
        "if": {
            "properties": {"nodeType": {"const": "point"}},
            "required": ["nodeType"],
        },
        "then": {
            "required": ["contentScope", "description"],
            "properties": {
                "contentScope": scope,
                "description": point_fields["description"],
            },
        },
        "else": {"properties": {key: {"type": "null"} for key in point_fields}},
    },
]

# Keep existing question-type constraints; split writable inputs from the server
# projections so a client cannot submit forged ancestor names or frozen metadata.
types = ("Single", "Multiple", "Judge", "Blank", "Essay")
for prefix in types:
    old = copy.deepcopy(schemas[prefix + "QuestionContent"])
    for key in ("knowledgeTags", "knowledgeGroups", "knowledgePointIds"):
        old["properties"].pop(key, None)
    required = [key for key in old["required"] if not key.startswith("knowledge")]
    writable = copy.deepcopy(old)
    writable["properties"]["knowledgePointIds"] = copy.deepcopy(point_ids)
    writable["required"] = required + ["knowledgePointIds"]
    schemas[prefix + "QuestionWriteContent"] = writable
    paper_write = copy.deepcopy(writable)
    paper_write["properties"]["knowledgePointIds"]["minItems"] = 0
    paper_write["description"] = (
        "仅已有legacy卷内项可传空编号并保留自身旧快照；新增项或更换选择必须1—20点。只写本卷快照，不回写题库。"
    )
    schemas[prefix + "PaperQuestionWriteContent"] = paper_write
    readable = copy.deepcopy(writable)
    readable["properties"].update(
        knowledgeGroups={**ref("KnowledgeGroups"), "readOnly": True},
        knowledgeTags=copy.deepcopy(tags),
    )
    readable["required"] += ["knowledgeGroups", "knowledgeTags"]
    schemas[prefix + "QuestionContent"] = readable
    paper_read = copy.deepcopy(readable)
    paper_read["properties"]["knowledgePointIds"]["minItems"] = 0
    paper_read["properties"]["knowledgeTags"]["items"] = {
        "type": "string",
        "minLength": 1,
        "maxLength": 50,
    }
    paper_read["properties"]["knowledgeTags"]["description"] = (
        "冻结快照标签；旧无编号快照允许保留原名称中的空白，前端只在显示时去空白，不改写历史数据。新目录名称严格无空白。"
    )
    schemas[prefix + "PaperQuestionContent"] = paper_read
for name, suffix in (
    ("QuestionWriteContent", "QuestionWriteContent"),
    ("PaperQuestionWriteContent", "PaperQuestionWriteContent"),
    ("PaperQuestionContent", "PaperQuestionContent"),
):
    schemas[name] = {
        "oneOf": [ref(prefix + suffix) for prefix in types],
        "discriminator": {"propertyName": "questionType"},
    }
for name in ("QuestionCreateRequest", "QuestionUpdateRequest"):
    schemas[name]["properties"]["content"] = ref("QuestionWriteContent")
for name in ("ExistingPaperItemInput", "NewPaperItemInput"):
    schemas[name]["properties"]["content"] = ref("PaperQuestionWriteContent")
schemas["PaperItem"]["properties"]["content"] = ref("PaperQuestionContent")
schemas["TeacherAnswer"]["properties"]["question"] = ref("PaperQuestionContent")
summary = schemas["QuestionSummary"]
summary["properties"].update(
    knowledgePointIds=copy.deepcopy(point_ids),
    knowledgeGroups={**ref("KnowledgeGroups"), "readOnly": True},
    knowledgeTags=copy.deepcopy(tags),
)
summary["required"] = list(
    dict.fromkeys(summary["required"] + ["knowledgePointIds", "knowledgeGroups"])
)

get = spec["paths"]["/teacher/questions"]["get"]
get["parameters"] = [
    item
    for item in get["parameters"]
    if item.get("name") not in {"knowledgeTag", "knowledgeNodeIds", "knowledgeMatch"}
]
get["parameters"] += [
    dict(
        name="knowledgeNodeIds",
        **{"in": "query"},
        required=False,
        schema={
            "type": "string",
            "description": "逗号分隔的最多100个目录UUID；可为任一层，按后代具体点匹配。重复编号按同一节点处理。",
        },
    ),
    dict(
        name="knowledgeMatch",
        **{"in": "query"},
        required=False,
        schema={"type": "string", "enum": ["any", "all"], "default": "any"},
    ),
]
get["description"] = (
    "仅当前教师题库；knowledgeNodeIds使用节点编号、含后代点，knowledgeMatch任一/全部按题目去重，名称不再作为分类过滤依据。keyword字面包含匹配题面或目录名称。默认active、每页20、最多100，按更新时间和编号稳定排序。"
)

catalog = {
    "INVALID_KNOWLEDGE_SELECTION": {
        "httpStatus": 422,
        "message": "知识点选择不符合要求",
        "clientAction": "重新选择1—20个同学科、整条链启用的具体知识点；原停用关联未改变可保留。",
    },
    "KNOWLEDGE_NODE_CONFLICT": {
        "httpStatus": 409,
        "message": "知识点目录名称或册书身份重复",
        "clientAction": "检查同父名称和册书身份；停用记录也占用名称。",
    },
    "IMPORT_VERSION_CONVERSION_REQUIRED": {
        "httpStatus": 422,
        "message": "版本1导入包需转换为版本3",
        "clientAction": "未登记的旧包按V3规范重新制包。已登记的V1原包可以核对回执。",
    },
}
spec["x-error-catalog"].update(catalog)
enum = schemas["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
enum[:] = list(dict.fromkeys(enum + list(catalog)))
for endpoint in (
    spec["paths"]["/teacher/questions"]["post"],
    spec["paths"]["/teacher/questions/{questionId}"]["put"],
    spec["paths"]["/teacher/papers"]["post"],
    spec["paths"]["/teacher/papers/{paperId}"]["put"],
):
    endpoint["x-error-codes"] = list(
        dict.fromkeys(endpoint["x-error-codes"] + ["INVALID_KNOWLEDGE_SELECTION"])
    )
    note = " 知识归属只接受knowledgePointIds；先锁对象并检查编辑令牌，再锁点及祖先校验。返回knowledgeGroups和独立knowledgeTags仅为只读展示。题库关联按差异更新；卷内只写冻结快照，不改题库。"
    if note not in endpoint["description"]:
        endpoint["description"] += note

base_responses = copy.deepcopy(
    spec["paths"]["/teacher/questions/{questionId}"]["get"]["responses"]
)
headers = copy.deepcopy(base_responses["200"]["headers"])
write_params = [
    {"$ref": "#/components/parameters/" + key}
    for key in ("CsrfHeader", "OriginHeader", "RefererHeader")
]
common_errors = [
    "SESSION_REQUIRED",
    "SESSION_EXPIRED",
    "SESSION_REVOKED",
    "ACCOUNT_DISABLED",
    "FORBIDDEN",
    "VALIDATION_ERROR",
    "RESOURCE_NOT_FOUND",
    "INTERNAL_ERROR",
    "DEPENDENCY_UNAVAILABLE",
]


def operation(code, summary, result, *, parameters=(), body=None, status="200"):
    responses = {
        str(number): {"$ref": f"#/components/responses/CommonError{number}"}
        for number in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    }
    responses[status] = {
        "description": "成功",
        "content": {"application/json": {"schema": ref(result)}},
        "headers": headers,
    }
    result = dict(
        operationId=code,
        summary=summary,
        tags=["知识点目录"],
        parameters=list(parameters),
        responses=responses,
        **{"x-error-codes": list(common_errors)},
    )
    if body:
        result["parameters"] += copy.deepcopy(write_params)
        result["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": ref(body)}},
        }
        result["x-error-codes"] += [
            "CSRF_INVALID",
            "ORIGIN_NOT_ALLOWED",
            "INVALID_JSON",
            "PAYLOAD_TOO_LARGE",
            "UNSUPPORTED_MEDIA_TYPE",
            "UPDATE_CONFLICT",
            "KNOWLEDGE_NODE_CONFLICT",
        ]
    return result


filters = []
for name, schema in (
    ("parentId", ref("UUID")),
    ("nodeType", base_node["nodeType"]),
    ("bookId", ref("UUID")),
    ("keyword", {"type": "string", "maxLength": 100, "default": ""}),
    (
        "status",
        {"type": "string", "enum": ["active", "inactive", "all"], "default": "all"},
    ),
):
    filters.append(dict(name=name, **{"in": "query"}, required=False, schema=schema))
node_id = dict(name="nodeId", **{"in": "path"}, required=True, schema=ref("UUID"))
spec["paths"]["/teacher/knowledge-nodes"] = {
    "get": operation("A56", "查询知识点目录", "KnowledgeNodeList", parameters=filters),
    "post": operation(
        "A58",
        "创建目录节点",
        "KnowledgeNode",
        body="KnowledgeNodeCreateRequest",
        status="201",
    ),
}
spec["paths"]["/teacher/knowledge-nodes/{nodeId}"] = {
    "get": operation("A57", "读取目录节点", "KnowledgeNode", parameters=[node_id]),
    "patch": operation(
        "A59",
        "保存目录可变信息",
        "KnowledgeNode",
        parameters=[node_id],
        body="KnowledgeNodePatchRequest",
    ),
}
spec["paths"]["/teacher/knowledge-nodes/{nodeId}/usage"] = {
    "get": operation(
        "A60", "读取目录节点使用情况", "KnowledgeNodeUsage", parameters=[node_id]
    ),
}
spec["paths"]["/teacher/knowledge-nodes/{nodeId}/usage"]["get"]["description"] = (
    "教师可读取本人关联题目统计。具体点包含自身，上层包含所有后代点，按题目编号去重并区分可用与归档；"
    "仅统计题库及正式知识关联，不统计历史卷内副本。目录维护者额外读取全库汇总，普通教师catalogQuestions为null。"
    "不扩大题目读取权限；同次返回采用同一读取快照，跨请求数量允许变化。未知节点404；不接受查询参数或请求体。"
)
for methods in (
    spec["paths"]["/teacher/knowledge-nodes"],
    spec["paths"]["/teacher/knowledge-nodes/{nodeId}"],
):
    for verb, endpoint in methods.items():
        endpoint["description"] = (
            "教师可读完整目录；创建和修改另要求配置的目录维护权限。名称无空白、同父唯一；编号、类型、上级和册书身份不可直接修改；目录只停用不删除。"
            + (
                "使用服务器原样expectedUpdatedAt防止并发覆盖。"
                if verb == "patch"
                else ""
            )
        )
spec["info"]["description"] = (
    "2026-11-12 API契约：60个目标操作，当前实际实现A01—A04、A06—A40、A55—A60共45项；"
    "其余待实现，另预留3个长期分析操作。知识点管理复用目录读写、权限和本人题库，"
    "A60提供按题去重的使用统计。任务时限基础已实现，学生计时和自动交卷仍属待实现契约。"
    "Schema验证不能替代权限和事务校验，实际测试结果见后端验收记录。"
)
# Keep release-level archive decisions when rerunning this historical schema increment.
if spec.get("x-runtime-inventory", {}).get("archivedOperationIds"):
    from archive_recognition_contract import apply_archive

    apply_archive(spec)
path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")
print("Updated knowledge entity operations and separate read/write contracts")
