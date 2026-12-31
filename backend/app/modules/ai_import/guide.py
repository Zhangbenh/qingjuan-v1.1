"""Chinese MCP guide. Examples are validated by the same question validators as submit."""

import json

GUIDE_URI = "qingjuan://guide/ai-import"
CONFIRM_RULE = "必须先把封批清单展示给用户，并得到用户在对话中明确同意后才能调用；不得自行确认"

POINT_ID = "11111111-1111-4111-8111-111111111111"
POINT_ID_B = "11111111-1111-4111-8111-111111111112"
MEDIA_ID = "22222222-2222-4222-8222-222222222222"

INSTRUCTIONS = (
    "青卷 AI 导题：用导题密钥把题目写入指定册书的草稿批次。"
    "完整流程、题型格式和限额见资源 qingjuan://guide/ai-import，提示 import_questions 返回同一份说明。"
    "硬规则：" + CONFIRM_RULE + "。"
    "封批后先把清单交给用户核对。"
    "封批后若改动或撤回题目，批次变为待重新封批，原清单失效，须重新封批并把新清单展示给用户。"
    "完全重复的题目不要换编号重交。"
    "相似题要报告给用户，由用户决定是否撤回。"
    "不要创建知识点，不要确认用户没有明确同意的批次。"
)


def _content(kind):
    content = {
        "questionType": kind,
        "subject": "科学",
        "stem": [{"type": "text", "text": "  保留题干原文与换行\n观察实验。  "}],
        "options": [],
        "blankCount": 0,
        "referenceAnswer": "",
        "rubric": "按实验条件与记录评分。",
        "knowledgePointIds": [POINT_ID, POINT_ID_B],
    }
    if kind in {"single", "multiple"}:
        content["options"] = [
            {"id": "A", "content": [{"type": "text", "text": "选项甲"}]},
            {"id": "B", "content": [{"type": "text", "text": "选项乙"}]},
        ]
    content["referenceAnswer"] = {
        "single": "A",
        "multiple": ["A", "B"],
        "judge": "true",
        "blank": [" 温度 ", "质量"],
        "essay": "  原样参考答案\n继续记录。  ",
    }[kind]
    if kind == "blank":
        content["blankCount"] = 2
    return content


GUIDE_EXAMPLES = {
    kind: _content(kind) for kind in ("single", "multiple", "judge", "blank", "essay")
}
GUIDE_IMAGE_STEM = [
    {"type": "text", "text": "观察下图。"},
    {"type": "image", "mediaId": MEDIA_ID, "alt": "实验装置示意图"},
]


def _example_block(kind):
    payload = {"defaultScore": 3.5, "content": GUIDE_EXAMPLES[kind]}
    return "```json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```"


GUIDE = f"""# 青卷 AI 导题说明

先读完本说明，再调用工具。题目写入草稿，不会直接变成可用题。

## 流程

1. `whoami`：确认密钥、绑定管理员和权限。
2. `list_books`：选定一册书，记下 `bookId` 和学科。
3. `list_knowledge_points`：只使用这一册书返回的知识点。
4. `check_duplicate`：提交前检查完全重复或相似题。
5. `upload_image`：有图时先上传，拿到 `mediaId`。一次一张。
6. `submit_question`：按题提交草稿。同一批次的 `bookId` 必须相同。
7. `get_batch`：核对本批题目、跳过的重复题和相似题提示。
8. `seal_batch`：`expectedImportKeys` 必须包含本批处理过的全部 `importKey`，包括跳过的重复题。
9. 把封批返回的清单展示给用户。
10. 只有用户在对话中明确同意后，才调用 `confirm_batch`。
11. 用 `get_batch` 或 `list_batches` 核对确认结果。

{CONFIRM_RULE}。

## 题目内容

`content` 必填：`questionType`、`subject`、`stem`、`options`、`blankCount`、`referenceAnswer`、`rubric`、`knowledgePointIds`。`explanation` 可省略，省略时按空字符串保存。不要提交未列出的字段。

- 学科只能是：语文、数学、英语、科学、生物、地理、物理、化学、信息科技，并且必须与批次册书的学科一致。
- `stem` 和选项内容是块列表。文字块：`{{"type":"text","text":"..."}}`。图片块：`{{"type":"image","mediaId":"<上传返回的编号>","alt":"..."}}`。`alt` 可省略。
- 每组块至少有一段非空文字或一张图片。
- 一题最多 4 张不同图片，题干和选项里的同一 `mediaId` 只算一张。
- 图片只接受 png、jpeg、webp，单张不超过 5 MiB。
- `defaultScore` 必须大于 0、不超过 999999.99，最多两位小数。
- 知识点 1 到 20 个，不能重复。

单选 `single`：至少 2 个选项，`blankCount` 为 0，`referenceAnswer` 是一个选项编号。

{_example_block("single")}

多选 `multiple`：至少 2 个选项，`blankCount` 为 0，`referenceAnswer` 是不重复的选项编号列表。

{_example_block("multiple")}

判断 `judge`：`options` 为空列表，`blankCount` 为 0，`referenceAnswer` 只能是 `"true"` 或 `"false"`。

{_example_block("judge")}

填空 `blank`：`options` 为空列表，`blankCount` 为 1 到 999，`referenceAnswer` 的条数必须等于空数。

{_example_block("blank")}

问答 `essay`：`options` 为空列表，`blankCount` 为 0，`referenceAnswer` 是参考答案文字。

{_example_block("essay")}

图片题干示例，先上传再引用返回的 `mediaId`：

```json
{json.dumps(GUIDE_IMAGE_STEM, ensure_ascii=False, indent=2)}
```

## 知识点

- 只能选 `list_knowledge_points` 返回的、属于本批册书的知识点。
- 选最具体、最贴合题目的知识点，可以多选。
- 不要新建知识点，也不要选其他册书或其他学科的点。

## 命名

- `clientBatchId`：1 到 64 字，只能用汉字、字母、数字、`-`、`_`。例如 `2026-12-31-五上第三单元-01`。
- `importKey`：1 到 64 字，只能用字母、数字、`-`、`_`。同一题保持稳定，例如来源题号 `q01`。
- `sourceNote`：写原题出处，最多 500 字。`batchSourceNote` 写整批来源。

## 幂等和重试

- 同一密钥、同一批次、同一 `importKey`、同一内容再次提交，返回原来的结果。
- 同一 `importKey` 但内容变了，会冲突。草稿仍可改时，用 `update_question`，并带上当前的 `expectedUpdatedAt`。
- 结果不清楚时，先 `get_question`，不要立刻换编号重交。

## 重复题和相似题

- 结果为 `duplicate` 或状态为 `skipped_duplicate` 时，这题没有写入草稿。不要换一个新的 `importKey` 再交同一题。
- 返回相似题提示时，把提示报告给用户，由用户决定保留还是撤回。用户要求撤回时，再调用 `withdraw_question`。

## 限额

- 同一密钥最多 3 个并发请求，每分钟最多 120 次。
- 图片一次只传一张，每分钟最多 20 次。
- 一个批次最多 100 道题。
- 单张图片不超过 5 MiB，类型为 png、jpeg、webp。

## 封批之后

封批后批次状态为已封批。如果修改、撤回题目，或在网页上单独确认、编辑、删除、归档本批题目，批次变为待重新封批（`needs_reseal`），原来的 `reviewToken` 失效。此时仍可继续改题，但不能确认入库，也不能加入新题。需要重新 `seal_batch`，成功后回到已封批并生成新清单，再把新清单展示给用户。用户再次明确同意后，才能确认。重新封批失败时保持待重新封批。

## 这把密钥不能做的事

不能查看学生、成绩或试卷，不能修改已经可用的题目，不能管理知识点、账号或删除图片。不要同时携带登录 Cookie。确认入库前必须得到用户在对话中的明确同意。
"""
