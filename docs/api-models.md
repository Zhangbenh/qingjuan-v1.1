# API 字段模型 V1

日期：2026-11-10。由 [OpenAPI](openapi.json) 的字段定义整理；接口使用位置见 [接口参考](api-reference.md)。这些是契约模型；当前真实服务已实现 A01—A04、A06—A35，其余实现范围见 [后端说明](../backend/README.md)。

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
| `knowledgeTags` | 数组＜string＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复 |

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
| `knowledgeTags` | 数组＜string＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复 |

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
| `knowledgeTags` | 数组＜string＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复 |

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
| `knowledgeTags` | 数组＜string＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复 |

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
| `knowledgeTags` | 数组＜string＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复 |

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
| `code` | string | 是 | 取值 `["INVALID_JSON","INVALID_CURSOR","INVALID_CREDENTIALS","SESSION_REQUIRED","SESSION_EXPIRED","SESSION_REVOKED","FORBIDDEN","CSRF_INVALID","ORIGIN_NOT_ALLOWED","ACCOUNT_DISABLED","RESOURCE_NOT_FOUND","METHOD_NOT_ALLOWED","VERSION_CONFLICT","UPDATE_CONFLICT","STATE_CONFLICT","PUBLISH_REQUEST_CONFLICT","DUPLICATE_LOGIN_NAME","DUPLICATE_IDENTITY_NUMBER","DUPLICATE_CLASS","MEMBERSHIP_CONFLICT","CLASS_HAS_ACTIVE_STUDENTS","PAPER_LOCKED","PAPER_REFERENCED","TASK_CLOSED","ALREADY_AUTHENTICATED","NOT_SUBMITTED","SCOPE_CONFLICT","FILE_TOO_LARGE","PAYLOAD_TOO_LARGE","UNSUPPORTED_MEDIA_TYPE","VALIDATION_ERROR","INVALID_QUESTION","INVALID_ANSWER","INVALID_IMAGE","INVALID_VERSION_SET","SCORE_OUT_OF_RANGE","CURRENT_PASSWORD_INVALID","RATE_LIMITED","INTERNAL_ERROR","DEPENDENCY_UNAVAILABLE"]` |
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

## QuestionSummary

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `questionType` | [QuestionType](api-models.md#questiontype) | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `stemPreview` | string | 是 | 最短 `0`；最长 `240` |
| `knowledgeTags` | 数组＜string＞ | 是 | 最少项 `0`；最多项 `20`；项目不可重复 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `status` | string | 是 | 取值 `["active","archived"]` |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 最少项 `0`；项目不可重复 |

未知字段：拒绝。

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
| `allowedActions` | 数组＜string＞ | 是 | 最少项 `0`；项目不可重复 |

未知字段：拒绝。

## QuestionCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## QuestionUpdateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## QuestionStatusRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 取值 `["active","archived"]` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

未知字段：拒绝。

## QuestionPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[QuestionSummary](api-models.md#questionsummary)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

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
| `contentUrl` | string | 是 | 最短 `1`；最长 `512`；格式规则 `"^/api/v1/media/[0-9a-f-]+/content$"` |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## PaperItem

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceQuestionId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1`；最大 `999` |
| `score` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `content` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## ExistingPaperItemInput

本卷已有项；paperItemId必须属于本卷，sourceQuestionId与服务器原记录相同，不接受clientItemKey；换来源请移除旧项后新增。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceQuestionId` | [UUID](api-models.md#uuid) 或 null | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1`；最大 `999` |
| `score` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `content` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |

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
| `content` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |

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
| `status` | string | 是 | 取值 `["draft","locked","archived"]` |
| `questionCount` | integer | 是 | 最小 `0`；最大 `999` |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 最少项 `0`；项目不可重复 |

未知字段：拒绝。

## PaperDetail

父卷与全部卷内快照的一致读取结果。content不从当前题库回填；全卷可超过四张图片，每题最多四张不同图片。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 是 | 最短 `0`；最长 `10000` |
| `status` | string | 是 | 取值 `["draft","locked","archived"]` |
| `questionCount` | integer | 是 | 最小 `0`；最大 `999` |
| `fullScore` | [TotalScore](api-models.md#totalscore) | 是 | 见引用模型及业务规则 |
| `createdAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `allowedActions` | 数组＜string＞ | 是 | 最少项 `0`；项目不可重复 |
| `createdBy` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `items` | 数组＜[PaperItem](api-models.md#paperitem)＞ | 是 | 最少项 `0`；最多项 `999` |

未知字段：拒绝。

## PaperCreateRequest

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 否 | 默认 `""`；最短 `0`；最长 `10000` |
| `items` | 数组＜[NewPaperItemInput](api-models.md#newpaperiteminput)＞ | 否 | 默认 `[]`；最少项 `0`；最多项 `999` |

未知字段：拒绝。

## PaperSaveRequest

完整工作区整卷替换，缺席旧项即删除，仅草稿允许。题序连续1到题量；新临时键、正式编号及题序分别唯一。题目学科统一等于父卷；单题十进制分值先验证再保存，总分精确求和、不套用单题上限。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 是 | 最短 `0`；最长 `10000` |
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
| `canManage` | boolean | 是 | 固定 `true` |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"`；登录名大小写不敏感；首尾不能有空格。 |
| `updatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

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

未知字段：拒绝。

## StudentReadResult

负责人返回含账号维护字段的StudentDetail；仅有任教读取权返回最小StudentReadOnly，不包含登录名、在班关系编号或账号更新时间。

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

未知字段：拒绝。

## TeacherTaskDetail

返回固定试卷摘要及题号导航，不批量包含所有学生答案。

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

未知字段：拒绝。

内嵌字段 `questions[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `order` | integer | 是 | 最小 `1` |
| `questionType` | [QuestionType](api-models.md#questiontype) | 是 | 见引用模型及业务规则 |
| `score` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |

## TeacherDashboard

只汇总当前发布教师的任务；一次读取计数和最近任务，不让前端逐任务请求完整分析。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `openTasks` | integer | 是 | 最小 `0` |
| `pendingSubmissions` | integer | 是 | 最小 `0` |
| `submittedSubmissions` | integer | 是 | 最小 `0` |
| `gradedSubmissions` | integer | 是 | 最小 `0` |
| `recentTasks` | 数组＜[TeacherTaskSummary](api-models.md#teachertasksummary)＞ | 是 | 最少项 `0` |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## TeacherTaskPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[TeacherTaskSummary](api-models.md#teachertasksummary)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

未知字段：拒绝。

## PublishTaskRequest

不能指定发布者、名单快照或分数；均由后端按当前身份和试卷生成。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 本次发布客户端生成的UUID；首次发布复用为tasks.id，重试保持同值。 |
| `paperId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `classIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `100`；接收班级输入集合；后端将UUID规范化后去重排序，并用于重放比较。 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `instructions` | string | 否 | 默认 `""`；最短 `0`；最长 `10000` |

未知字段：拒绝。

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
| `question` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |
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

事务提交后返回新版本；前端使用answer.version更新本地版本，再继续操作。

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

rate=已评分得分总和/(gradedCount*fullScore)*100；correctRate仅客观题，沿用当前前端“已评分中获得满分份数比例”，主观题null；两者不混为知识掌握度。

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

按满分得分率划分0/20/40/60/80/100五段，左闭右开，最后一段含100%；label按本卷满分换算。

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

以固定接收学生为分页单位；列为锁定试卷题目。待阅不填0，单元格用answerId进入A43核查。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `scope` | [TaskScope](api-models.md#taskscope) | 是 | 见引用模型及业务规则 |
| `asOf` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `questions` | 数组＜[ResultQuestionHeader](api-models.md#resultquestionheader)＞ | 是 | 最少项 `1` |
| `items` | 数组＜[ResultRow](api-models.md#resultrow)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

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

未知字段：拒绝。

## StudentTaskPage

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `items` | 数组＜[StudentTaskSummary](api-models.md#studenttasksummary)＞ | 是 | 最少项 `0` |
| `page` | integer | 是 | 最小 `1` |
| `pageSize` | integer | 是 | 最小 `1`；最大 `100` |
| `total` | integer | 是 | 最小 `0` |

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

回执不包含成绩、教师评语、参考答案或评分草稿；重复提交返回同一记录和submittedAt。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `taskId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `taskStudentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `status` | string | 是 | 固定 `"submitted"` |
| `submittedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

## StudentTaskNotStarted

发布已生成taskStudentId；未开始仍有各题虚拟空答案和版本0，读取不创建答案记录。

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
| `answers` | 数组＜[EmptyStudentAnswerView](api-models.md#emptystudentanswerview)＞ | 是 | 最少项 `1` |
| `canStart` | boolean | 是 | 见引用模型及业务规则 |
| `canSave` | boolean | 是 | 见引用模型及业务规则 |
| `canSubmit` | boolean | 是 | 见引用模型及业务规则 |
| `readOnly` | boolean | 是 | 见引用模型及业务规则 |
| `answerStatus` | string | 是 | 固定 `"not_started"` |
| `startedAt` | null | 是 | 见引用模型及业务规则 |
| `savedAt` | null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "taskStatus": {
          "const": "open"
        }
      },
      "required": [
        "taskStatus"
      ]
    },
    "then": {
      "properties": {
        "canStart": {
          "const": true
        },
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
        "canStart": {
          "const": false
        },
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
    }
  }
]
```

## StudentTaskDraft

开放时可写，关闭后仍返回本人草稿，只读并显示尚未提交。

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
| `canStart` | boolean | 是 | 见引用模型及业务规则 |
| `canSave` | boolean | 是 | 见引用模型及业务规则 |
| `canSubmit` | boolean | 是 | 见引用模型及业务规则 |
| `readOnly` | boolean | 是 | 见引用模型及业务规则 |
| `answerStatus` | string | 是 | 固定 `"draft"` |
| `startedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |
| `savedAt` | [Timestamp](api-models.md#timestamp) 或 null | 是 | 见引用模型及业务规则 |

未知字段：拒绝。

条件约束：

```json
[
  {
    "if": {
      "properties": {
        "taskStatus": {
          "const": "open"
        }
      },
      "required": [
        "taskStatus"
      ]
    },
    "then": {
      "properties": {
        "canStart": {
          "const": false
        },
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
    },
    "else": {
      "properties": {
        "canStart": {
          "const": false
        },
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
    }
  }
]
```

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

未知字段：拒绝。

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
| `answerVersions` | 数组＜object＞ | 是 | 最少项 `1` |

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

