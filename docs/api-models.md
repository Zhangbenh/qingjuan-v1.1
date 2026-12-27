# API 字段模型 V1

日期：2026-11-17。由 [OpenAPI](openapi.json) 的字段定义整理；接口使用位置见 [接口参考](api-reference.md)。保留90个操作编号，当前85项可用，图片识题A62—A66共5项已归档。历史识题模型只供追溯，见[归档说明](question-recognition-archive.md)。

固定对象均拒绝未知字段。必填与可空分别判断：字段可以“必填且可空”。数组和嵌套对象沿引用展开；额外跨字段、权限与状态规则仍须后端执行。

JSON 数据使用 camelCase；数据库字段映射见 [数据库契约](database-contract.md)。版本属于整条逐题记录，师生共用；字段关系见 [API 契约 3.4 节](api-contract.md#34-逐题保存评分草稿和确认评分共用版本规则)。

## UUID

原生 UUID；接口接收后规范化，聊天中的 T001 等仅为示意。

类型：string。格式 `"uuid"`。

## Timestamp

UTC RFC 3339 时间，使用Z。updatedAt 作为令牌时保留服务器返回的完整微秒精度，禁止客户端重新生成。

类型：string。格式 `"date-time"`；格式规则 `"^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d{1,6})?Z$"`。

## Score

单题得分；先按十进制检查精度，再持久化，最多两位小数。

类型：number。最小 `0`；最大 `999999.99`；步长 `0.01`。

## PositiveScore

类型：number。大于 `0`；最大 `999999.99`；步长 `0.01`。

## TotalScore

汇总分值，不沿用单题 numeric(8,2) 的最大值限制。

类型：number。最小 `0`；步长 `0.01`。

## QuestionType

类型：string。取值 `["single","multiple","judge","blank","essay"]`。

## AnswerValue

依对应题型进一步校验：单选选项ID、多选集合、判断字符串true/false、逐空数组或简答文字。

类型：string 或 数组＜string＞。

## TextBlock

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `type` | string | 是 | 固定 `"text"` |
| `text` | string | 是 | 最短 `0`；最长 `50000` |

未知字段：拒绝。

## ImageBlock

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `type` | string | 是 | 固定 `"image"` |
| `mediaId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `alt` | string | 否 | 最短 `0`；最长 `300` |

未知字段：拒绝。

## ContentBlock

类型：[TextBlock](api-models.md#textblock) 或 [ImageBlock](api-models.md#imageblock)。

分支依据：`type`。

## ContentBlocks

类型：数组＜[ContentBlock](api-models.md#contentblock)＞。最少项 `1`；最多项 `200`。

## Option

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | string | 是 | 最短 `1`；最长 `16`；格式规则 `"^[A-Za-z0-9_-]+$"` |
| `content` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## SingleQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"single"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `1`；最长 `16` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；服务器按四层生成的独立名称列表；同名仅兼容显示去重，不用于保存、筛选或统计。无空白，不拼接路径，不设旧的20标签总数上限。 |
| `explanation` | string | 否 | 最短 `1`；最长 `10000`；可选解题解析。仅在非空时返回，不参与题目必填校验和内容哈希。 |

未知字段：拒绝。

## MultipleQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"multiple"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复 |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；服务器按四层生成的独立名称列表；同名仅兼容显示去重，不用于保存、筛选或统计。无空白，不拼接路径，不设旧的20标签总数上限。 |
| `explanation` | string | 否 | 最短 `1`；最长 `10000`；可选解题解析。仅在非空时返回，不参与题目必填校验和内容哈希。 |

未知字段：拒绝。

## JudgeQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"judge"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 取值 `["true","false"]` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；服务器按四层生成的独立名称列表；同名仅兼容显示去重，不用于保存、筛选或统计。无空白，不拼接路径，不设旧的20标签总数上限。 |
| `explanation` | string | 否 | 最短 `1`；最长 `10000`；可选解题解析。仅在非空时返回，不参与题目必填校验和内容哈希。 |

未知字段：拒绝。

## BlankQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"blank"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 最小 `1`；最大 `999` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `999` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；服务器按四层生成的独立名称列表；同名仅兼容显示去重，不用于保存、筛选或统计。无空白，不拼接路径，不设旧的20标签总数上限。 |
| `explanation` | string | 否 | 最短 `1`；最长 `10000`；可选解题解析。仅在非空时返回，不参与题目必填校验和内容哈希。 |

未知字段：拒绝。

## EssayQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"essay"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `0`；最长 `20000` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；服务器按四层生成的独立名称列表；同名仅兼容显示去重，不用于保存、筛选或统计。无空白，不拼接路径，不设旧的20标签总数上限。 |
| `explanation` | string | 否 | 最短 `1`；最长 `10000`；可选解题解析。仅在非空时返回，不参与题目必填校验和内容哈希。 |

未知字段：拒绝。

## QuestionContent

类型：[SingleQuestionContent](api-models.md#singlequestioncontent) 或 [MultipleQuestionContent](api-models.md#multiplequestioncontent) 或 [JudgeQuestionContent](api-models.md#judgequestioncontent) 或 [BlankQuestionContent](api-models.md#blankquestioncontent) 或 [EssayQuestionContent](api-models.md#essayquestioncontent)。

分支依据：`questionType`。

额外业务校验：

- 选项id唯一，选择题参考答案只能引用已有选项。
- 填空referenceAnswer长度必须等于blankCount。
- 所有blocks至少含非空文字或有效图片；不同图片合计最多4张。
- subject/name等去首尾空格后校验；答案正文和密码不做自动trim。

## UserPublic

仅当前登录用户本人的资料；不含密码摘要。教师currentClass为null，学生为当前有效班级或null。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `loginName` | string | 是 | 最短 `3`；最长 `64` |
| `role` | string | 是 | 取值 `["teacher","student"]` |
| `identityNumber` | string 或 null | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 固定 `"active"` |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `currentClass` | object 或 null | 是 | 见引用模型及业务规则 |
| `isAdmin` | boolean | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "role": {
          "const": "teacher"
        }
      },
      "required": [
        "role"
      ]
    },
    "then": {
      "properties": {
        "currentClass": {
          "type": "null"
        }
      }
    }
  }
]
```

内嵌字段 `currentClass`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9` |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |

## FieldError

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `field` | string | 是 | 最短 `1`；最长 `300` |
| `code` | string | 是 | 最短 `1`；最长 `80` |
| `message` | string | 是 | 最短 `1`；最长 `300` |
| `importKey` | string | 否 | 最短 `1`；最长 `100`；格式规则 `"^(?=.*\\S)[^\\u0000-\\u001F\\u007F]+$"` |

未知字段：拒绝。

## ErrorResponse

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `error` | object | 是 | 见引用模型及业务规则 |
| `traceId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

内嵌字段 `error`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `code` | string | 是 | 取值 `["INVALID_JSON","INVALID_CURSOR","INVALID_CREDENTIALS","SESSION_REQUIRED","SESSION_EXPIRED","SESSION_REVOKED","FORBIDDEN","CSRF_INVALID","ORIGIN_NOT_ALLOWED","ACCOUNT_DISABLED","RESOURCE_NOT_FOUND","METHOD_NOT_ALLOWED","VERSION_CONFLICT","UPDATE_CONFLICT","STATE_CONFLICT","PUBLISH_REQUEST_CONFLICT","DUPLICATE_LOGIN_NAME","DUPLICATE_IDENTITY_NUMBER","DUPLICATE_CLASS","MEMBERSHIP_CONFLICT","CLASS_HAS_ACTIVE_STUDENTS","PAPER_LOCKED","PAPER_REFERENCED","TASK_CLOSED","ALREADY_AUTHENTICATED","NOT_SUBMITTED","SCOPE_CONFLICT","FILE_TOO_LARGE","PAYLOAD_TOO_LARGE","UNSUPPORTED_MEDIA_TYPE","VALIDATION_ERROR","INVALID_QUESTION","INVALID_ANSWER","INVALID_IMAGE","INVALID_VERSION_SET","SCORE_OUT_OF_RANGE","CURRENT_PASSWORD_INVALID","RATE_LIMITED","INTERNAL_ERROR","DEPENDENCY_UNAVAILABLE","INVALID_IMPORT_PACKAGE","IMPORT_PACKAGE_CONFLICT","PUBLISH_WINDOW_EXPIRED","INVALID_KNOWLEDGE_SELECTION","KNOWLEDGE_NODE_CONFLICT","IMPORT_VERSION_CONVERSION_REQUIRED","RECOGNITION_NOT_CONFIGURED","RECOGNITION_CONFLICT","RECOGNITION_INVALID_RESULT","QUESTION_REVIEW_REQUIRED","QUALITY_REVIEW_CONFLICT","RECOGNITION_ARCHIVED","MATCHING_REVIEW_CONFLICT","MATCHING_RUN_CONFLICT","MATCHING_RUN_LIMIT","MATCHING_NOT_CONFIGURED","ROLLOVER_OUTSIDE_WINDOW","ROLLOVER_YEAR_MISMATCH"]` |
| `message` | string | 是 | 最短 `1`；最长 `500` |
| `fieldErrors` | 数组＜[FieldError](api-models.md#fielderror)＞ | 否 | 最少项 `0`；最多项 `100` |
| `currentVersion` | integer | 否 | 最小 `0` |
| `currentUpdatedAt` | [Timestamp](api-models.md#timestamp) | 否 | 见引用模型及业务规则 |
| `retryAfterSeconds` | integer | 否 | 最小 `1` |

## SessionInfo

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `authenticatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `lastSeenAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `idleExpiresAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `absoluteExpiresAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## AuthenticatedState

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `authenticated` | boolean | 是 | 固定 `true` |
| `user` | [UserPublic](api-models.md#userpublic) | 是 | 见引用模型及业务规则 |
| `session` | [SessionInfo](api-models.md#sessioninfo) | 是 | 见引用模型及业务规则 |
| `csrfToken` | string | 是 | 最短 `43`；最长 `43`；格式规则 `"^[A-Za-z0-9_-]{43}$"` |
| `serverTime` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## AnonymousState

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `authenticated` | boolean | 是 | 固定 `false` |
| `user` | null | 是 | 见引用模型及业务规则 |
| `session` | null | 是 | 见引用模型及业务规则 |
| `csrfToken` | string | 是 | 最短 `43`；最长 `43`；格式规则 `"^[A-Za-z0-9_-]{43}$"` |
| `serverTime` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## AuthState

类型：[AuthenticatedState](api-models.md#authenticatedstate) 或 [AnonymousState](api-models.md#anonymousstate)。

## LoggedOut

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `authenticated` | boolean | 是 | 固定 `false` |

未知字段：拒绝。

## PasswordChanged

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `authenticated` | boolean | 是 | 固定 `false` |
| `requiresLogin` | boolean | 是 | 固定 `true` |

未知字段：拒绝。

## LoginRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"` |
| `password` | string | 是 | 最短 `1`；最长 `128`；仅请求，不返回 |

未知字段：拒绝。

## ChangePasswordRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `currentPassword` | string | 是 | 最短 `1`；最长 `128`；仅请求，不返回 |
| `newPassword` | string | 是 | 最短 `15`；最长 `128`；仅请求，不返回 |

未知字段：拒绝。

## QuestionFaceOption

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | string | 是 | 最短 `1`；最长 `16`；格式规则 `"^[A-Za-z0-9_-]+$"` |
| `content` | 数组＜[ContentBlock](api-models.md#contentblock)＞ | 是 | 最多项 `8` |

未知字段：拒绝。

## QuestionFace

保留题干与选项原顺序。每题最多 2000 个正文字符、8 个选项及 4 个图片块。图片替代文字每块最多 120 字符。题干最多 12 个文字块，每个选项最多 4 个文字块。省略或裁短内容时 truncated 为 true。空草稿允许无题干与选项，未填写空数时 blankCount 为 null。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `stem` | 数组＜[ContentBlock](api-models.md#contentblock)＞ | 是 | 最多项 `16` |
| `options` | 数组＜[QuestionFaceOption](api-models.md#questionfaceoption)＞ | 是 | 最多项 `8` |
| `blankCount` | integer / null | 是 | 最小 `0`；最大 `999` |
| `truncated` | boolean | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionSummary

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `questionType` | [QuestionType](api-models.md#questiontype) 或 null | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `stemPreview` | string | 是 | 最短 `0`；最长 `240` |
| `face` | [QuestionFace](api-models.md#questionface) | 否 | 仅在 includeFace=true 时返回。 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；服务器按四层生成的独立名称列表；同名仅兼容显示去重，不用于保存、筛选或统计。无空白，不拼接路径，不设旧的20标签总数上限。 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) 或 null | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["draft","active","archived"]` |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 项目不可重复 |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `recentlyUsed` | [RecentlyUsedPaper](api-models.md#recentlyusedpaper) 或 null | 否 | 仅在 includeRecentlyUsed=true 时返回。没有最近用过记录时为 null。 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "status": {
          "const": "draft"
        }
      }
    },
    "else": {
      "properties": {
        "questionType": {
          "$ref": "#/components/schemas/QuestionType"
        },
        "defaultScore": {
          "$ref": "#/components/schemas/PositiveScore"
        },
        "knowledgePointIds": {
          "minItems": 1
        }
      }
    }
  }
]
```

## QuestionDetail

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `content` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["active","archived"]` |
| `createdBy` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 项目不可重复 |
| `recognition` | [QuestionRecognitionContext](api-models.md#questionrecognitioncontext) | 否 | 历史识题来源模型，归档期间A07省略此可选字段；数据库中的来源和历史质量记录仍保留。 |
| `confirmedBy` | [UUID](api-models.md#uuid) | 否 | 见引用模型及业务规则 |
| `confirmedAt` | [Timestamp](api-models.md#timestamp) | 否 | 见引用模型及业务规则 |
| `importMatching` | [QuestionImportMatchingContext](api-models.md#questionimportmatchingcontext) | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [QuestionWriteContent](api-models.md#questionwritecontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionUpdateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [QuestionWriteContent](api-models.md#questionwritecontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## QuestionStatusRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 取值 `["active","archived"]` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## QuestionCatalog

本人题库所有状态下已关联的具体知识点，供题库目录判断有题的分支。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `pointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 项目不可重复 |

未知字段：拒绝。

## QuestionPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[QuestionSummary](api-models.md#questionsummary)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `permissions` | object | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

内嵌字段 `permissions`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `canEdit` | boolean | 是 | 见引用模型及业务规则 |

## MediaUploadRequest

multipart/form-data；只接受一个file字段，不接受额外字段或重复file；总请求最多6291456字节，损坏表单返回422 VALIDATION_ERROR。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `file` | string | 是 | 格式 `"binary"`；静态PNG/JPEG/WebP原文件，非空且最多5242880字节；总像素不超过25000000，后端识别实际格式并完整解码；保留原始字节。 |

未知字段：拒绝。

## MediaUploadResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `mediaId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `originalName` | string | 是 | 最短 `1`；最长 `255` |
| `mimeType` | string | 是 | 取值 `["image/png","image/jpeg","image/webp"]` |
| `sizeBytes` | integer | 是 | 最小 `1`；最大 `5242880` |
| `contentUrl` | string | 是 | 最短 `1`；最长 `512`；格式规则 `"^(?:/[A-Za-z0-9_-]+)*/api/v1/media/[0-9a-f-]+/content$"` |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## PaperItem

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceQuestionId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1`；最大 `999` |
| `score` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `content` | [PaperQuestionContent](api-models.md#paperquestioncontent) | 是 | 见引用模型及业务规则 |
| `explanation` | string | 否 | 最短 `1`；最长 `10000`；本卷该题面向学生的解题解析。已填写才返回，发布后取冻结内容。 |
| `explanationFromQuestion` | boolean | 否 | 固定 `true`；来源题目当前含非空白解析。本项 explanation 是已冻结快照；卷上另写的解析不进入快照。要修改请改题目，并在改写该题快照时重新选定。 |

未知字段：拒绝。

## ExistingPaperItemInput

本卷已有项；paperItemId必须属于本卷，sourceQuestionId与服务器原记录相同，不接受clientItemKey；换来源请移除旧项后新增。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceQuestionId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1`；最大 `999` |
| `score` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `content` | [PaperQuestionWriteContent](api-models.md#paperquestionwritecontent) | 是 | 见引用模型及业务规则 |
| `explanation` | string | 否 | 最长 `10000`；本卷该题面向学生的解题解析。省略时沿用本卷已有解析，传空字符串清除。 |

未知字段：拒绝。

## NewPaperItemInput

新增卷内项，paperItemId=null并使用本请求唯一clientItemKey；新来源若非空须本人、同科、active。同一来源可多次加入，每次独立分配卷内编号。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | null | 是 | 见引用模型及业务规则 |
| `clientItemKey` | string | 是 | 最短 `1`；最长 `80` |
| `sourceQuestionId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1`；最大 `999` |
| `score` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `content` | [PaperQuestionWriteContent](api-models.md#paperquestionwritecontent) | 是 | 见引用模型及业务规则 |
| `explanation` | string | 否 | 最长 `10000`；本卷该题面向学生的解题解析。省略或传空字符串均表示未填写。 |

未知字段：拒绝。

## PaperItemInput

现有项提供本卷paperItemId；新增项paperItemId=null并提供本请求内唯一clientItemKey。

类型：[ExistingPaperItemInput](api-models.md#existingpaperiteminput) 或 [NewPaperItemInput](api-models.md#newpaperiteminput)。

## PaperSummary

draft可读、改、复制、归档，无任务引用才可删；locked只读、复制、归档；archived只读、复制，不恢复。allowedActions由服务器按状态及引用计算。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 是 | 最短 `0`；最长 `10000` |
| `gradeLevel` | integer / null | 否 | 最小 `1`；最大 `12`；可选适用年级，1—12；空表示尚未标注。 |
| `status` | string | 是 | 取值 `["draft","locked","archived"]` |
| `questionCount` | integer | 是 | 最小 `0`；最大 `999` |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 最少项 `0`；项目不可重复 |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `createdByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

## PaperDetail

父卷与全部卷内快照的一致读取结果。content不从当前题库回填；全卷可超过四张图片，每题最多四张不同图片。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 是 | 最短 `0`；最长 `10000` |
| `gradeLevel` | integer / null | 否 | 最小 `1`；最大 `12`；可选适用年级，1—12；空表示尚未标注。 |
| `status` | string | 是 | 取值 `["draft","locked","archived"]` |
| `questionCount` | integer | 是 | 最小 `0`；最大 `999` |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 最少项 `0`；项目不可重复 |
| `createdBy` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `items` | 数组＜[PaperItem](api-models.md#paperitem)＞ | 是 | 最少项 `0`；最多项 `999` |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `createdByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

## PaperCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 否 | 默认 `""`；最短 `0`；最长 `10000` |
| `gradeLevel` | integer / null | 否 | 最小 `1`；最大 `12`；可选适用年级，1—12；空表示尚未标注。 |
| `items` | 数组＜[NewPaperItemInput](api-models.md#newpaperiteminput)＞ | 否 | 默认 `[]`；最少项 `0`；最多项 `999` |

未知字段：拒绝。

## PaperSaveRequest

完整工作区整卷替换，缺席旧项即删除，仅草稿允许。题序连续1到题量；新临时键、正式编号及题序分别唯一。题目学科统一等于父卷；单题十进制分值先验证再保存，总分精确求和、不套用单题上限。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 是 | 最短 `0`；最长 `10000` |
| `gradeLevel` | integer / null | 否 | 最小 `1`；最大 `12`；可选适用年级，1—12；空表示尚未标注。 |
| `items` | 数组＜[PaperItemInput](api-models.md#paperiteminput)＞ | 是 | 最少项 `0`；最多项 `999` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## PaperItemIdMapping

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `clientItemKey` | string | 是 | 最短 `1`；最长 `80` |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## PaperSaveResult

paper和itemIdMap一起生效。映射恰好覆盖每个新增clientItemKey且每个正式编号唯一、存在于返回paper；后续保存必须改用正式编号。映射不完整时保留已确认paper.id、停止写入并读取核对，不能再次当新建提交。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paper` | [PaperDetail](api-models.md#paperdetail) | 是 | 见引用模型及业务规则 |
| `itemIdMap` | 数组＜[PaperItemIdMapping](api-models.md#paperitemidmapping)＞ | 是 | 最少项 `0`；最多项 `999` |

未知字段：拒绝。

## PaperCopyRequest

title可省略，默认原名前196字符加（副本）；总长最多200字符，服务器生成新试卷和卷内编号。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 否 | 最短 `1`；最长 `200` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## PaperStatusRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 固定 `"archived"` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## PaperDeleteResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `deleted` | boolean | 是 | 固定 `true` |

未知字段：拒绝。

## PaperPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[PaperSummary](api-models.md#papersummary)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## ClassSummary

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9`；格式规则 `"^[0-9]{4}-[0-9]{4}$"`；连续学年，例如2026-2027；结束年份必须为开始年份加1。 |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |
| `classNumber` | integer | 是 | 最小 `1`；最大 `99` |
| `managedBy` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["active","archived"]` |
| `studentCount` | integer | 是 | 最小 `0`；当前在籍人数，包含停用账号。 |
| `eligibleStudentCount` | integer | 是 | 最小 `0`；当前在籍且账号正常的可发布学生数。 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 最少项 `0`；项目不可重复 |

未知字段：拒绝。

## ClassDetail

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9`；格式规则 `"^[0-9]{4}-[0-9]{4}$"`；连续学年，例如2026-2027；结束年份必须为开始年份加1。 |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |
| `classNumber` | integer | 是 | 最小 `1`；最大 `99` |
| `managedBy` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["active","archived"]` |
| `studentCount` | integer | 是 | 最小 `0`；当前在籍人数，包含停用账号。 |
| `eligibleStudentCount` | integer | 是 | 最小 `0`；当前在籍且账号正常的可发布学生数。 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 最少项 `0`；项目不可重复 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `managedByName` | string | 是 | 最短 `1`；最长 `80`；仅返回；当前班级负责教师的真实姓名，仅返回；managedBy仍为授权使用的用户编号。 |

未知字段：拒绝。

## ClassCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9`；格式规则 `"^[0-9]{4}-[0-9]{4}$"`；连续学年，例如2026-2027；结束年份必须为开始年份加1。 |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |
| `classNumber` | integer | 是 | 最小 `1`；最大 `99` |

未知字段：拒绝。

## ClassUpdateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## ClassStatusRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 固定 `"archived"` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## ClassPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[ClassSummary](api-models.md#classsummary)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## TeacherAssignmentInput

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `teacherId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |

未知字段：拒绝。

## TeacherAssignment

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `membershipId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `teacherId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `joinedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## ClassTeachersResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `teachers` | 数组＜[TeacherAssignment](api-models.md#teacherassignment)＞ | 是 | 最少项 `0` |
| `classUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `canManage` | boolean | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## ClassTeachersSaveRequest

完整替换当前任教配置；teacherId+subject不能重复。空数组表示结束全部任教关系，操作前明确确认。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `teachers` | 数组＜[TeacherAssignmentInput](api-models.md#teacherassignmentinput)＞ | 是 | 最少项 `0`；最多项 `100` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## TeacherCandidate

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## TeacherCandidatePage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[TeacherCandidate](api-models.md#teachercandidate)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## StudentSummary

类型：[StudentRosterEntry](api-models.md#studentrosterentry)。

## StudentDetail

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `identityNumber` | string | 是 | 最短 `1`；最长 `32`；学号或工号按字符串保存，保留前导零；去首尾空格后非空。 |
| `status` | string | 是 | 取值 `["active","disabled"]` |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `membershipId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `joinedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `canManage` | boolean | 是 | 见引用模型及业务规则 |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"`；登录名大小写不敏感；首尾不能有空格。 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `canResetPassword` | boolean | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[StudentRosterEntry](api-models.md#studentrosterentry)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## StudentCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"`；登录名大小写不敏感；首尾不能有空格。 |
| `identityNumber` | string | 是 | 最短 `1`；最长 `32`；学号或工号按字符串保存，保留前导零；去首尾空格后非空。 |
| `initialPassword` | string | 是 | 最短 `15`；最长 `128`；仅请求，不返回；保留原文，不trim；仅输入，响应不回显。 |

未知字段：拒绝。

## StudentJoinRequest

首次续班的sourceMembershipId须为操作前已存在的当前有效关系。同班重放先验证当前目标管理权，原source可已结束但必须属于同一学生，不能据历史关系取得授权。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceMembershipId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentUpdateRequest

至少提供name/loginName/identityNumber/status之一；不能修改role。停用同时撤销旧会话，保留在班关系。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 否 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `loginName` | string | 否 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"`；登录名大小写不敏感；首尾不能有空格。 |
| `identityNumber` | string | 否 | 最短 `1`；最长 `32`；学号或工号按字符串保存，保留前导零；去首尾空格后非空。 |
| `status` | string | 否 | 取值 `["active","disabled"]` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## StudentTransferRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `sourceMembershipId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `targetClassId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentLeaveRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `sourceMembershipId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentPasswordResetRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `newPassword` | string | 是 | 最短 `15`；最长 `128`；仅请求，不返回；保留原文，不trim；仅输入，响应不回显。 |

未知字段：拒绝。

## StudentPasswordResetResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `passwordChanged` | boolean | 是 | 固定 `true` |
| `sessionsRevoked` | boolean | 是 | 固定 `true` |

未知字段：拒绝。

## StudentMembershipChangeResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `previousMembershipId` | [UUID](api-models.md#uuid) 或 null | 是 | 实际结束的来源关系；同班有效关系重放且未发生变更时可为空。 |
| `endedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 实际结束时间；未结束任何关系时为空，不能为重放伪造新时间。 |
| `currentClassId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `currentMembershipId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `sourceClassUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 操作开始时有效来源班的服务器更新时间；同班无变更重放时为当前班级时间。 |
| `targetClassUpdatedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `replayed` | boolean | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentRosterEntry

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `identityNumber` | string | 是 | 最短 `1`；最长 `32`；学号或工号按字符串保存，保留前导零；去首尾空格后非空。 |
| `status` | string | 是 | 取值 `["active","disabled"]` |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `canManage` | boolean | 是 | 见引用模型及业务规则 |
| `canResetPassword` | boolean | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentReadOnly

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `identityNumber` | string | 是 | 最短 `1`；最长 `32`；学号或工号按字符串保存，保留前导零；去首尾空格后非空。 |
| `status` | string | 是 | 取值 `["active","disabled"]` |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `canManage` | boolean | 是 | 固定 `false` |
| `canResetPassword` | boolean | 否 | 见引用模型及业务规则 |
| `loginName` | string | 否 | 最短 `1`；最长 `64` |

未知字段：拒绝。

## StudentReadResult

管理员返回含账号维护字段的StudentDetail。当前任课教师返回只读资料，含登录名和canResetPassword，不含在班关系编号或账号更新时间。

类型：[StudentReadOnly](api-models.md#studentreadonly) 或 [StudentDetail](api-models.md#studentdetail)。

## TaskProgress

人数与题数分别统计；pending=submitted-graded，零分属于已评分。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `expected` | integer | 是 | 最小 `0`；固定接收学生总数 |
| `submitted` | integer | 是 | 最小 `0`；已提交人数 |
| `pending` | integer | 是 | 最小 `0`；已提交但尚未整卷阅完的人数 |
| `graded` | integer | 是 | 最小 `0`；整卷已阅人数 |
| `questionCount` | integer | 是 | 最小 `1`；试卷题数 |
| `pendingAnswers` | integer | 是 | 最小 `0`；已提交作答中score为空的题目记录数 |
| `gradedAnswers` | integer | 是 | 最小 `0`；已提交作答中score非空的题目记录数 |

未知字段：拒绝。

## TaskClassSnapshot

从发布时task_students中的班级快照汇总，不使用后来更名或转班后的名单。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9`；格式规则 `"^\\d{4}-\\d{4}$"` |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |
| `expected` | integer | 是 | 最小 `1`；本班固定应交人数 |

未知字段：拒绝。

## StudentSnapshot

只用于该任务的历史身份快照；不包含登录名、密码或当前账号维护权限。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80`；发布时姓名 |
| `number` | string | 是 | 最短 `1`；最长 `32`；发布时学号 |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `className` | string | 是 | 最短 `1`；最长 `80` |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9`；格式规则 `"^\\d{4}-\\d{4}$"` |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |

未知字段：拒绝。

## TeacherTaskSummary

包含冻结的时间配置和服务器计算的availability；status筛选仍保持open/closed原义，open可包含待开始、开放中及已截止。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `paperTitle` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `status` | string | 是 | 取值 `["open","closed"]` |
| `publishedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `closedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `classes` | 数组＜[TaskClassSnapshot](api-models.md#taskclasssnapshot)＞ | 是 | 最少项 `1` |
| `progress` | [TaskProgress](api-models.md#taskprogress) | 是 | 见引用模型及业务规则 |
| `opensAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 计划开放时间；省略或NULL表示从publishedAt立即开放。允许过去时间，不能因此在发布前作答。 |
| `closesAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 任务统一硬截止；省略或NULL表示无自动截止。两项均非空时必须晚于opensAt，首发时还须晚于锁内实际发布时间。与closedAt不同。 |
| `timeLimitMinutes` | [TaskTimeLimitMinutes](api-models.md#tasktimelimitminutes) | 是 | 见引用模型及业务规则 |
| `availability` | [TaskAvailability](api-models.md#taskavailability) | 是 | 见引用模型及业务规则 |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "status": {
          "const": "closed"
        }
      },
      "required": [
        "status"
      ]
    },
    "then": {
      "properties": {
        "availability": {
          "const": "closed"
        }
      }
    },
    "else": {
      "properties": {
        "availability": {
          "enum": [
            "scheduled",
            "active",
            "expired"
          ]
        }
      }
    }
  }
]
```

## TeacherTaskDetail

返回固定试卷摘要及题号导航，不批量包含所有学生答案。 serverNow供显示校准；已截止不写closedAt，不改变收卷和评分。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `paperTitle` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `status` | string | 是 | 取值 `["open","closed"]` |
| `publishedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `closedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `classes` | 数组＜[TaskClassSnapshot](api-models.md#taskclasssnapshot)＞ | 是 | 最少项 `1` |
| `progress` | [TaskProgress](api-models.md#taskprogress) | 是 | 见引用模型及业务规则 |
| `instructions` | string | 是 | 最短 `0`；最长 `10000` |
| `paper` | [PaperSummary](api-models.md#papersummary) | 是 | 见引用模型及业务规则 |
| `questions` | 数组＜object＞ | 是 | 最少项 `1` |
| `publishedBy` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `opensAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 计划开放时间；省略或NULL表示从publishedAt立即开放。允许过去时间，不能因此在发布前作答。 |
| `closesAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 任务统一硬截止；省略或NULL表示无自动截止。两项均非空时必须晚于opensAt，首发时还须晚于锁内实际发布时间。与closedAt不同。 |
| `timeLimitMinutes` | [TaskTimeLimitMinutes](api-models.md#tasktimelimitminutes) | 是 | 见引用模型及业务规则 |
| `availability` | [TaskAvailability](api-models.md#taskavailability) | 是 | 见引用模型及业务规则 |
| `serverNow` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "status": {
          "const": "closed"
        }
      },
      "required": [
        "status"
      ]
    },
    "then": {
      "properties": {
        "availability": {
          "const": "closed"
        }
      }
    },
    "else": {
      "properties": {
        "availability": {
          "enum": [
            "scheduled",
            "active",
            "expired"
          ]
        }
      }
    }
  }
]
```

内嵌字段 `questions[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1` |
| `questionType` | [QuestionType](api-models.md#questiontype) | 是 | 见引用模型及业务规则 |
| `score` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |

## SubjectCatalog

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `subjects` | 数组＜string＞ | 是 | 最少项 `9`；最多项 `9`；项目不可重复；固定顺序：语文、数学、英语、科学、生物、地理、物理、化学、信息科技。 |

未知字段：拒绝。

## TeacherDashboard

只汇总当前发布教师全部历史任务（含已结束任务），不受当前班级名单或任教关系影响。一次一致读取计数与两组有界摘要，不逐任务请求分析、不保存统计缓存。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `openTasks` | integer | 是 | 最小 `0`；本人全部历史任务中status=open的任务数，包括待开始、开放中、已截止；界面称未结束任务。 |
| `pendingSubmissions` | integer | 是 | 最小 `0`；本人全部历史任务中已提交但未整卷正式阅完的答卷份数，等于submittedSubmissions减gradedSubmissions。 |
| `submittedSubmissions` | integer | 是 | 最小 `0`；本人全部历史任务中已正式提交的答卷份数；同一学生参加不同任务分别计数，尚未自动交卷的草稿不计入。 |
| `gradedSubmissions` | integer | 是 | 最小 `0`；本人全部历史任务中已提交且每道冻结卷内题均有正式得分的答卷份数；正式0分有效，NULL未评，评分草稿不参与。 |
| `recentTasks` | 数组＜[TeacherTaskSummary](api-models.md#teachertasksummary)＞ | 是 | 最少项 `0`；最多项 `20`；本人最近发布任务，按publishedAt倒序、taskId升序，最多recentLimit项。 |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 四项指标、两组列表及任务时间阶段共同使用的一致读取计算时点；不代表跨请求快照版本。 |
| `pendingTasks` | 数组＜[TeacherTaskSummary](api-models.md#teachertasksummary)＞ | 是 | 最少项 `0`；最多项 `20`；本人待阅份数大于0的任务，按publishedAt正序、taskId升序，最多pendingLimit项；与recentTasks独立，允许重叠。 |

未知字段：拒绝。

## TeacherTaskPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[TeacherTaskSummary](api-models.md#teachertasksummary)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `serverNow` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentClassSelection

指定学生与教师确认时所在班级。首发时该班必须仍是该生当前在籍班。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## PublishTaskRequest

不能指定发布者、名单快照或分数，均由服务器生成。expectedPaperUpdatedAt保护首次发布内容与预览一致；requestId第一次发出后冻结业务参数，结果不明只能同编号同参数核对或重试。 三项时限可省略或为NULL，规范为无时限；时间按UTC同一时刻比较，并与paperId/title/instructions/classIds一起冻结和参与成功重放比较。studentIds省略或NULL表示整班；非空数组表示指定学生，并与recipient_mode及接收学生集合一起核对。studentClasses只在指定学生时出现，首发核对当前在籍班，不参与成功重放比较。是否已过截止仅在首发管理锁和请求锁内判断，不在通用模型校验中判断。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 本次发布客户端生成的UUID；首次发布复用为tasks.id，重试保持同值。 |
| `paperId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `classIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `100`；接收班级输入集合；后端将UUID规范化后去重排序，并用于重放比较。 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `instructions` | string | 否 | 默认 `""`；最短 `0`；最长 `10000` |
| `expectedPaperUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 发布预览A14返回的原样试卷updatedAt，首次发布锁卷后比较；成功请求重放先识别原任务，不再校验该前置令牌，也不将令牌加入业务参数去重比较。 |
| `opensAt` | [Timestamp](api-models.md#timestamp) 或 null | 否 | 默认 `null`；计划开放时间；省略或NULL表示从publishedAt立即开放。允许过去时间，不能因此在发布前作答。 |
| `closesAt` | [Timestamp](api-models.md#timestamp) 或 null | 否 | 默认 `null`；任务统一硬截止；省略或NULL表示无自动截止。两项均非空时必须晚于opensAt，首发时还须晚于锁内实际发布时间。与closedAt不同。 |
| `timeLimitMinutes` | [TaskTimeLimitMinutes](api-models.md#tasktimelimitminutes) | 否 | 默认 `null` |
| `studentIds` | 数组＜[UUID](api-models.md#uuid)＞ 或 null | 否 | 默认 `null`；指定接收学生。省略或 null 表示整班。非空时可对应多个同学年班级，重复学生编号在核对前去重。非空时必须同时给出 studentClasses。每个提交的班至少要有一名被选中的学生，否则整次拒绝。任一人不合格则整次拒绝。 |
| `studentClasses` | 数组＜[StudentClassSelection](api-models.md#studentclassselection)＞ 或 null | 否 | 默认 `null`；指定学生时必填，列出每人在教师确认时所在的已选班级。省略或 null 仅用于整班。学生集合须与 studentIds 一致，班级必须属于 classIds。首发时每人当前在籍班必须与此一致，否则整次拒绝且不改各班人数。成功重放不重新核对这份班级对照。 |

未知字段：拒绝。

额外业务校验：

- 时间采用Timestamp格式，必须是有效有限UTC时刻；closesAt与opensAt同时非空时，closesAt必须严格晚于opensAt。
- timeLimitMinutes为NULL或1—2147483647的严格整数，不能使用布尔、小数或0。
- studentIds为空数组或超过500个时拒绝。非空名单必须同时给出studentClasses，学生集合一致，且每人所在班级属于classIds。可以覆盖多个同学年班级；任一人不是这些班当前在籍启用学生、当前在籍班与studentClasses不一致，或某个提交的班没有被选中的学生时，整次拒绝且不写子集、不改各班人数。成功重放不重新核对studentClasses。
- 已成功请求先识别原任务；当前时间是否已过截止不影响成功重放。重放还核对recipient_mode与学生集合。
- 首发在等待管理锁/请求锁后重新取服务器时间，closesAt必须晚于该时刻；三项配置、发布方式和接收名单发布后不可修改。

## PublishTaskResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `task` | [TeacherTaskDetail](api-models.md#teachertaskdetail) | 是 | 见引用模型及业务规则 |
| `replayed` | boolean | 是 | 首次为false；同请求重放为true。 |

未知字段：拒绝。

## CloseTaskResult

重复结束返回同一closedAt；不重开任务。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 固定 `"closed"` |
| `closedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## CollectionRow

未提交不返回逐题草稿、答案内容、答案编号或评分草稿；totalScore仅完整已阅时非空。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `student` | [StudentSnapshot](api-models.md#studentsnapshot) | 是 | 见引用模型及业务规则 |
| `answerStatus` | string | 是 | 取值 `["not_started","draft","submitted"]` |
| `startedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `savedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `submittedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `gradedCount` | integer | 是 | 最小 `0` |
| `questionCount` | integer | 是 | 最小 `1` |
| `gradingStatus` | string | 是 | 取值 `["not_submitted","pending","graded"]` |
| `totalScore` | [TotalScore](api-models.md#totalscore) 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## TaskScope

所有指标和列表均使用此任务、班级过滤范围。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `classId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## CollectionPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `scope` | [TaskScope](api-models.md#taskscope) | 是 | 见引用模型及业务规则 |
| `items` | 数组＜[CollectionRow](api-models.md#collectionrow)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `progress` | [TaskProgress](api-models.md#taskprogress) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## GradingDraft

与正式得分分开；score=null表示尚未填写分数，整个gradingDraft=null表示没有草稿。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `score` | [Score](api-models.md#score) 或 null | 是 | 见引用模型及业务规则 |
| `comment` | string | 是 | 最短 `0`；最长 `10000` |
| `authorId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `savedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## TeacherAnswer

仅任务发布教师读取已提交答案。未评分score/gradedBy/gradedAt/gradingSource为空、comment为空串；教师确认不得覆盖answerContent。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `student` | [StudentSnapshot](api-models.md#studentsnapshot) | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1` |
| `question` | [PaperQuestionContent](api-models.md#paperquestioncontent) | 是 | 见引用模型及业务规则 |
| `fullScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `answerContent` | [AnswerValue](api-models.md#answervalue) | 是 | 见引用模型及业务规则 |
| `version` | integer | 是 | 最小 `1` |
| `score` | [Score](api-models.md#score) 或 null | 是 | 见引用模型及业务规则 |
| `comment` | string | 是 | 最短 `0`；最长 `10000` |
| `gradedBy` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `gradedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `gradingSource` | string 或 null | 是 | 见引用模型及业务规则 |
| `gradingDraft` | [GradingDraft](api-models.md#gradingdraft) 或 null | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "score": {
          "type": "null"
        }
      },
      "required": [
        "score"
      ]
    },
    "then": {
      "properties": {
        "comment": {
          "const": ""
        },
        "gradedBy": {
          "type": "null"
        },
        "gradedAt": {
          "type": "null"
        },
        "gradingSource": {
          "type": "null"
        }
      }
    },
    "else": {
      "properties": {
        "gradedAt": {
          "$ref": "#/components/schemas/Timestamp"
        },
        "gradingSource": {
          "type": "string",
          "enum": [
            "auto",
            "teacher"
          ]
        }
      }
    }
  },
  {
    "if": {
      "properties": {
        "gradingSource": {
          "const": "auto"
        }
      },
      "required": [
        "gradingSource"
      ]
    },
    "then": {
      "properties": {
        "gradedBy": {
          "type": "null"
        }
      }
    }
  },
  {
    "if": {
      "properties": {
        "gradingSource": {
          "const": "teacher"
        }
      },
      "required": [
        "gradingSource"
      ]
    },
    "then": {
      "properties": {
        "gradedBy": {
          "$ref": "#/components/schemas/UUID"
        }
      }
    }
  }
]
```

额外业务校验：

- score不得超过fullScore；正式评分字段完整性遵循数据库契约
- 所有版本归属于同一answer_records行，草稿和正式评分共用计数。

## TeacherAnswerDetail

A43 单题读取响应。其他答卷和阅卷接口继续使用 TeacherAnswer。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `student` | [StudentSnapshot](api-models.md#studentsnapshot) | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1` |
| `question` | [PaperQuestionContent](api-models.md#paperquestioncontent) | 是 | 见引用模型及业务规则 |
| `fullScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `answerContent` | [AnswerValue](api-models.md#answervalue) | 是 | 见引用模型及业务规则 |
| `version` | integer | 是 | 最小 `1` |
| `score` | [Score](api-models.md#score) 或 null | 是 | 见引用模型及业务规则 |
| `comment` | string | 是 | 最短 `0`；最长 `10000` |
| `gradedBy` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `gradedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `gradingSource` | string 或 null | 是 | 见引用模型及业务规则 |
| `gradingDraft` | [GradingDraft](api-models.md#gradingdraft) 或 null | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `explanation` | string | 否 | 最长 `10000`；仅 includeExplanation=true 时返回。读取已发布的卷内解析，未填写返回空字符串，评分说明仍在 question.rubric 中。 |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "score": {
          "type": "null"
        }
      },
      "required": [
        "score"
      ]
    },
    "then": {
      "properties": {
        "comment": {
          "const": ""
        },
        "gradedBy": {
          "type": "null"
        },
        "gradedAt": {
          "type": "null"
        },
        "gradingSource": {
          "type": "null"
        }
      }
    },
    "else": {
      "properties": {
        "gradedAt": {
          "$ref": "#/components/schemas/Timestamp"
        },
        "gradingSource": {
          "type": "string",
          "enum": [
            "auto",
            "teacher"
          ]
        }
      }
    }
  },
  {
    "if": {
      "properties": {
        "gradingSource": {
          "const": "auto"
        }
      },
      "required": [
        "gradingSource"
      ]
    },
    "then": {
      "properties": {
        "gradedBy": {
          "type": "null"
        }
      }
    }
  },
  {
    "if": {
      "properties": {
        "gradingSource": {
          "const": "teacher"
        }
      },
      "required": [
        "gradingSource"
      ]
    },
    "then": {
      "properties": {
        "gradedBy": {
          "$ref": "#/components/schemas/UUID"
        }
      }
    }
  }
]
```

额外业务校验：

- score不得超过fullScore；正式评分字段完整性遵循数据库契约
- 所有版本归属于同一answer_records行，草稿和正式评分共用计数。

## SubmissionDetail

整卷读取只开放已提交作答，返回全部题及每题版本；确认评分仍逐题执行。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `student` | [StudentSnapshot](api-models.md#studentsnapshot) | 是 | 见引用模型及业务规则 |
| `submittedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `questionCount` | integer | 是 | 最小 `1` |
| `gradedCount` | integer | 是 | 最小 `0` |
| `gradingStatus` | string | 是 | 取值 `["pending","graded"]` |
| `totalScore` | [TotalScore](api-models.md#totalscore) 或 null | 是 | 见引用模型及业务规则 |
| `answers` | 数组＜[TeacherAnswer](api-models.md#teacheranswer)＞ | 是 | 最少项 `1` |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "gradingStatus": {
          "const": "graded"
        }
      },
      "required": [
        "gradingStatus"
      ]
    },
    "then": {
      "properties": {
        "totalScore": {
          "$ref": "#/components/schemas/TotalScore"
        }
      }
    },
    "else": {
      "properties": {
        "totalScore": {
          "type": "null"
        }
      }
    }
  }
]
```

## SaveGradingDraftRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `score` | [Score](api-models.md#score) 或 null | 是 | 见引用模型及业务规则 |
| `comment` | string | 是 | 最短 `0`；最长 `10000` |
| `expectedVersion` | integer | 是 | 最小 `1` |

未知字段：拒绝。

## ConfirmGradeRequest

不接受gradedBy、gradedAt、gradingSource或学生答案；这些字段由服务器决定。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `score` | [Score](api-models.md#score) | 是 | 见引用模型及业务规则 |
| `comment` | string | 是 | 最短 `0`；最长 `10000` |
| `expectedVersion` | integer | 是 | 最小 `1` |

未知字段：拒绝。

## GradeSaveResult

同事务成功返回新TeacherAnswer及整项任务TaskProgress。progress始终是整个任务，不随班级/题目筛选变化；当前班级/题目范围counts另由A41读取。A44/A45不改变正式评分或已阅数量；A45即使草稿已NULL仍version+1。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answer` | [TeacherAnswer](api-models.md#teacheranswer) | 是 | 见引用模型及业务规则 |
| `progress` | [TaskProgress](api-models.md#taskprogress) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## GradingQueueCounts

人数始终按整份答卷，题数按当前题目范围；计数不因reviewStatus过滤而被截成0。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `submittedStudents` | integer | 是 | 最小 `0`；当前任务及班级范围的已提交人数 |
| `pendingStudents` | integer | 是 | 最小 `0`；当前任务及班级范围尚未整卷阅完的已提交人数 |
| `gradedStudents` | integer | 是 | 最小 `0`；当前任务及班级范围整卷已阅人数 |
| `pendingAnswers` | integer | 是 | 最小 `0`；当前题目范围的未评分答案数；学生模式为全卷范围 |
| `gradedAnswers` | integer | 是 | 最小 `0`；当前题目范围的已评分答案数；学生模式为全卷范围 |

未知字段：拒绝。

## GradingQueueScope

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `classId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `paperItemId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `reviewStatus` | string | 是 | 取值 `["pending","graded","all"]` |

未知字段：拒绝。

## StudentQueueItem

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `student` | [StudentSnapshot](api-models.md#studentsnapshot) | 是 | 见引用模型及业务规则 |
| `questionCount` | integer | 是 | 最小 `1` |
| `gradedQuestionCount` | integer | 是 | 最小 `0` |
| `pendingQuestionCount` | integer | 是 | 最小 `0` |
| `totalScore` | [TotalScore](api-models.md#totalscore) 或 null | 是 | 见引用模型及业务规则 |
| `submittedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionQueueItem

队列摘要不包含答案正文和参考答案；选择后用A43重新读取详情及最新版本。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `student` | [StudentSnapshot](api-models.md#studentsnapshot) | 是 | 见引用模型及业务规则 |
| `score` | [Score](api-models.md#score) 或 null | 是 | 见引用模型及业务规则 |
| `hasConfirmedGrade` | boolean | 是 | 见引用模型及业务规则 |
| `hasDraft` | boolean | 是 | 见引用模型及业务规则 |
| `version` | integer | 是 | 最小 `1` |
| `submittedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentGradingQueue

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `mode` | string | 是 | 固定 `"student"` |
| `scope` | [GradingQueueScope](api-models.md#gradingqueuescope) | 是 | 见引用模型及业务规则 |
| `counts` | [GradingQueueCounts](api-models.md#gradingqueuecounts) | 是 | 见引用模型及业务规则 |
| `nextCursor` | string 或 null | 是 | 见引用模型及业务规则 |
| `totalItems` | integer | 是 | 最小 `0`；符合当前模式及reviewStatus的条目数 |
| `items` | 数组＜[StudentQueueItem](api-models.md#studentqueueitem)＞ | 是 | 最少项 `0` |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

## QuestionGradingQueue

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `mode` | string | 是 | 固定 `"question"` |
| `scope` | [GradingQueueScope](api-models.md#gradingqueuescope) | 是 | 见引用模型及业务规则 |
| `counts` | [GradingQueueCounts](api-models.md#gradingqueuecounts) | 是 | 见引用模型及业务规则 |
| `nextCursor` | string 或 null | 是 | 见引用模型及业务规则 |
| `totalItems` | integer | 是 | 最小 `0`；符合当前模式及reviewStatus的条目数 |
| `items` | 数组＜[QuestionQueueItem](api-models.md#questionqueueitem)＞ | 是 | 最少项 `0` |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

## GradingQueue

类型：[StudentGradingQueue](api-models.md#studentgradingqueue) 或 [QuestionGradingQueue](api-models.md#questiongradingqueue)。

分支依据：`mode`。

## AnalysisStats

平均、最高、最低和分布只使用完整已阅答卷；无有效份数时为null，不替换为0。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `expected` | integer | 是 | 最小 `0` |
| `submitted` | integer | 是 | 最小 `0` |
| `pending` | integer | 是 | 最小 `0` |
| `graded` | integer | 是 | 最小 `0` |
| `average` | [TotalScore](api-models.md#totalscore) 或 null | 是 | 见引用模型及业务规则 |
| `max` | [TotalScore](api-models.md#totalscore) 或 null | 是 | 见引用模型及业务规则 |
| `min` | [TotalScore](api-models.md#totalscore) 或 null | 是 | 见引用模型及业务规则 |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionAnalysis

rate=正式得分总和/(gradedCount*fullScore)*100；correctRate仅客观题，为该题已评分中获得满分份数比例（界面称客观题满分率），主观题null。均值和百分率用十进制四舍五入至两位；未作答仅指已交整题空白，部分填空和判断false算已作答。optionCounts按全部已提交答案统计，多选每个选项分别计数。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1` |
| `questionType` | [QuestionType](api-models.md#questiontype) | 是 | 见引用模型及业务规则 |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `fullScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `gradedCount` | integer | 是 | 最小 `0`；该题有效已评分人数 |
| `average` | [Score](api-models.md#score) 或 null | 是 | 见引用模型及业务规则 |
| `rate` | number 或 null | 是 | 见引用模型及业务规则 |
| `correctRate` | number 或 null | 是 | 见引用模型及业务规则 |
| `unanswered` | integer | 是 | 最小 `0`；已提交答卷中整题空白的份数 |
| `optionCounts` | 映射＜integer＞ | 是 | 选择/判断题包含全部有效选项及零频数；填空与简答为空对象。 |

未知字段：拒绝。

## DistributionBand

按满分得分率划分0/20/40/60/80/100五段，左闭右开，最后一段含100%；比较使用未舍入分数，label按本卷满分换算并保留必要精度（极小满分也不合并边界）。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `label` | string | 是 | 最短 `1`；最长 `120` |
| `lowerRate` | number | 是 | 最小 `0`；最大 `100` |
| `upperRate` | number | 是 | 最小 `0`；最大 `100` |
| `upperInclusive` | boolean | 是 | 见引用模型及业务规则 |
| `count` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## TaskAnalysis

asOf为计算时间而非跨请求快照令牌；同一次返回内统计使用同一筛选和一致读取。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `scope` | [TaskScope](api-models.md#taskscope) | 是 | 见引用模型及业务规则 |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `stats` | [AnalysisStats](api-models.md#analysisstats) | 是 | 见引用模型及业务规则 |
| `questions` | 数组＜[QuestionAnalysis](api-models.md#questionanalysis)＞ | 是 | 最少项 `1` |
| `distribution` | 数组＜[DistributionBand](api-models.md#distributionband)＞ | 是 | 最少项 `5`；最多项 `5` |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

## ResultQuestionHeader

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1` |
| `questionType` | [QuestionType](api-models.md#questiontype) | 是 | 见引用模型及业务规则 |
| `fullScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## ResultCell

未交时answerId/score为空且不公开草稿；已提交未答和待阅是独立状态，零分可同时是unanswered和graded。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `answerId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `answerState` | string | 是 | 取值 `["not_submitted","unanswered","answered"]` |
| `gradingState` | string | 是 | 取值 `["not_applicable","pending","graded"]` |
| `score` | [Score](api-models.md#score) 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "answerState": {
          "const": "not_submitted"
        }
      },
      "required": [
        "answerState"
      ]
    },
    "then": {
      "properties": {
        "answerId": {
          "type": "null"
        },
        "score": {
          "type": "null"
        },
        "gradingState": {
          "const": "not_applicable"
        }
      }
    },
    "else": {
      "properties": {
        "answerId": {
          "$ref": "#/components/schemas/UUID"
        },
        "gradingState": {
          "type": "string",
          "enum": [
            "pending",
            "graded"
          ]
        }
      }
    }
  },
  {
    "if": {
      "properties": {
        "gradingState": {
          "const": "graded"
        }
      },
      "required": [
        "gradingState"
      ]
    },
    "then": {
      "properties": {
        "score": {
          "$ref": "#/components/schemas/Score"
        }
      }
    },
    "else": {
      "properties": {
        "score": {
          "type": "null"
        }
      }
    }
  }
]
```

## ResultRow

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `student` | [StudentSnapshot](api-models.md#studentsnapshot) | 是 | 见引用模型及业务规则 |
| `answerStatus` | string | 是 | 取值 `["not_started","draft","submitted"]` |
| `gradingStatus` | string | 是 | 取值 `["not_submitted","pending","graded"]` |
| `totalScore` | [TotalScore](api-models.md#totalscore) 或 null | 是 | 见引用模型及业务规则 |
| `cells` | 数组＜[ResultCell](api-models.md#resultcell)＞ | 是 | 最少项 `1` |

未知字段：拒绝。

## TaskResultsPage

按固定学生快照学号及taskStudentId稳定分页，题列按冻结题序。每项接口响应内一次一致读取；asOf是计算时间，不是跨请求版本。只为当前页构造单元格，未交不公开草稿。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `scope` | [TaskScope](api-models.md#taskscope) | 是 | 见引用模型及业务规则 |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `questions` | 数组＜[ResultQuestionHeader](api-models.md#resultquestionheader)＞ | 是 | 最少项 `1` |
| `items` | 数组＜[ResultRow](api-models.md#resultrow)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

## StudentTaskSummary

仅当前登录学生的分配摘要，不包含参考答案、评分、其他学生或教师草稿。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `paperTitle` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `taskStatus` | string | 是 | 取值 `["open","closed"]` |
| `answerStatus` | string | 是 | 取值 `["not_started","draft","submitted"]` |
| `publishedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `questionCount` | integer | 是 | 最小 `1` |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `submittedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `opensAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 计划开放时间；省略或NULL表示从publishedAt立即开放。允许过去时间，不能因此在发布前作答。 |
| `closesAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 任务统一硬截止；省略或NULL表示无自动截止。两项均非空时必须晚于opensAt，首发时还须晚于锁内实际发布时间。与closedAt不同。 |
| `timeLimitMinutes` | [TaskTimeLimitMinutes](api-models.md#tasktimelimitminutes) | 是 | 见引用模型及业务规则 |
| `availability` | [TaskAvailability](api-models.md#taskavailability) | 是 | 见引用模型及业务规则 |
| `effectiveDeadlineAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 首次开始固定的个人有效截止；统一截止与开始加个人时长中的较早者，未开始或不限时为空。 |
| `autoSubmitPending` | boolean | 是 | 自然到期且已开始未完成收卷。仅表示等待服务器收卷，不能视作提交回执；教师提前结束草稿为false。 |
| `instructions` | string | 否 | 最长 `10000`；仅在 includeInstructions=true 时返回。保留老师说明原文，空字符串表示未填写。已提交任务也可返回。 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "taskStatus": {
          "const": "closed"
        }
      },
      "required": [
        "taskStatus"
      ]
    },
    "then": {
      "properties": {
        "availability": {
          "const": "closed"
        }
      }
    },
    "else": {
      "properties": {
        "availability": {
          "enum": [
            "scheduled",
            "active",
            "expired"
          ]
        }
      }
    }
  }
]
```

## StudentTaskPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[StudentTaskSummary](api-models.md#studenttasksummary)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `serverNow` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentQuestion

学生题面白名单；没有referenceAnswer、rubric、knowledgeTags或其他人的答案。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1` |
| `questionType` | [QuestionType](api-models.md#questiontype) | 是 | 见引用模型及业务规则 |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `0`；最多项 `20` |
| `blankCount` | integer | 是 | 最小 `0`；最大 `999` |
| `score` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentAnswerView

answerId为空当且仅当尚无数据库答案记录；虚拟空答案按题型生成且version=0。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `answerId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `answerContent` | [AnswerValue](api-models.md#answervalue) | 是 | 见引用模型及业务规则 |
| `version` | integer | 是 | 最小 `0`；没有记录时0，有记录时>=1 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "version": {
          "const": 0
        }
      },
      "required": [
        "version"
      ]
    },
    "then": {
      "properties": {
        "answerId": {
          "type": "null"
        }
      }
    },
    "else": {
      "properties": {
        "answerId": {
          "$ref": "#/components/schemas/UUID"
        }
      }
    }
  }
]
```

## StudentReceipt

回执只记录正式提交。重复提交返回原回执。submittedAt为实际收卷时间，教师提前结束收卷时为服务器确定的关闭时点。自然到期补收不倒写截止时间。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `status` | string | 是 | 固定 `"submitted"` |
| `submittedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `submissionSource` | string / null | 是 | 取值 `["student","timeout","teacher_close",null]`；student为主动提交，timeout为自然到期提交，teacher_close为教师确认结束后收卷，历史来源未知为NULL。来源由服务器确定。 |

未知字段：拒绝。

## StudentSubmissionStatus

A75 的轻量收卷状态。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `receipt` | [StudentReceipt](api-models.md#studentreceipt) 或 null | 是 | 本人正式回执。未开始或仍为草稿时为null。 |

未知字段：拒绝。

## StudentReceiptWithResult

A54 的 includeResult=true 响应，适用于 includeReview 未启用时。仅已正式提交的本人可读取，成绩随正式评分更新。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `receipt` | [StudentReceipt](api-models.md#studentreceipt) | 是 | 见引用模型及业务规则 |
| `result` | [StudentResultGrading](api-models.md#studentresultgrading) 或 [StudentResultGraded](api-models.md#studentresultgraded) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentReceiptWithReview

A54 的 includeReview=true 响应。仅已正式提交的本人可读取，成绩和错题随正式评分更新。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `receipt` | [StudentReceipt](api-models.md#studentreceipt) | 是 | 见引用模型及业务规则 |
| `result` | [StudentResultGrading](api-models.md#studentresultgrading) 或 [StudentResultGraded](api-models.md#studentresultgraded) | 是 | 见引用模型及业务规则 |
| `review` | 数组＜[StudentReviewItem](api-models.md#studentreviewitem)＞ 或 null | 是 | 待阅为 null；正式阅完时按原卷题号列出低于题目满分的题，含零分和部分得分。无失分题时为空数组。 |

未知字段：拒绝。

## StudentReviewItem

本人整卷正式阅完后开放的单道失分题。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `question` | [StudentQuestion](api-models.md#studentquestion) | 是 | 原卷冻结的题面，score 是该题满分。 |
| `answerContent` | [AnswerValue](api-models.md#answervalue) | 是 | 本人提交的答案。 |
| `referenceAnswer` | [AnswerValue](api-models.md#answervalue) | 是 | 原卷冻结的参考答案。 |
| `score` | [Score](api-models.md#score) | 是 | 正式题分，低于 question.score。 |
| `knowledgePoints` | 数组＜[StudentReviewKnowledgePoint](api-models.md#studentreviewknowledgepoint)＞ | 是 | 项目不可重复；来自冻结卷内快照的第四级知识点，按同题的知识点编号去重。缺少完整冻结快照时返回空数组。 |
| `explanation` | string | 是 | 最长 `10000`；原卷冻结的解题解析。解析为空时使用卷内评分说明，两者均缺失时返回空字符串。 |

未知字段：拒绝。

## StudentReviewKnowledgePoint

单道失分题的卷内知识点摘要。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 冻结的第四级知识点编号。 |
| `name` | string | 是 | 最短 `1`；冻结的知识点名称。 |
| `lessonName` | string | 是 | 最短 `1`；该知识点所属的冻结课时名称。 |
| `path` | object | 否 | includeReviewPath=true 时返回，来自原卷冻结目录。 |

未知字段：拒绝。

内嵌字段 `path`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `unitId` | [UUID](api-models.md#uuid) | 是 | 冻结的单元编号。 |
| `unitName` | string | 是 | 最短 `1`；最长 `50`；冻结的单元名称。 |
| `unitOrder` | integer | 是 | 最小 `1`；冻结的单元排序。 |
| `lessonId` | [UUID](api-models.md#uuid) | 是 | 冻结的课时编号。 |
| `lessonOrder` | integer | 是 | 最小 `1`；冻结的课时排序。 |
| `pointOrder` | integer | 是 | 最小 `1`；冻结的考点排序。 |

## StudentResultGrading

整卷尚未完成正式批阅，暂时只提供阅卷状态。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 固定 `"grading"` |

未知字段：拒绝。

## StudentResultGraded

已提交且每道卷内题均有正式得分时返回。正式零分有效，满分取自冻结的卷内题分。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 固定 `"graded"` |
| `totalScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentTaskNotStarted

开始前始终只读；未开放、已截止、已结束或设置个人限时时只返回说明/时间摘要，questions与answers均为空数组，不能先读题再启动计时。开放且无个人限时可读取题面和版本0；读取不创建作答记录。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `paperTitle` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `instructions` | string | 是 | 最短 `0`；最长 `10000` |
| `publishedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `taskStatus` | string | 是 | 取值 `["open","closed"]` |
| `questionCount` | integer | 是 | 最小 `1` |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `questions` | 数组＜[StudentQuestion](api-models.md#studentquestion)＞ | 是 | 最少项 `0` |
| `answers` | 数组＜[EmptyStudentAnswerView](api-models.md#emptystudentanswerview)＞ | 是 | 最少项 `0` |
| `canStart` | boolean | 是 | 见引用模型及业务规则 |
| `canSave` | boolean | 是 | 固定 `false` |
| `canSubmit` | boolean | 是 | 固定 `false` |
| `readOnly` | boolean | 是 | 固定 `true` |
| `answerStatus` | string | 是 | 固定 `"not_started"` |
| `startedAt` | null | 是 | 见引用模型及业务规则 |
| `savedAt` | null | 是 | 见引用模型及业务规则 |
| `opensAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 计划开放时间；省略或NULL表示从publishedAt立即开放。允许过去时间，不能因此在发布前作答。 |
| `closesAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 任务统一硬截止；省略或NULL表示无自动截止。两项均非空时必须晚于opensAt，首发时还须晚于锁内实际发布时间。与closedAt不同。 |
| `timeLimitMinutes` | [TaskTimeLimitMinutes](api-models.md#tasktimelimitminutes) | 是 | 见引用模型及业务规则 |
| `availability` | [TaskAvailability](api-models.md#taskavailability) | 是 | 见引用模型及业务规则 |
| `serverNow` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `effectiveDeadlineAt` | null | 是 | 未开始尚未计算个人有效截止。 |
| `autoSubmitPending` | boolean | 是 | 固定 `false`；自然到期且已开始未完成收卷。仅表示等待服务器收卷，不能视作提交回执；教师提前结束草稿为false。 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "availability": {
          "const": "active"
        }
      },
      "required": [
        "availability"
      ]
    },
    "then": {
      "properties": {
        "canStart": {
          "const": true
        }
      }
    },
    "else": {
      "properties": {
        "canStart": {
          "const": false
        }
      }
    }
  },
  {
    "if": {
      "anyOf": [
        {
          "properties": {
            "availability": {
              "enum": [
                "scheduled",
                "expired",
                "closed"
              ]
            }
          },
          "required": [
            "availability"
          ]
        },
        {
          "properties": {
            "timeLimitMinutes": {
              "type": "integer"
            }
          },
          "required": [
            "timeLimitMinutes"
          ]
        }
      ]
    },
    "then": {
      "properties": {
        "questions": {
          "maxItems": 0
        },
        "answers": {
          "maxItems": 0
        }
      }
    },
    "else": {
      "properties": {
        "questions": {
          "minItems": 1
        },
        "answers": {
          "minItems": 1
        }
      }
    }
  },
  {
    "if": {
      "properties": {
        "taskStatus": {
          "const": "closed"
        }
      },
      "required": [
        "taskStatus"
      ]
    },
    "then": {
      "properties": {
        "availability": {
          "const": "closed"
        }
      }
    },
    "else": {
      "properties": {
        "availability": {
          "enum": [
            "scheduled",
            "active",
            "expired"
          ]
        }
      }
    }
  }
]
```

## StudentTaskDraft

首次开始时间与有效截止由服务器固定。自然到期后草稿只读，自动收卷期间可标记autoSubmitPending。历史关闭任务的草稿保留只读。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `paperTitle` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `instructions` | string | 是 | 最短 `0`；最长 `10000` |
| `publishedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `taskStatus` | string | 是 | 取值 `["open","closed"]` |
| `questionCount` | integer | 是 | 最小 `1` |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `questions` | 数组＜[StudentQuestion](api-models.md#studentquestion)＞ | 是 | 最少项 `1` |
| `answers` | 数组＜[StudentAnswerView](api-models.md#studentanswerview)＞ | 是 | 最少项 `1` |
| `canStart` | boolean | 是 | 固定 `false` |
| `canSave` | boolean | 是 | 见引用模型及业务规则 |
| `canSubmit` | boolean | 是 | 见引用模型及业务规则 |
| `readOnly` | boolean | 是 | 见引用模型及业务规则 |
| `answerStatus` | string | 是 | 固定 `"draft"` |
| `startedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `savedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `opensAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 计划开放时间；省略或NULL表示从publishedAt立即开放。允许过去时间，不能因此在发布前作答。 |
| `closesAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 任务统一硬截止；省略或NULL表示无自动截止。两项均非空时必须晚于opensAt，首发时还须晚于锁内实际发布时间。与closedAt不同。 |
| `timeLimitMinutes` | [TaskTimeLimitMinutes](api-models.md#tasktimelimitminutes) | 是 | 见引用模型及业务规则 |
| `availability` | [TaskAvailability](api-models.md#taskavailability) | 是 | 见引用模型及业务规则 |
| `serverNow` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `effectiveDeadlineAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 首次开始固定的个人有效截止；统一截止与开始加个人时长中的较早者，未开始或不限时为空。 |
| `autoSubmitPending` | boolean | 是 | 自然到期且已开始未完成收卷。仅表示等待服务器收卷，不能视作提交回执；教师提前结束草稿为false。 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "anyOf": [
        {
          "properties": {
            "availability": {
              "enum": [
                "scheduled",
                "expired",
                "closed"
              ]
            }
          },
          "required": [
            "availability"
          ]
        },
        {
          "properties": {
            "autoSubmitPending": {
              "const": true
            }
          },
          "required": [
            "autoSubmitPending"
          ]
        }
      ]
    },
    "then": {
      "properties": {
        "canSave": {
          "const": false
        },
        "canSubmit": {
          "const": false
        },
        "readOnly": {
          "const": true
        }
      }
    },
    "else": {
      "properties": {
        "canSave": {
          "const": true
        },
        "canSubmit": {
          "const": true
        },
        "readOnly": {
          "const": false
        }
      }
    }
  },
  {
    "if": {
      "properties": {
        "taskStatus": {
          "const": "closed"
        }
      },
      "required": [
        "taskStatus"
      ]
    },
    "then": {
      "properties": {
        "availability": {
          "const": "closed"
        }
      }
    },
    "else": {
      "properties": {
        "availability": {
          "enum": [
            "scheduled",
            "active",
            "expired"
          ]
        }
      }
    }
  }
]
```

额外业务校验：

- 服务器检查任务开放状态和个人有效截止，不能只看taskStatus=open；当前时间达到个人截止时禁止新的学生答案写入。
- availability是整项任务的阶段，个人限时到期不会使其他学生过期。
- 手动关闭未交草稿只读且不代交，autoSubmitPending=false；自然到期处理中只读且autoSubmitPending=true。

## StudentTaskSubmitted

已提交仅返回摘要、回执和只读状态；结构上不含questions/answers/score/教师反馈。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `taskStatus` | string | 是 | 取值 `["open","closed"]` |
| `answerStatus` | string | 是 | 固定 `"submitted"` |
| `receipt` | [StudentReceipt](api-models.md#studentreceipt) | 是 | 见引用模型及业务规则 |
| `canStart` | boolean | 是 | 固定 `false` |
| `canSave` | boolean | 是 | 固定 `false` |
| `canSubmit` | boolean | 是 | 固定 `false` |
| `readOnly` | boolean | 是 | 固定 `true` |
| `serverNow` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `availability` | [TaskAvailability](api-models.md#taskavailability) | 是 | 见引用模型及业务规则 |
| `effectiveDeadlineAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 首次开始固定的个人有效截止；统一截止与开始加个人时长中的较早者，未开始或不限时为空。 |
| `autoSubmitPending` | boolean | 是 | 固定 `false`；自然到期且已开始未完成收卷。仅表示等待服务器收卷，不能视作提交回执；教师提前结束草稿为false。 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "taskStatus": {
          "const": "closed"
        }
      },
      "required": [
        "taskStatus"
      ]
    },
    "then": {
      "properties": {
        "availability": {
          "const": "closed"
        }
      }
    },
    "else": {
      "properties": {
        "availability": {
          "enum": [
            "scheduled",
            "active",
            "expired"
          ]
        }
      }
    }
  }
]
```

## StudentTaskView

类型：[StudentTaskNotStarted](api-models.md#studenttasknotstarted) 或 [StudentTaskDraft](api-models.md#studenttaskdraft) 或 [StudentTaskSubmitted](api-models.md#studenttasksubmitted)。

分支依据：`answerStatus`。

## SaveStudentAnswerRequest

只保存当前题；不能提交分数、评语、用户身份或其他学生答案。答案形态须与本卷该题类型匹配。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerContent` | [AnswerValue](api-models.md#answervalue) | 是 | 见引用模型及业务规则 |
| `expectedVersion` | integer | 是 | 最小 `0`；首次保存0；已有记录使用读取版本 |

未知字段：拒绝。

## SavedStudentAnswer

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `answerContent` | [AnswerValue](api-models.md#answervalue) | 是 | 见引用模型及业务规则 |
| `version` | integer | 是 | 最小 `1` |
| `savedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## SubmitAnswersRequest

恰好覆盖本卷全部paperItemId；无记录题为0，重复/遗漏/额外题拒绝。已提交的合法重试不因旧版本或任务关闭而拒绝回执。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerVersions` | 数组＜object＞ | 是 | 最少项 `1`；最多项 `999` |

未知字段：拒绝。

内嵌字段 `answerVersions[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `version` | integer | 是 | 最小 `0` |

## EmptyStudentAnswerView

answerId为空当且仅当尚无数据库答案记录；虚拟空答案按题型生成且version=0。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `answerId` | null | 是 | 见引用模型及业务规则 |
| `answerContent` | [AnswerValue](api-models.md#answervalue) | 是 | 见引用模型及业务规则 |
| `version` | integer | 是 | 固定 `0` |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "version": {
          "const": 0
        }
      },
      "required": [
        "version"
      ]
    },
    "then": {
      "properties": {
        "answerId": {
          "type": "null"
        }
      }
    },
    "else": {
      "properties": {
        "answerId": {
          "$ref": "#/components/schemas/UUID"
        }
      }
    }
  }
]
```

## PublishTaskCreated

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `task` | [TeacherTaskDetail](api-models.md#teachertaskdetail) | 是 | 见引用模型及业务规则 |
| `replayed` | boolean | 是 | 固定 `false` |

未知字段：拒绝。

## PublishTaskReplayed

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `task` | [TeacherTaskDetail](api-models.md#teachertaskdetail) | 是 | 见引用模型及业务规则 |
| `replayed` | boolean | 是 | 固定 `true` |

未知字段：拒绝。

## ImportContentBlock

类型：[TextBlock](api-models.md#textblock) 或 [ImportImageBlock](api-models.md#importimageblock)。

分支依据：`type`。

## ImportContentBlocks

类型：数组＜[ImportContentBlock](api-models.md#importcontentblock)＞。最少项 `1`；最多项 `200`。

## ImportImageBlock

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `type` | string | 是 | 固定 `"image"` |
| `assetPath` | string | 是 | 最长 `255`；格式规则 `"^assets/[^/\\\\:]+\\.([pP][nN][gG]\|[jJ][pP][gG]\|[jJ][pP][eE][gG]\|[wW][eE][bB][pP])$"` |
| `alt` | string | 否 | 最长 `300` |

未知字段：拒绝。

## ImportOption

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | string | 是 | 最短 `1`；最长 `16`；格式规则 `"^[A-Za-z0-9_-]+$"` |
| `content` | [ImportContentBlocks](api-models.md#importcontentblocks) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportMapping

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `importKey` | string | 是 | 最短 `1`；最长 `100`；格式规则 `"^(?=.*\\S)[^\\u0000-\\u001F\\u007F]+$"` |
| `sourceNumber` | string | 否 | 最短 `1`；最长 `100`；格式规则 `"^(?=.*\\S)[^\\u0000-\\u001F\\u007F]+$"` |
| `questionId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `importId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `packageId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `replayed` | boolean | 是 | 固定 `true` |
| `questionCount` | integer | 是 | 最小 `1`；最大 `100` |
| `mediaCount` | integer | 是 | 最小 `0`；最大 `400` |
| `createdQuestionCount` | integer | 是 | 固定 `0`；最小 `0`；最大 `100` |
| `createdMediaCount` | integer | 是 | 固定 `0`；最小 `0`；最大 `400` |
| `items` | 数组＜[QuestionImportMapping](api-models.md#questionimportmapping)＞ | 是 | 最少项 `1`；最多项 `100` |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportUploadRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `file` | string | 是 | 格式 `"binary"`；标准 ZIP，最多50 MiB；只接受这一个字段。 |

未知字段：拒绝。

## TaskAvailability

服务器以同一次serverNow计算：closed优先，其后closesAt<=now为expired、opensAt>now为scheduled，其余active。与持久status=open/closed不同；个人时长到期不使整项任务expired。

类型：string。取值 `["scheduled","active","expired","closed"]`。

## TaskTimeLimitMinutes

可空正整数分钟，NULL表示不限个人时长；本轮只保存配置，个人实际计时随A49—A54接入。

类型：integer / null。最小 `1`；最大 `2147483647`。

## KnowledgeSourceRef

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `url` | string | 是 | 最短 `1`；最长 `2000`；格式规则 `"^https?://[^\\s]+$"` |
| `location` | string | 是 | 最长 `200` |

未知字段：拒绝。

## KnowledgeBookNode

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `nodeType` | string | 是 | 固定 `"book"` |
| `parentId` | null | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `50`；格式规则 `"^[^\\s/\\\\]+$"` |
| `sortOrder` | integer | 是 | 最小 `1`；最大 `2147483647` |
| `status` | string | 是 | 取值 `["active","inactive"]` |
| `effectiveActive` | boolean | 是 | 自身和全部祖先均启用。 |
| `selectable` | boolean | 是 | 第四级且整条链启用，才允许新增选择。 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `50` |
| `publisher` | string | 是 | 最短 `1`；最长 `100` |
| `edition` | string | 是 | 最短 `1`；最长 `100` |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |
| `volume` | string | 是 | 取值 `["上册","下册","全一册"]` |

未知字段：拒绝。

## KnowledgeUnitNode

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `nodeType` | string | 是 | 固定 `"unit"` |
| `parentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `50`；格式规则 `"^[^\\s/\\\\]+$"` |
| `sortOrder` | integer | 是 | 最小 `1`；最大 `2147483647` |
| `status` | string | 是 | 取值 `["active","inactive"]` |
| `effectiveActive` | boolean | 是 | 自身和全部祖先均启用。 |
| `selectable` | boolean | 是 | 第四级且整条链启用，才允许新增选择。 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## KnowledgeLessonNode

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `nodeType` | string | 是 | 固定 `"lesson"` |
| `parentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `50`；格式规则 `"^[^\\s/\\\\]+$"` |
| `sortOrder` | integer | 是 | 最小 `1`；最大 `2147483647` |
| `status` | string | 是 | 取值 `["active","inactive"]` |
| `effectiveActive` | boolean | 是 | 自身和全部祖先均启用。 |
| `selectable` | boolean | 是 | 第四级且整条链启用，才允许新增选择。 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## KnowledgePointNode

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `nodeType` | string | 是 | 固定 `"point"` |
| `parentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `50`；格式规则 `"^[^\\s/\\\\]+$"` |
| `sortOrder` | integer | 是 | 最小 `1`；最大 `2147483647` |
| `status` | string | 是 | 取值 `["active","inactive"]` |
| `effectiveActive` | boolean | 是 | 自身和全部祖先均启用。 |
| `selectable` | boolean | 是 | 第四级且整条链启用，才允许新增选择。 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `contentScope` | string | 是 | 取值 `["textbook","textbook_extension","project_extension"]` |
| `description` | string | 是 | 最短 `1`；最长 `2000` |
| `boundary` | string / null | 是 | 最长 `2000` |
| `sourceRefs` | 数组＜[KnowledgeSourceRef](api-models.md#knowledgesourceref)＞ | 是 | 最多项 `20` |

未知字段：拒绝。

## KnowledgeNode

类型：[KnowledgeBookNode](api-models.md#knowledgebooknode) 或 [KnowledgeUnitNode](api-models.md#knowledgeunitnode) 或 [KnowledgeLessonNode](api-models.md#knowledgelessonnode) 或 [KnowledgePointNode](api-models.md#knowledgepointnode)。

## KnowledgeNodeList

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[KnowledgeNode](api-models.md#knowledgenode)＞ | 是 | 见引用模型及业务规则 |
| `permissions` | [KnowledgePermissions](api-models.md#knowledgepermissions) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## KnowledgeGroups

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `books` | 数组＜[KnowledgeBookNode](api-models.md#knowledgebooknode)＞ | 是 | 项目不可重复 |
| `units` | 数组＜[KnowledgeUnitNode](api-models.md#knowledgeunitnode)＞ | 是 | 项目不可重复 |
| `lessons` | 数组＜[KnowledgeLessonNode](api-models.md#knowledgelessonnode)＞ | 是 | 项目不可重复 |
| `points` | 数组＜[KnowledgePointNode](api-models.md#knowledgepointnode)＞ | 是 | 项目不可重复 |

未知字段：拒绝。

## KnowledgeNodeCreateRequest

册书必须提供全部身份字段；非册书禁止身份字段。具体点必须提供contentScope和description，其余层禁止具体点字段。教师和编号由服务器确定。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `nodeType` | string | 是 | 取值 `["book","unit","lesson","point"]` |
| `parentId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `50`；格式规则 `"^[^\\s/\\\\]+$"` |
| `sortOrder` | integer | 否 | 默认 `1`；最小 `1`；最大 `2147483647` |
| `status` | string | 否 | 取值 `["active","inactive"]`；默认 `"active"` |
| `contentScope` | string 或 null | 否 | 见引用模型及业务规则 |
| `description` | string 或 null | 否 | 见引用模型及业务规则 |
| `boundary` | string / null 或 null | 否 | 见引用模型及业务规则 |
| `sourceRefs` | 数组＜[KnowledgeSourceRef](api-models.md#knowledgesourceref)＞ 或 null | 否 | 见引用模型及业务规则 |
| `subject` | string 或 null | 否 | 见引用模型及业务规则 |
| `publisher` | string 或 null | 否 | 见引用模型及业务规则 |
| `edition` | string 或 null | 否 | 见引用模型及业务规则 |
| `gradeLevel` | integer 或 null | 否 | 见引用模型及业务规则 |
| `volume` | string 或 null | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "nodeType": {
          "const": "book"
        }
      },
      "required": [
        "nodeType"
      ]
    },
    "then": {
      "required": [
        "subject",
        "publisher",
        "edition",
        "gradeLevel",
        "volume"
      ],
      "properties": {
        "parentId": {
          "type": "null"
        },
        "subject": {
          "type": "string",
          "minLength": 1,
          "maxLength": 50
        },
        "publisher": {
          "type": "string",
          "minLength": 1,
          "maxLength": 100
        },
        "edition": {
          "type": "string",
          "minLength": 1,
          "maxLength": 100
        },
        "gradeLevel": {
          "type": "integer",
          "minimum": 1,
          "maximum": 12
        },
        "volume": {
          "type": "string",
          "enum": [
            "上册",
            "下册",
            "全一册"
          ]
        }
      }
    },
    "else": {
      "properties": {
        "parentId": {
          "$ref": "#/components/schemas/UUID"
        },
        "subject": {
          "type": "null"
        },
        "publisher": {
          "type": "null"
        },
        "edition": {
          "type": "null"
        },
        "gradeLevel": {
          "type": "null"
        },
        "volume": {
          "type": "null"
        }
      }
    }
  },
  {
    "if": {
      "properties": {
        "nodeType": {
          "const": "point"
        }
      },
      "required": [
        "nodeType"
      ]
    },
    "then": {
      "required": [
        "contentScope",
        "description"
      ],
      "properties": {
        "contentScope": {
          "type": "string",
          "enum": [
            "textbook",
            "textbook_extension",
            "project_extension"
          ]
        },
        "description": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        }
      }
    },
    "else": {
      "properties": {
        "contentScope": {
          "type": "null"
        },
        "description": {
          "type": "null"
        },
        "boundary": {
          "type": "null"
        },
        "sourceRefs": {
          "type": "null"
        }
      }
    }
  }
]
```

## KnowledgeNodePatchRequest

完整保存可变字段；点必须带contentScope和description。身份、类型、上级不可修改。停用不释放名称，目录不提供删除。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `50`；格式规则 `"^[^\\s/\\\\]+$"` |
| `sortOrder` | integer | 否 | 默认 `1`；最小 `1`；最大 `2147483647` |
| `status` | string | 否 | 取值 `["active","inactive"]`；默认 `"active"` |
| `contentScope` | string 或 null | 否 | 见引用模型及业务规则 |
| `description` | string 或 null | 否 | 见引用模型及业务规则 |
| `boundary` | string / null 或 null | 否 | 见引用模型及业务规则 |
| `sourceRefs` | 数组＜[KnowledgeSourceRef](api-models.md#knowledgesourceref)＞ 或 null | 否 | 见引用模型及业务规则 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## SingleQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"single"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `1`；最长 `16` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## SinglePaperQuestionWriteContent

仅已有legacy卷内项可传空编号并保留自身旧快照；新增项或更换选择必须1—20点。只写本卷快照，不回写题库。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"single"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `1`；最长 `16` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |

未知字段：拒绝。

## SinglePaperQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"single"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `1`；最长 `16` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；冻结快照标签；旧无编号快照允许保留原名称中的空白，前端只在显示时去空白，不改写历史数据。新目录名称严格无空白。 |

未知字段：拒绝。

## MultipleQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"multiple"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复 |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## MultiplePaperQuestionWriteContent

仅已有legacy卷内项可传空编号并保留自身旧快照；新增项或更换选择必须1—20点。只写本卷快照，不回写题库。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"multiple"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复 |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |

未知字段：拒绝。

## MultiplePaperQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"multiple"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复 |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；冻结快照标签；旧无编号快照允许保留原名称中的空白，前端只在显示时去空白，不改写历史数据。新目录名称严格无空白。 |

未知字段：拒绝。

## JudgeQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"judge"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 取值 `["true","false"]` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## JudgePaperQuestionWriteContent

仅已有legacy卷内项可传空编号并保留自身旧快照；新增项或更换选择必须1—20点。只写本卷快照，不回写题库。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"judge"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 取值 `["true","false"]` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |

未知字段：拒绝。

## JudgePaperQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"judge"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 取值 `["true","false"]` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；冻结快照标签；旧无编号快照允许保留原名称中的空白，前端只在显示时去空白，不改写历史数据。新目录名称严格无空白。 |

未知字段：拒绝。

## BlankQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"blank"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 最小 `1`；最大 `999` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `999` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## BlankPaperQuestionWriteContent

仅已有legacy卷内项可传空编号并保留自身旧快照；新增项或更换选择必须1—20点。只写本卷快照，不回写题库。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"blank"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 最小 `1`；最大 `999` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `999` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |

未知字段：拒绝。

## BlankPaperQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"blank"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 最小 `1`；最大 `999` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `999` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；冻结快照标签；旧无编号快照允许保留原名称中的空白，前端只在显示时去空白，不改写历史数据。新目录名称严格无空白。 |

未知字段：拒绝。

## EssayQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"essay"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `0`；最长 `20000` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## EssayPaperQuestionWriteContent

仅已有legacy卷内项可传空编号并保留自身旧快照；新增项或更换选择必须1—20点。只写本卷快照，不回写题库。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"essay"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `0`；最长 `20000` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |

未知字段：拒绝。

## EssayPaperQuestionContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"essay"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `0`；最长 `20000` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复；仅第四级知识点的稳定编号；必填，拒绝重复，整体替换所选集合。 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 仅返回 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；冻结快照标签；旧无编号快照允许保留原名称中的空白，前端只在显示时去空白，不改写历史数据。新目录名称严格无空白。 |

未知字段：拒绝。

## QuestionWriteContent

类型：[SingleQuestionWriteContent](api-models.md#singlequestionwritecontent) 或 [MultipleQuestionWriteContent](api-models.md#multiplequestionwritecontent) 或 [JudgeQuestionWriteContent](api-models.md#judgequestionwritecontent) 或 [BlankQuestionWriteContent](api-models.md#blankquestionwritecontent) 或 [EssayQuestionWriteContent](api-models.md#essayquestionwritecontent)。

分支依据：`questionType`。

## PaperQuestionWriteContent

类型：[SinglePaperQuestionWriteContent](api-models.md#singlepaperquestionwritecontent) 或 [MultiplePaperQuestionWriteContent](api-models.md#multiplepaperquestionwritecontent) 或 [JudgePaperQuestionWriteContent](api-models.md#judgepaperquestionwritecontent) 或 [BlankPaperQuestionWriteContent](api-models.md#blankpaperquestionwritecontent) 或 [EssayPaperQuestionWriteContent](api-models.md#essaypaperquestionwritecontent)。

分支依据：`questionType`。

## PaperQuestionContent

类型：[SinglePaperQuestionContent](api-models.md#singlepaperquestioncontent) 或 [MultiplePaperQuestionContent](api-models.md#multiplepaperquestioncontent) 或 [JudgePaperQuestionContent](api-models.md#judgepaperquestioncontent) 或 [BlankPaperQuestionContent](api-models.md#blankpaperquestioncontent) 或 [EssayPaperQuestionContent](api-models.md#essaypaperquestioncontent)。

分支依据：`questionType`。

## KnowledgePermissions

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `canManage` | boolean | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## KnowledgeQuestionCounts

题库题目按编号去重；total等于active与archived之和，不含卷内历史副本。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `active` | integer | 是 | 最小 `0` |
| `archived` | integer | 是 | 最小 `0` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## KnowledgeNodeUsage

所有字段来自同一读取快照。asOf是查看时统计，不是冻结关联数量的令牌；nodeUpdatedAt仅用于目录编辑并发保护。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `nodeId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `nodeUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `coveredPointCount` | integer | 是 | 最小 `0`；本点自身或该节点的全部后代具体点，含停用。 |
| `selectablePointCount` | integer | 是 | 最小 `0`；覆盖点中自身及全部祖先启用的数量。 |
| `myQuestions` | [KnowledgeQuestionCounts](api-models.md#knowledgequestioncounts) | 是 | 见引用模型及业务规则 |
| `catalogQuestions` | [KnowledgeQuestionCounts](api-models.md#knowledgequestioncounts) 或 null | 是 | 仅维护教师返回全库汇总；普通教师固定null。不返回其他教师题目编号或内容。 |

未知字段：拒绝。

## DraftQuestionOption

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | string | 是 | 最短 `1`；最长 `16`；格式规则 `"^[A-Za-z0-9_-]+$"` |
| `content` | 数组＜[ContentBlock](api-models.md#contentblock)＞ | 否 | 最多项 `200` |

未知字段：拒绝。

## DraftQuestionWriteContent

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | [QuestionType](api-models.md#questiontype) 或 null | 否 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | 数组＜[ContentBlock](api-models.md#contentblock)＞ | 否 | 最多项 `200` |
| `options` | 数组＜[DraftQuestionOption](api-models.md#draftquestionoption)＞ | 否 | 最多项 `20` |
| `blankCount` | integer / null | 否 | 最小 `0`；最大 `999` |
| `referenceAnswer` | string 或 数组＜string＞ 或 null | 否 | 见引用模型及业务规则 |
| `rubric` | string | 否 | 最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 否 | 最少项 `0`；最多项 `20`；项目不可重复 |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## DraftQuestionContent

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | [QuestionType](api-models.md#questiontype) 或 null | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | 数组＜[ContentBlock](api-models.md#contentblock)＞ | 是 | 最多项 `200` |
| `options` | 数组＜[DraftQuestionOption](api-models.md#draftquestionoption)＞ | 是 | 最多项 `20` |
| `blankCount` | integer / null | 是 | 最小 `0`；最大 `999` |
| `referenceAnswer` | string 或 数组＜string＞ 或 null | 是 | 见引用模型及业务规则 |
| `rubric` | string | 是 | 最长 `10000` |
| `knowledgePointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复 |
| `knowledgeGroups` | [KnowledgeGroups](api-models.md#knowledgegroups) | 是 | 见引用模型及业务规则 |
| `knowledgeTags` | 数组＜string＞ | 是 | 项目不可重复；仅返回；服务器按四层生成的独立名称列表；同名仅兼容显示去重，不用于保存、筛选或统计。无空白，不拼接路径，不设旧的20标签总数上限。 |
| `explanation` | string | 否 | 最短 `1`；最长 `10000`；可选解题解析。仅在非空时返回，不参与题目必填校验和内容哈希。 |

未知字段：拒绝。

## DraftQuestionCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 固定 `"draft"` |
| `content` | [DraftQuestionWriteContent](api-models.md#draftquestionwritecontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) 或 null | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## ActiveQuestionCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [QuestionWriteContent](api-models.md#questionwritecontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `status` | string | 否 | 固定 `"active"`；默认 `"active"` |

未知字段：拒绝。

## QuestionCreateCommand

类型：[ActiveQuestionCreateRequest](api-models.md#activequestioncreaterequest) 或 [DraftQuestionCreateRequest](api-models.md#draftquestioncreaterequest)。

## DraftQuestionUpdateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [DraftQuestionWriteContent](api-models.md#draftquestionwritecontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) 或 null | 否 | 见引用模型及业务规则 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `qualityReview` | [RecognitionQualityReviewRequest](api-models.md#recognitionqualityreviewrequest) 或 null | 否 | 历史识题质量核对命令，当前归档。提交非空核对命令返回503 RECOGNITION_ARCHIVED。手工编辑草稿时省略此字段。 |
| `knowledgeMatchingReview` | [QuestionKnowledgeMatchingReview](api-models.md#questionknowledgematchingreview) | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionSaveCommand

服务器读取实际状态后选用校验；草稿可不完整，active仍须完整。客户端不得在更新中改变状态。

类型：[QuestionUpdateRequest](api-models.md#questionupdaterequest) 或 [DraftQuestionUpdateRequest](api-models.md#draftquestionupdaterequest)。

## DraftQuestionDetail

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `content` | [DraftQuestionContent](api-models.md#draftquestioncontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) 或 null | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 固定 `"draft"` |
| `createdBy` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 项目不可重复 |
| `recognition` | [QuestionRecognitionContext](api-models.md#questionrecognitioncontext) | 否 | 历史识题来源模型，归档期间A07省略此可选字段；数据库中的来源和历史质量记录仍保留。 |
| `confirmedBy` | [UUID](api-models.md#uuid) | 否 | 见引用模型及业务规则 |
| `confirmedAt` | [Timestamp](api-models.md#timestamp) | 否 | 见引用模型及业务规则 |
| `importMatching` | [QuestionImportMatchingContext](api-models.md#questionimportmatchingcontext) | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionReadDetail

类型：[QuestionDetail](api-models.md#questiondetail) 或 [DraftQuestionDetail](api-models.md#draftquestiondetail)。

## QuestionDeleteResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `deleted` | boolean | 是 | 固定 `true` |

未知字段：拒绝。

## KnowledgeSuggestion

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `pointId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `100` |
| `reason` | string | 是 | 见引用模型及业务规则 |
| `evidence` | string | 是 | 见引用模型及业务规则 |
| `evidenceSource` | string | 否 | 取值 `["printed_text","visual_observation"]` |
| `observationId` | string | 否 | 见引用模型及业务规则 |
| `evidenceId` | string | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognizedQuestionResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [DraftQuestionWriteContent](api-models.md#draftquestionwritecontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognitionItem

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `itemKey` | string | 是 | 最短 `1`；最长 `100` |
| `fileId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `fileName` | string | 是 | 最短 `1`；最长 `255` |
| `status` | string | 是 | 取值 `["pending","running","succeeded","failed","discarded"]` |
| `questionId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `sourceUrl` | string | 是 | 见引用模型及业务规则 |
| `originalResult` | object 或 null | 是 | 见引用模型及业务规则 |
| `latestResult` | [RecognizedQuestionResult](api-models.md#recognizedquestionresult) 或 null | 是 | 见引用模型及业务规则 |
| `suggestions` | 数组＜[KnowledgeSuggestion](api-models.md#knowledgesuggestion)＞ | 是 | 最多项 `20` |
| `warnings` | 数组＜string＞ | 是 | 见引用模型及业务规则 |
| `error` | object 或 null | 是 | 见引用模型及业务规则 |
| `answerSource` | string 或 null | 是 | 见引用模型及业务规则 |
| `basedOnUpdatedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `visualObservations` | 数组＜[RecognitionVisualObservation](api-models.md#recognitionvisualobservation)＞ | 是 | 最多项 `20` |
| `knowledgeDiagnostics` | [RecognitionKnowledgeDiagnostics](api-models.md#recognitionknowledgediagnostics) 或 null | 是 | 见引用模型及业务规则 |
| `lastRecognitionResult` | object 或 null | 是 | 见引用模型及业务规则 |
| `quality` | [RecognitionQuality](api-models.md#recognitionquality) 或 null | 否 | 见引用模型及业务规则 |
| `suggestedQuality` | [RecognitionQuality](api-models.md#recognitionquality) 或 null | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionRecognitionContext

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `itemKey` | string | 是 | 最短 `1`；最长 `100` |
| `fileId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `fileName` | string | 是 | 最短 `1`；最长 `255` |
| `status` | string | 是 | 取值 `["pending","running","succeeded","failed","discarded"]` |
| `questionId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `sourceUrl` | string | 是 | 见引用模型及业务规则 |
| `originalResult` | object 或 null | 是 | 见引用模型及业务规则 |
| `latestResult` | [RecognizedQuestionResult](api-models.md#recognizedquestionresult) 或 null | 是 | 见引用模型及业务规则 |
| `suggestions` | 数组＜[KnowledgeSuggestion](api-models.md#knowledgesuggestion)＞ | 是 | 最多项 `20` |
| `warnings` | 数组＜string＞ | 是 | 见引用模型及业务规则 |
| `error` | object 或 null | 是 | 见引用模型及业务规则 |
| `answerSource` | string 或 null | 是 | 见引用模型及业务规则 |
| `basedOnUpdatedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `visualObservations` | 数组＜[RecognitionVisualObservation](api-models.md#recognitionvisualobservation)＞ | 是 | 最多项 `20` |
| `knowledgeDiagnostics` | [RecognitionKnowledgeDiagnostics](api-models.md#recognitionknowledgediagnostics) 或 null | 是 | 见引用模型及业务规则 |
| `lastRecognitionResult` | object 或 null | 是 | 见引用模型及业务规则 |
| `quality` | [RecognitionQuality](api-models.md#recognitionquality) 或 null | 否 | 见引用模型及业务规则 |
| `suggestedQuality` | [RecognitionQuality](api-models.md#recognitionquality) 或 null | 否 | 见引用模型及业务规则 |
| `jobId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognitionJobSummary

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["queued","running","completed","partially_failed","failed"]` |
| `totalImages` | integer | 是 | 最小 `0` |
| `succeededImages` | integer | 是 | 最小 `0` |
| `failedImages` | integer | 是 | 最小 `0` |
| `discardedImages` | integer | 是 | 最小 `0` |
| `draftCount` | integer | 是 | 最小 `0` |
| `activeCount` | integer | 是 | 最小 `0` |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognitionServiceState

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `configured` | boolean | 是 | 见引用模型及业务规则 |
| `model` | string | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognitionJobDetail

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["queued","running","completed","partially_failed","failed"]` |
| `totalImages` | integer | 是 | 最小 `0` |
| `succeededImages` | integer | 是 | 最小 `0` |
| `failedImages` | integer | 是 | 最小 `0` |
| `discardedImages` | integer | 是 | 最小 `0` |
| `draftCount` | integer | 是 | 最小 `0` |
| `activeCount` | integer | 是 | 最小 `0` |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `runId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `runKind` | string | 是 | 取值 `["initial","retry_failed","recognize","knowledge","quality"]` |
| `service` | [RecognitionServiceState](api-models.md#recognitionservicestate) | 是 | 见引用模型及业务规则 |
| `items` | 数组＜[RecognitionItem](api-models.md#recognitionitem)＞ | 是 | 最少项 `1`；最多项 `10` |

未知字段：拒绝。

## RecognitionJobPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[RecognitionJobSummary](api-models.md#recognitionjobsummary)＞ | 是 | 见引用模型及业务规则 |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `service` | [RecognitionServiceState](api-models.md#recognitionservicestate) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognitionUploadRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `files` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `10` |

未知字段：拒绝。

## RecognitionRunRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `mode` | string | 是 | 取值 `["retry_failed","recognize","knowledge","quality"]` |
| `itemKeys` | array / null | 否 | 最少项 `1`；最多项 `10`；项目不可重复；省略时retry_failed选失败项，其他模式选全部非丢弃项；knowledge要求已有题目。 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognitionVisualObservation

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | string | 是 | 最短 `1`；最长 `64` |
| `location` | string | 是 | 格式规则 `"^(stem\|option:[A-Za-z0-9_-]{1,16})$"` |
| `text` | string | 是 | 最短 `1`；最长 `2000` |
| `mediaIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `4` |

未知字段：拒绝。

## RecognitionKnowledgeDiagnostics

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `candidateCount` | integer | 是 | 最小 `0`；最大 `20` |
| `candidates` | 数组＜object＞ | 是 | 最多项 `20` |
| `rawResult` | 结构约束 或 null | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["completed","no_candidates","unavailable","invalid_response"]` |
| `rejected` | 数组＜object＞ | 是 | 最多项 `20` |
| `anchors` | 数组＜object＞ | 否 | 最多项 `60` |

未知字段：拒绝。

内嵌字段 `candidates[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `pointId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `100` |
| `lesson` | string | 是 | 最短 `1`；最长 `100` |

内嵌字段 `rejected[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `index` | integer | 是 | 最小 `0`；最大 `19` |
| `code` | string | 是 | 见引用模型及业务规则 |
| `message` | string | 是 | 见引用模型及业务规则 |

内嵌字段 `anchors[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | string | 是 | 见引用模型及业务规则 |
| `source` | string | 是 | 取值 `["printed_text","visual_observation"]` |
| `text` | string | 是 | 最长 `1000` |
| `observationId` | string | 否 | 见引用模型及业务规则 |

## RecognitionQualityResolution

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `actorId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `at` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `note` | string | 是 | 最长 `1000` |
| `kind` | string | 是 | 取值 `["teacher_verified"]` |
| `contentHash` | string | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognitionQualityIssue

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `code` | string | 是 | 见引用模型及业务规则 |
| `field` | string | 是 | 最长 `250` |
| `location` | string | 是 | 见引用模型及业务规则 |
| `message` | string | 是 | 最长 `1500` |
| `severity` | string | 是 | 取值 `["blocking","warning"]` |
| `requiresEdit` | boolean | 是 | 见引用模型及业务规则 |
| `state` | string | 是 | 取值 `["open","resolved","acknowledged"]` |
| `source` | string | 是 | 取值 `["rule","model","system"]` |
| `regionIds` | 数组＜string＞ | 是 | 最多项 `8` |
| `resolution` | [RecognitionQualityResolution](api-models.md#recognitionqualityresolution) 或 null | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## RecognitionQualityRegion

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | string | 是 | 见引用模型及业务规则 |
| `label` | string | 是 | 见引用模型及业务规则 |
| `location` | string | 是 | 见引用模型及业务规则 |
| `kind` | string | 是 | 取值 `["image","text","candidate"]` |
| `field` | string | 否 | 见引用模型及业务规则 |
| `blockIndex` | integer | 否 | 最小 `0`；最大 `199` |
| `bbox` | 数组＜number＞ | 否 | 最少项 `4`；最多项 `4` |
| `mediaIds` | 数组＜[UUID](api-models.md#uuid)＞ | 否 | 最多项 `4` |

未知字段：拒绝。

## RecognitionQualityAttempt

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `attempt` | integer | 是 | 最小 `0`；最大 `2` |
| `stage` | string | 是 | 取值 `["review","repair"]` |
| `outcome` | string | 是 | 取值 `["passed","issues","invalid","unavailable"]` |
| `changes` | 数组＜string＞ | 否 | 最多项 `20` |
| `message` | string | 否 | 最长 `1500` |

未知字段：拒绝。

## RecognitionQuality

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `version` | integer | 是 | 固定 `1` |
| `revision` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["pending","needs_review","checked"]` |
| `contentHash` | string | 是 | 格式规则 `"^[0-9a-f]{64}$"` |
| `reviewedContentHash` | string 或 null | 是 | 见引用模型及业务规则 |
| `issues` | 数组＜[RecognitionQualityIssue](api-models.md#recognitionqualityissue)＞ | 是 | 最多项 `60` |
| `regions` | 数组＜[RecognitionQualityRegion](api-models.md#recognitionqualityregion)＞ | 是 | 最多项 `60` |
| `attempts` | 数组＜[RecognitionQualityAttempt](api-models.md#recognitionqualityattempt)＞ | 是 | 最多项 `6` |
| `reviewedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `sourceResolution` | object | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

内嵌字段 `sourceResolution`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `actorId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `at` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `note` | string | 是 | 见引用模型及业务规则 |
| `contentHash` | string | 是 | 见引用模型及业务规则 |

## RecognitionQualityReviewRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `expectedRevision` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `issueIds` | 数组＜[UUID](api-models.md#uuid)＞ | 否 | 最多项 `60`；项目不可重复 |
| `confirmSource` | boolean | 否 | 见引用模型及业务规则 |
| `note` | string | 否 | 最长 `1000` |

未知字段：拒绝。

## LearningClass

授权范围内当前班级，或本人发布任务中的历史班级。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9`；格式规则 `"^\\d{4}-\\d{4}$"` |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |

未知字段：拒绝。

## LearningClassOption

授权范围内当前班级，或本人发布任务中的历史班级。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9`；格式规则 `"^\\d{4}-\\d{4}$"` |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |
| `current` | boolean | 是 | 见引用模型及业务规则 |
| `historical` | boolean | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## LearningStudent

同一studentId去重。当前资料仅在现行可见关系成立时读取；否则显示最近一次本人任务的身份快照。历史班级、最近任务时间和学科始终来自本人发布记录，不公开登录名或维护字段。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `number` | string | 是 | 最短 `1`；最长 `32` |
| `identitySource` | string | 是 | 取值 `["current","history"]` |
| `currentClass` | [LearningClass](api-models.md#learningclass) 或 null | 是 | 见引用模型及业务规则 |
| `historicalClass` | [LearningClass](api-models.md#learningclass) 或 null | 是 | 见引用模型及业务规则 |
| `lastTaskAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `lastSubject` | string 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## LearningStudentPage

列表按展示学号COLLATE C、studentId升序。班级选项不受关键词、班级筛选和分页缩小；学科选项来自本人全部历史发布试卷。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[LearningStudent](api-models.md#learningstudent)＞ | 是 | 最多项 `100` |
| `classes` | 数组＜[LearningClassOption](api-models.md#learningclassoption)＞ | 是 | 见引用模型及业务规则 |
| `subjects` | 数组＜string＞ | 是 | 项目不可重复 |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentLearningScope

只汇总本人发布任务，按学科精确匹配与任务发布时间[from,to)限定。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `from` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `to` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentLearningStats

全筛选范围而非当前明细页。assigned=total；pending=submitted-graded。平均每次得分率按完整正式已阅任务等权，先Decimal计算再四舍五入到两位小数；无人完整已阅则为空。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `assigned` | integer | 是 | 最小 `0` |
| `submitted` | integer | 是 | 最小 `0` |
| `pending` | integer | 是 | 最小 `0` |
| `graded` | integer | 是 | 最小 `0` |
| `averageRate` | number 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentKnowledgeCoverage

以已提交且有正式分数的逐题作答去重统计；旧无完整标准编号及四层快照者计入未归类，不从当前题库回填。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `gradedAnswers` | integer | 是 | 最小 `0` |
| `classifiedAnswers` | integer | 是 | 最小 `0` |
| `unclassifiedAnswers` | integer | 是 | 最小 `0` |
| `unclassifiedTasks` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## StudentKnowledgePerformance

按冻结节点编号聚合。多知识点题分别进入各点；祖先按answerId去重。名称采用范围内最近任务的冻结节点；不查询当前目录替代历史。rate=scoreSum/fullScoreSum*100，先十进制计算后四舍五入到两位。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `nodeId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `nodeType` | string | 是 | 取值 `["book","unit","lesson","point"]` |
| `parentId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `sortOrder` | integer | 是 | 最小 `1` |
| `scoreSum` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `fullScoreSum` | number | 是 | 大于 `0`；步长 `0.01` |
| `rate` | number | 是 | 最小 `0`；最大 `100`；步长 `0.01` |
| `answerCount` | integer | 是 | 最小 `1` |
| `taskCount` | integer | 是 | 最小 `1` |

未知字段：拒绝。

## StudentLearningTask

仅整卷完整正式已阅时返回totalScore与scoreRate；未交或部分阅卷保持空值，不能将待阅当0。不会返回未提交答案、answerId或评分草稿；已交核查另用A42/A43。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `paperId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperTitle` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `publishedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `student` | [StudentSnapshot](api-models.md#studentsnapshot) | 是 | 见引用模型及业务规则 |
| `answerStatus` | string | 是 | 取值 `["not_started","draft","submitted"]` |
| `gradingStatus` | string | 是 | 取值 `["not_submitted","pending","graded"]` |
| `submittedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `questionCount` | integer | 是 | 最小 `1` |
| `gradedCount` | integer | 是 | 最小 `0` |
| `fullScore` | number | 是 | 大于 `0`；步长 `0.01` |
| `totalScore` | [TotalScore](api-models.md#totalscore) 或 null | 是 | 见引用模型及业务规则 |
| `scoreRate` | number 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentLearningRecentTask

完整已阅的单次任务成绩。零分有效，得分率按原卷得分除以满分后四舍五入到两位小数。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `publishedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `totalScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `fullScore` | number | 是 | 大于 `0`；步长 `0.01` |
| `scoreRate` | number | 是 | 最小 `0`；最大 `100`；步长 `0.01` |

未知字段：拒绝。

## StudentLearningRecent

同一学生、学科和日期范围内本人发布任务的近期成绩，排除待阅与未提交。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `averageRate` | number 或 null | 是 | 按最近最多 3 份完整已阅任务的原始得分率等权平均，最后四舍五入到两位小数。无完整已阅时为空。 |
| `items` | 数组＜[StudentLearningRecentTask](api-models.md#studentlearningrecenttask)＞ | 是 | 最多项 `6`；最近最多 6 份完整已阅任务，按发布时间倒序、taskId 升序。 |

未知字段：拒绝。

## StudentLearningRecentLossPoint

按卷内冻结知识快照汇总到具体知识点的近期失分。一道题关联多个考点时，各考点分别计入。无完整知识快照的作答不参与归类。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `nodeId` | [UUID](api-models.md#uuid) | 是 | knowledge 中具体知识点的 nodeId。 |
| `lossCount` | integer | 是 | 最小 `1`；归到该考点且有正式失分的作答题次。同一次作答在同一考点只计一次。 |
| `lostScore` | number | 是 | 大于 `0`；步长 `0.01`；该考点所有失分题次的满分减正式得分之和。 |

未知字段：拒绝。

## StudentLearningAnalysis

汇总和知识点覆盖完整筛选范围。items 按发布时间倒序、taskId 升序分页，原有趋势可使用该页数据并按时间正序绘制，未交或待阅为空值断点。recent 和 recentLossPoints 各自按需返回，使用同一筛选范围并独立于任务分页。所有业务数据共用一次读取快照，GET 不生成答案、评分或交卷。asOf 不作为跨请求版本。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `student` | [LearningStudent](api-models.md#learningstudent) | 是 | 见引用模型及业务规则 |
| `scope` | [StudentLearningScope](api-models.md#studentlearningscope) | 是 | 见引用模型及业务规则 |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `stats` | [StudentLearningStats](api-models.md#studentlearningstats) | 是 | 见引用模型及业务规则 |
| `knowledgeCoverage` | [StudentKnowledgeCoverage](api-models.md#studentknowledgecoverage) | 是 | 见引用模型及业务规则 |
| `knowledge` | 数组＜[StudentKnowledgePerformance](api-models.md#studentknowledgeperformance)＞ | 是 | 见引用模型及业务规则 |
| `items` | 数组＜[StudentLearningTask](api-models.md#studentlearningtask)＞ | 是 | 最多项 `100` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `recent` | [StudentLearningRecent](api-models.md#studentlearningrecent) | 否 | 选填的近期完整已阅成绩，独立于任务明细分页。 |
| `recentLossPoints` | 数组＜[StudentLearningRecentLossPoint](api-models.md#studentlearningrecentlosspoint)＞ | 否 | 最多项 `10`；仅请求 includeRecentLossPoints=true 时返回。先按交卷时间倒序、taskId 升序取筛选范围内最近 3 份至少有一题正式评分的已交答卷，再将其中正式失分的作答按考点汇总。按 lossCount 降序、lostScore 降序、nodeId 升序取前 10 个考点。无可归类的近期失分时返回空数组。 |

未知字段：拒绝。

## StudentKnowledgeAnswer

某个考点的一次正式提交作答摘要。原题、作答正文、参考答案和解析由 A43 按需返回。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskTitle` | string | 是 | 最短 `1`；最长 `200` |
| `submittedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1`；冻结答卷中的题号。 |
| `score` | [Score](api-models.md#score) 或 null | 是 | 正式得分。待阅为 null，正式 0 分为 0。 |
| `fullScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `hasAnswer` | boolean | 是 | 学生在提交的答卷中是否实际作答。 |

未知字段：拒绝。

## StudentKnowledgeAnswersPage

跨试卷按交卷时间倒序排列，同一答卷内按题号排列。列表与总数使用同一次读取。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[StudentKnowledgeAnswer](api-models.md#studentknowledgeanswer)＞ | 是 | 最多项 `100` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0`；筛选范围内符合条件的作答题次。 |
| `revision` | string | 是 | 格式规则 `"^[0-9a-f]{64}$"`；完整筛选结果按当前顺序计算的 SHA-256。分页改变时若完整结果相同，各页返回同一个 revision。匹配记录的顺序或返回内容变化时，该值随之变化。 |

未知字段：拒绝。

## MatchingQuestionCreateRequest

题面、答案及分值完整；不接受status或knowledgePointIds，服务器创建普通draft。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [MatchingQuestionWriteContent](api-models.md#matchingquestionwritecontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## MatchingJudgeQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"judge"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ImportContentBlocks](api-models.md#importcontentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[ImportOption](api-models.md#importoption)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 取值 `["true","false"]` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## MatchingQuestionWriteContent

类型：[MatchingSingleQuestionWriteContent](api-models.md#matchingsinglequestionwritecontent) 或 [MatchingMultipleQuestionWriteContent](api-models.md#matchingmultiplequestionwritecontent) 或 [MatchingJudgeQuestionWriteContent](api-models.md#matchingjudgequestionwritecontent) 或 [MatchingBlankQuestionWriteContent](api-models.md#matchingblankquestionwritecontent) 或 [MatchingEssayQuestionWriteContent](api-models.md#matchingessayquestionwritecontent)。

分支依据：`questionType`。

## MatchingSingleQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"single"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ImportContentBlocks](api-models.md#importcontentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[ImportOption](api-models.md#importoption)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `1`；最长 `16` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## MatchingPackageQuestion

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `importKey` | string | 是 | 最短 `1`；最长 `100`；格式规则 `"^(?=.*\\S)[^\\u0000-\\u001F\\u007F]+$"` |
| `sourceNumber` | string | 否 | 最短 `1`；最长 `100`；格式规则 `"^(?=.*\\S)[^\\u0000-\\u001F\\u007F]+$"` |
| `request` | [MatchingQuestionCreateRequest](api-models.md#matchingquestioncreaterequest) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## MatchingEssayQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"essay"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ImportContentBlocks](api-models.md#importcontentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[ImportOption](api-models.md#importoption)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | string | 是 | 最短 `0`；最长 `20000` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## MatchingMultipleQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"multiple"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ImportContentBlocks](api-models.md#importcontentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[ImportOption](api-models.md#importoption)＞ | 是 | 最少项 `2`；最多项 `20` |
| `blankCount` | integer | 是 | 固定 `0` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `20`；项目不可重复 |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## MatchingBlankQuestionWriteContent

题型内容；纯文本块和图片块必须有可显示内容。选项编号唯一，参考答案引用有效选项；填空参考数组长度等于blankCount；题干和选项不同图片合计不超过4张。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionType` | string | 是 | 固定 `"blank"` |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `stem` | [ImportContentBlocks](api-models.md#importcontentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[ImportOption](api-models.md#importoption)＞ | 是 | 默认 `[]`；最多项 `0` |
| `blankCount` | integer | 是 | 最小 `1`；最大 `999` |
| `referenceAnswer` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `999` |
| `rubric` | string | 是 | 最短 `0`；最长 `10000` |
| `explanation` | string | 否 | 最短 `0`；最长 `10000`；可选解题解析。省略保留原值，空字符串清除。不参与必填校验和内容哈希，也不写入评分说明。 |

未知字段：拒绝。

## QuestionMatchingImportPackage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `version` | integer | 是 | 固定 `3` |
| `packageId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `questions` | 数组＜[MatchingPackageQuestion](api-models.md#matchingpackagequestion)＞ | 是 | 最少项 `1`；最多项 `100` |

未知字段：拒绝。

## QuestionImportMatchingError

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `code` | string | 是 | 最短 `1`；最长 `100` |
| `message` | string | 是 | 最短 `1`；最长 `2000` |

未知字段：拒绝。

## QuestionImportMatchingSuggestion

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `knowledgePointId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `path` | 数组＜string＞ | 是 | 见引用模型及业务规则 |
| `reason` | string | 是 | 见引用模型及业务规则 |
| `evidence` | string | 是 | 见引用模型及业务规则 |
| `autoFillEligible` | boolean | 否 | 仅返回；服务端判断本条建议可预填。仅在纯文字题的每条当前建议均通过题面证据校验且本题无疑点时为 true。历史建议可省略此字段，留给教师核对。 |

未知字段：拒绝。

## QuestionImportMatchingBook

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 见引用模型及业务规则 |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |
| `volume` | string | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportJobSummary

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `packageId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `book` | [QuestionImportMatchingBook](api-models.md#questionimportmatchingbook) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["queued","running","completed","partially_failed","failed"]` |
| `runId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `runKind` | string | 是 | 取值 `["initial","retry_failed","rematch"]` |
| `questionCount` | integer | 是 | 最小 `0` |
| `mediaCount` | integer | 是 | 最小 `0` |
| `matchedCount` | integer | 是 | 最小 `0`；AI已正常处理的题数，包含返回疑点且无可靠建议的结果；教师确认后仍保留此事实。 |
| `failedCount` | integer | 是 | 最小 `0`；当前匹配运行失败项；教师手动确认不抹除AI失败事实。 |
| `draftCount` | integer | 是 | 最小 `0` |
| `activeCount` | integer | 是 | 最小 `0` |
| `discardedCount` | integer | 是 | 最小 `0` |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `error` | [QuestionImportMatchingError](api-models.md#questionimportmatchingerror) 或 null | 是 | 见引用模型及业务规则 |
| `matchingAvailable` | boolean | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportMatchingItem

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `importKey` | string | 是 | 最短 `1`；最长 `100` |
| `sourceNumber` | string 或 null | 是 | 见引用模型及业务规则 |
| `questionId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `questionStatus` | string / null | 是 | 取值 `["draft","active","archived",null]` |
| `status` | string | 是 | 取值 `["queued","running","matched","failed","discarded","confirmed"]` |
| `runId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `basedOnUpdatedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `suggestions` | 数组＜[QuestionImportMatchingSuggestion](api-models.md#questionimportmatchingsuggestion)＞ | 是 | 最多项 `20` |
| `warnings` | 数组＜string＞ | 是 | 见引用模型及业务规则 |
| `error` | [QuestionImportMatchingError](api-models.md#questionimportmatchingerror) 或 null | 是 | 见引用模型及业务规则 |
| `usage` | object | 是 | 顶层为当前轮已知用量；runs按runId保存最多101轮去重账本，totalCallCount/totalKnownTokens/hasUncertainUsage聚合历史，未知计费不伪造为0。 |
| `attemptCount` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## QuestionImportJobDetail

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `packageId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `book` | [QuestionImportMatchingBook](api-models.md#questionimportmatchingbook) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["queued","running","completed","partially_failed","failed"]` |
| `runId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `runKind` | string | 是 | 取值 `["initial","retry_failed","rematch"]` |
| `questionCount` | integer | 是 | 最小 `0` |
| `mediaCount` | integer | 是 | 最小 `0` |
| `matchedCount` | integer | 是 | 最小 `0`；AI已正常处理的题数，包含返回疑点且无可靠建议的结果；教师确认后仍保留此事实。 |
| `failedCount` | integer | 是 | 最小 `0`；当前匹配运行失败项；教师手动确认不抹除AI失败事实。 |
| `draftCount` | integer | 是 | 最小 `0` |
| `activeCount` | integer | 是 | 最小 `0` |
| `discardedCount` | integer | 是 | 最小 `0` |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `error` | [QuestionImportMatchingError](api-models.md#questionimportmatchingerror) 或 null | 是 | 见引用模型及业务规则 |
| `matchingAvailable` | boolean | 是 | 见引用模型及业务规则 |
| `items` | 数组＜[QuestionImportMatchingItem](api-models.md#questionimportmatchingitem)＞ | 是 | 最少项 `1`；最多项 `100` |
| `model` | string | 是 | 见引用模型及业务规则 |
| `promptVersion` | string | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportMatchingContext

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `jobId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `importKey` | string | 是 | 最短 `1`；最长 `100` |
| `sourceNumber` | string 或 null | 是 | 见引用模型及业务规则 |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `runId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `basedOnUpdatedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["queued","running","matched","failed","discarded","confirmed"]` |
| `suggestions` | 数组＜[QuestionImportMatchingSuggestion](api-models.md#questionimportmatchingsuggestion)＞ | 是 | 最多项 `20` |
| `warnings` | 数组＜string＞ | 是 | 见引用模型及业务规则 |
| `error` | [QuestionImportMatchingError](api-models.md#questionimportmatchingerror) 或 null | 是 | 见引用模型及业务规则 |
| `stale` | boolean | 是 | 见引用模型及业务规则 |
| `matchingAvailable` | boolean | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionKnowledgeMatchingReview

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `runId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `basedOnUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportJobCreated

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `job` | [QuestionImportJobDetail](api-models.md#questionimportjobdetail) | 是 | 见引用模型及业务规则 |
| `replayed` | boolean | 是 | 见引用模型及业务规则 |
| `createdQuestionCount` | integer | 是 | 最小 `0` |
| `createdMediaCount` | integer | 是 | 最小 `0` |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "replayed": {
          "const": true
        }
      }
    },
    "then": {
      "properties": {
        "createdQuestionCount": {
          "const": 0
        },
        "createdMediaCount": {
          "const": 0
        }
      }
    }
  }
]
```

## QuestionImportJobRunResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `job` | [QuestionImportJobDetail](api-models.md#questionimportjobdetail) | 是 | 见引用模型及业务规则 |
| `replayed` | boolean | 是 | 见引用模型及业务规则 |
| `acceptedRunId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportJobPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[QuestionImportJobSummary](api-models.md#questionimportjobsummary)＞ | 是 | 最多项 `100` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## QuestionImportJobUploadRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `file` | string | 是 | 格式 `"binary"` |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionImportJobRunRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `action` | string | 是 | 取值 `["retry_failed","rematch"]` |
| `importKeys` | 数组＜string＞ | 否 | 默认 `[]`；最少项 `0`；最多项 `100`；项目不可重复；省略或空数组表示全部当前可处理项；显式选中的题必须全部符合条件。 |

未知字段：拒绝。

## QuestionRespondentsPage

名单及总数使用同一次读取。按发布时班级名称、学号及学生任务编号稳定分页。option 分组的 scope.optionId 返回选项编号，其余分组返回 null。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `scope` | object | 是 | 见引用模型及业务规则 |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `items` | 数组＜object＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `readOnly` | boolean | 否 | 见引用模型及业务规则 |
| `publishedByName` | string | 否 | 最短 `0`；最长 `80` |

未知字段：拒绝。

内嵌字段 `scope`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `classId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `group` | string | 是 | 取值 `["option","answered","unanswered"]` |
| `optionId` | string 或 null | 是 | 见引用模型及业务规则 |

内嵌字段 `items[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 学生账号编号，用于打开该生的学生分析。姓名与学号仍是发布时快照。 |
| `name` | string | 是 | 最短 `1`；最长 `80`；发布时姓名 |
| `number` | string | 是 | 最短 `1`；最长 `32`；发布时学号 |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `className` | string | 是 | 最短 `1`；最长 `80` |

## LearningStudentClassPage

班级按所属学生的近期交卷份数合计降序，班内按学生的近期交卷份数降序。计入所选学科近90天本人任务的已提交答卷。交卷份数相同时，班级按学年倒序及年级、名称和编号升序，学生按展示学号和编号升序。total 为命中班级数，页内班级完整返回。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `groups` | 数组＜[LearningStudentGroup](api-models.md#learningstudentgroup)＞ | 是 | 最多项 `100` |
| `classes` | 数组＜[LearningClassOption](api-models.md#learningclassoption)＞ | 是 | 见引用模型及业务规则 |
| `subjects` | 数组＜string＞ | 是 | 项目不可重复 |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `subject` | string 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## LearningStudentGroup

当前可见学生归入当前班级，仅有历史权限的学生归入本人最近发布任务的快照班级。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `class` | [LearningClassOption](api-models.md#learningclassoption) | 是 | 见引用模型及业务规则 |
| `students` | 数组＜[LearningStudentCard](api-models.md#learningstudentcard)＞ | 是 | 最少项 `1` |

未知字段：拒绝。

## LearningStudentCard

教师本人发布任务范围内的学生身份和近期成绩。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `student` | [LearningStudent](api-models.md#learningstudent) | 是 | 见引用模型及业务规则 |
| `recent` | [LearningRecentScore](api-models.md#learningrecentscore) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## LearningRecentScore

完整已阅的试卷等权平均，四舍五入到两位小数。含零分。无完整已阅时得分率为空，按有已交任务、只有未交任务、无任务区分。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `scoreRate` | number 或 null | 是 | 见引用模型及业务规则 |
| `gradedCount` | integer | 是 | 最小 `0`；最大 `3` |
| `status` | string | 是 | 取值 `["graded","pending","unsubmitted","no_task"]` |

未知字段：拒绝。

## TeacherAccount

教师账号。不含密码。停用前可据此列出任教班级和未收卷或未批改完的任务。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"` |
| `status` | string | 是 | 取值 `["active","disabled"]` |
| `isAdmin` | boolean | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `teachingClassCount` | integer | 是 | 最小 `0` |
| `openTaskCount` | integer | 是 | 最小 `0` |
| `ungradedAttemptCount` | integer | 是 | 最小 `0` |
| `teachingClasses` | 数组＜object＞ | 是 | 最少项 `0` |
| `attentionTasks` | 数组＜object＞ | 是 | 最少项 `0` |

未知字段：拒绝。

内嵌字段 `teachingClasses[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `name` | string | 是 | 最短 `1`；最长 `80` |

内嵌字段 `attentionTasks[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `uncollected` | boolean | 是 | 见引用模型及业务规则 |
| `ungradedAttempts` | integer | 是 | 最小 `0` |

## TeacherAccountPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[TeacherAccount](api-models.md#teacheraccount)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## TeacherCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"` |
| `initialPassword` | string | 是 | 最短 `15`；最长 `128` |
| `isAdmin` | boolean | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## TeacherUpdateRequest

至少再提供姓名、状态或管理员标记之一。不能停用自己或取消自己的管理员身份，也不能移除最后一位在职管理员。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 否 | 最短 `1`；最长 `80` |
| `status` | string | 否 | 取值 `["active","disabled"]` |
| `isAdmin` | boolean | 否 | 见引用模型及业务规则 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## TeacherPasswordResetRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `newPassword` | string | 是 | 最短 `15`；最长 `128` |

未知字段：拒绝。

## TeacherPasswordResetResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `teacherId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `passwordChanged` | boolean | 是 | 固定 `true` |
| `sessionsRevoked` | boolean | 是 | 固定 `true` |

未知字段：拒绝。

## AuditLogEntry

管理操作记录。detail 不包含密码。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `actorId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `actorName` | string | 是 | 最短 `1`；最长 `80` |
| `action` | string | 是 | 最短 `1`；最长 `64` |
| `targetType` | string | 是 | 最短 `1`；最长 `32` |
| `targetId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `detail` | object | 是 | 见引用模型及业务规则 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## AuditLogPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[AuditLogEntry](api-models.md#auditlogentry)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## RolloverSummary

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `promotedClasses` | integer | 是 | 最小 `0` |
| `graduatedClasses` | integer | 是 | 最小 `0` |
| `createdClasses` | integer | 是 | 最小 `0` |
| `reusedClasses` | integer | 是 | 最小 `0` |
| `archivedClasses` | integer | 是 | 最小 `0` |
| `movingStudents` | integer | 是 | 最小 `0` |
| `membershipsEnded` | integer | 是 | 最小 `0` |
| `accountsDisabled` | integer | 是 | 最小 `0` |
| `skipped` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## RolloverPromotion

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `sourceClassId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceName` | string | 是 | 见引用模型及业务规则 |
| `sourceGradeLevel` | integer | 是 | 最小 `1`；最大 `5` |
| `sourceClassNumber` | integer | 是 | 最小 `1` |
| `schoolYear` | string | 是 | 见引用模型及业务规则 |
| `studentCount` | integer | 是 | 最小 `0` |
| `movingCount` | integer | 是 | 最小 `0` |
| `targetClassId` | string / null | 是 | 格式 `"uuid"` |
| `targetName` | string | 是 | 见引用模型及业务规则 |
| `targetGradeLevel` | integer | 是 | 最小 `2`；最大 `6` |
| `targetClassNumber` | integer | 是 | 最小 `1` |
| `targetYear` | string / null | 是 | 见引用模型及业务规则 |
| `targetAction` | string | 是 | 取值 `["create","reuse","blocked"]` |

未知字段：拒绝。

## RolloverGraduation

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `sourceClassId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceName` | string | 是 | 见引用模型及业务规则 |
| `gradeLevel` | integer | 是 | 最小 `6`；最大 `6` |
| `classNumber` | integer | 是 | 最小 `1` |
| `schoolYear` | string | 是 | 见引用模型及业务规则 |
| `studentCount` | integer | 是 | 最小 `0` |
| `disableCount` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## RolloverException

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `kind` | string | 是 | 见引用模型及业务规则 |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `className` | string | 是 | 见引用模型及业务规则 |
| `studentId` | string / null | 是 | 格式 `"uuid"` |
| `studentName` | string / null | 是 | 见引用模型及业务规则 |
| `reason` | string | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RolloverTaskWarning

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `classId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `className` | string | 是 | 见引用模型及业务规则 |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `6` |
| `kind` | string | 是 | 取值 `["open_tasks","graduate_open_tasks"]` |
| `openTaskCount` | integer | 是 | 最小 `1` |
| `message` | string | 是 | 见引用模型及业务规则 |
| `tasks` | 数组＜[RolloverOpenTask](api-models.md#rolloveropentask)＞ | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RolloverOpenTask

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 见引用模型及业务规则 |
| `unsubmittedCount` | integer | 是 | 最小 `1` |

未知字段：拒绝。

## RolloverPreviewRequest

空对象。POST 预览不接受筛选，也不写入。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |

未知字段：拒绝。

## RolloverConfirmRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `previewToken` | string | 是 | 最短 `64`；最长 `64`；格式规则 `"^[0-9a-f]{64}$"` |

未知字段：拒绝。

## RolloverPreview

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `sourceYear` | string / null | 是 | 见引用模型及业务规则 |
| `targetYear` | string / null | 是 | 见引用模型及业务规则 |
| `previewToken` | string | 是 | 格式规则 `"^[0-9a-f]{64}$"` |
| `nothingChanged` | boolean | 是 | 固定 `true` |
| `ambiguous` | boolean | 是 | 见引用模型及业务规则 |
| `note` | string | 是 | 见引用模型及业务规则 |
| `promotions` | 数组＜[RolloverPromotion](api-models.md#rolloverpromotion)＞ | 是 | 见引用模型及业务规则 |
| `graduations` | 数组＜[RolloverGraduation](api-models.md#rollovergraduation)＞ | 是 | 见引用模型及业务规则 |
| `exceptions` | 数组＜[RolloverException](api-models.md#rolloverexception)＞ | 是 | 见引用模型及业务规则 |
| `blocking` | boolean | 是 | 见引用模型及业务规则 |
| `blockingReasons` | 数组＜string＞ | 是 | 见引用模型及业务规则 |
| `taskWarnings` | 数组＜[RolloverTaskWarning](api-models.md#rollovertaskwarning)＞ | 是 | 见引用模型及业务规则 |
| `summary` | [RolloverSummary](api-models.md#rolloversummary) | 是 | 见引用模型及业务规则 |
| `confirmAllowed` | boolean | 是 | 见引用模型及业务规则 |
| `confirmBlockReason` | string / null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RolloverResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `operationId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceYear` | string / null | 是 | 见引用模型及业务规则 |
| `targetYear` | string / null | 是 | 见引用模型及业务规则 |
| `summary` | [RolloverSummary](api-models.md#rolloversummary) | 是 | 见引用模型及业务规则 |
| `nothingChanged` | boolean | 是 | 固定 `false` |

未知字段：拒绝。

## RolloverUndoState

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `allowed` | boolean | 是 | 见引用模型及业务规则 |
| `reason` | string / null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RolloverOperation

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `actorId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `actorName` | string | 是 | 见引用模型及业务规则 |
| `sourceYear` | string / null | 是 | 见引用模型及业务规则 |
| `targetYear` | string / null | 是 | 见引用模型及业务规则 |
| `summary` | [RolloverSummary](api-models.md#rolloversummary) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["applied","undone"]` |
| `undo` | [RolloverUndoState](api-models.md#rolloverundostate) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RolloverOperationPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[RolloverOperation](api-models.md#rolloveroperation)＞ | 是 | 见引用模型及业务规则 |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## RolloverUndoResult

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `operationId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `undoOperationId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceYear` | string / null | 是 | 见引用模型及业务规则 |
| `targetYear` | string / null | 是 | 见引用模型及业务规则 |
| `summary` | [RolloverSummary](api-models.md#rolloversummary) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## RolloverReminder

本夏季升年级提醒。reminderDue 为 true 时 reason 为 not_done 且 text 为固定中文提示；否则 text 为 null，reason 为 already_done 或 outside_window。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `reminderDue` | boolean | 是 | 见引用模型及业务规则 |
| `reason` | string | 是 | 取值 `["not_done","already_done","outside_window"]` |
| `text` | string / null | 是 | 见引用模型及业务规则 |
| `sourceYear` | string | 是 | 见引用模型及业务规则 |
| `targetYear` | string | 是 | 见引用模型及业务规则 |
| `deadline` | string | 是 | 固定 `"9 月 30 日"` |

未知字段：拒绝。

## RecentlyUsedPaper

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `paperTitle` | string | 是 | 最短 `1`；最长 `200` |

未知字段：拒绝。

## KeptQuestion

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `pointId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## AutoAssemblyScopeRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `excludeQuestionIds` | 数组＜[UUID](api-models.md#uuid)＞ | 否 | 默认 `[]`；最多项 `999`；项目不可重复 |
| `exceptPaperId` | [UUID](api-models.md#uuid) 或 null | 否 | 见引用模型及业务规则 |
| `totalCount` | integer 或 null | 否 | 见引用模型及业务规则 |
| `lockedQuestions` | 数组＜[KeptQuestion](api-models.md#keptquestion)＞ | 否 | 默认 `[]`；最多项 `999` |
| `gradeLevel` | integer 或 null | 否 | 试卷年级。传入后知识点必须属于该年级册书；省略时不按年级检查。 |
| `pointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `500`；项目不可重复 |
| `pointCounts` | 数组＜[PointCount](api-models.md#pointcount)＞ 或 null | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## AutoAssemblyScope

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `usableCount` | integer | 是 | 最小 `0` |
| `maxCount` | integer | 是 | 最小 `0` |
| `allocation` | 数组＜[PointCount](api-models.md#pointcount)＞ 或 null | 是 | 见引用模型及业务规则 |
| `points` | 数组＜[AutoAssemblyPoint](api-models.md#autoassemblypoint)＞ | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## AutoAssemblyDrawRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `excludeQuestionIds` | 数组＜[UUID](api-models.md#uuid)＞ | 否 | 默认 `[]`；最多项 `999`；项目不可重复 |
| `lockedQuestions` | 数组＜[KeptQuestion](api-models.md#keptquestion)＞ | 否 | 默认 `[]`；最多项 `999` |
| `keepQuestions` | 数组＜[KeptQuestion](api-models.md#keptquestion)＞ | 否 | 默认 `[]`；最多项 `999` |
| `replaceQuestionId` | [UUID](api-models.md#uuid) 或 null | 否 | 见引用模型及业务规则 |
| `exceptPaperId` | [UUID](api-models.md#uuid) 或 null | 否 | 见引用模型及业务规则 |
| `gradeLevel` | integer 或 null | 否 | 试卷年级。传入后知识点必须属于该年级册书；省略时不按年级检查。 |
| `pointCounts` | 数组＜[PointCount](api-models.md#pointcount)＞ | 是 | 最少项 `1`；最多项 `500` |
| `replacePointId` | [UUID](api-models.md#uuid) 或 null | 否 | 见引用模型及业务规则 |

未知字段：拒绝。

## AutoAssemblyDrawItem

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `questionId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `pointId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `pointName` | string | 是 | 见引用模型及业务规则 |
| `lessonId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `lessonName` | string | 是 | 见引用模型及业务规则 |
| `unitId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `unitName` | string | 是 | 见引用模型及业务规则 |
| `questionType` | [QuestionType](api-models.md#questiontype) 或 null | 是 | 见引用模型及业务规则 |
| `stemPreview` | string | 是 | 最长 `240` |
| `face` | [QuestionFace](api-models.md#questionface) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) 或 null | 是 | 见引用模型及业务规则 |
| `recentlyUsed` | [RecentlyUsedPaper](api-models.md#recentlyusedpaper) 或 null | 是 | 见引用模型及业务规则 |
| `stem` | [ContentBlocks](api-models.md#contentblocks) | 是 | 见引用模型及业务规则 |
| `options` | 数组＜[Option](api-models.md#option)＞ | 是 | 见引用模型及业务规则 |
| `blankCount` | integer | 是 | 最小 `0`；最大 `999` |
| `referenceAnswer` | string 或 数组＜string＞ | 是 | 见引用模型及业务规则 |
| `rubric` | string | 是 | 最长 `10000` |
| `explanation` | string | 是 | 最长 `10000` |

未知字段：拒绝。

## AutoAssemblyDraw

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[AutoAssemblyDrawItem](api-models.md#autoassemblydrawitem)＞ | 是 | 见引用模型及业务规则 |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## PointCount

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `pointId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `count` | integer | 是 | 最小 `0`；最大 `999` |

未知字段：拒绝。

## AutoAssemblyPoint

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `pointId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `pointName` | string | 是 | 见引用模型及业务规则 |
| `lessonId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `lessonName` | string | 是 | 见引用模型及业务规则 |
| `unitId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `unitName` | string | 是 | 见引用模型及业务规则 |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `bookName` | string | 是 | 见引用模型及业务规则 |
| `usableCount` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## AutoAssemblyMasteryRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `pointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `500` |
| `excludeQuestionIds` | 数组＜[UUID](api-models.md#uuid)＞ | 否 | 默认 `[]` |
| `exceptPaperId` | [UUID](api-models.md#uuid) 或 null | 否 | 当前试卷 |
| `gradeLevel` | integer | 是 | 1—12 |
| `scope` | string | 是 | `grade` 或 `class` |
| `classId` | [UUID](api-models.md#uuid) 或 null | 否 | 按班级统计时必填 |

未知字段：拒绝。

## AutoAssemblyMasteryPoint

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `pointId` | [UUID](api-models.md#uuid) | 是 | 知识点编号 |
| `usableCount` | integer | 是 | 当前可用题数 |
| `questionIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 当前可用题目编号，用于判断题目是否同时属于多个知识点 |
| `scoreRate` | number 或 null | 是 | 得分率；未考过为空 |
| `testedQuestionCount` | integer | 是 | 最近一次正式作答覆盖的题数 |
| `answerCount` | integer | 是 | 计入的最近作答次数 |
| `band` | string | 是 | `weak`、`consolidate`、`untested` 或 `strong` |

未知字段：拒绝。

## AutoAssemblyMastery

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `scope` | string | 是 | `grade` 或 `class` |
| `classId` | [UUID](api-models.md#uuid) 或 null | 是 | 班级范围时的班级 |
| `gradeLevel` | integer | 是 | 统计年级 |
| `subject` | string | 是 | 学科 |
| `points` | 数组＜[AutoAssemblyMasteryPoint](api-models.md#autoassemblymasterypoint)＞ | 是 | 各知识点掌握情况 |

未知字段：拒绝。

