# 青卷 API 请求与返回字段参考 V1

日期：2026-11-10。第一阶段设计已补齐：**54 个首轮接口**的参数、返回模型、状态码及业务错误；**3 个学情接口继续预留**。本文件不代表后端已经实现。

- [接口清单与业务规则](api-contract.md)
- [全部字段模型](api-models.md)
- [错误码与恢复方式](api-errors.md)
- [登录与会话规则](auth-session.md)
- [可校验 OpenAPI 3.1 契约](openapi.json)

## 统一约定

| 项目 | 规则 |
| --- | --- |
| 地址 | 下方路径均省略 `/api/v1` |
| 请求体 | 除图片 multipart 外使用 application/json；无body的动作不需空JSON |
| 成功响应 | 直接返回资源或列表对象，不包一层data；读取/更新通常200，新建通常201 |
| 列表 | `items/page/pageSize/total`；page默认1、pageSize默认20、最大100 |
| 阅卷队列 | 使用游标及pageSize，按学生或按答案分页，不使用混合单位 |
| 未知字段 | 请求体、查询参数的未知字段均拒绝，返回422；空值与省略不同 |
| 时间 | UTC RFC3339、Z结尾；updatedAt令牌完整保留，后端保证其严格变化 |
| JSON大小 | 首版JSON请求上限2 MiB；multipart总上限6 MiB，单张图片不超过5 MiB |
| 保存 | 先校验原始十进制精度与范围；事务提交成功后才返回成功 |
| 来源与CSRF | 所有写请求检查Origin/Referer及CSRF，具体规则见会话文档 |
| 当前身份 | 由Cookie会话确定；不接受客户端指定操作人、角色、正式评分来源 |
| 读取边界 | 无权访问的对象按404处理；可见对象但缺管理权限返回403 |
| 缓存 | JSON no-store；受保护图片private,no-store |

`GET /me` 是匿名引导例外：未登录也可返回200和CSRF。其余业务接口仍须有效登录。HTTP错误body统一为 ErrorResponse，完整说明见错误码文档。

## 接口索引

| 编号 | 方法 | 路径 | 用途 |
| --- | --- | --- | --- |
| [A01](#a01) | POST | `/auth/login` | 登录 |
| [A02](#a02) | POST | `/auth/logout` | 退出当前登录 |
| [A03](#a03) | GET | `/me` | 当前身份及CSRF引导 |
| [A04](#a04) | PUT | `/me/password` | 修改自己的密码 |
| [A05](#a05) | GET | `/teacher/dashboard` | 教师工作台汇总 |
| [A06](#a06) | GET | `/teacher/questions` | 分页查询题库 |
| [A07](#a07) | GET | `/teacher/questions/{questionId}` | 读取题目完整内容 |
| [A08](#a08) | POST | `/teacher/questions` | 新建题库题目 |
| [A09](#a09) | PUT | `/teacher/questions/{questionId}` | 完整保存题目 |
| [A10](#a10) | PATCH | `/teacher/questions/{questionId}/status` | 修改题目可用状态 |
| [A11](#a11) | POST | `/teacher/media` | 上传题目图片 |
| [A12](#a12) | GET | `/media/{mediaId}/content` | 按权限读取图片 |
| [A13](#a13) | GET | `/teacher/papers` | 分页查询试卷 |
| [A14](#a14) | GET | `/teacher/papers/{paperId}` | 读取完整试卷 |
| [A15](#a15) | POST | `/teacher/papers` | 创建试卷草稿 |
| [A16](#a16) | PUT | `/teacher/papers/{paperId}` | 完整保存试卷草稿 |
| [A17](#a17) | POST | `/teacher/papers/{paperId}/copy` | 复制为新试卷草稿 |
| [A18](#a18) | PATCH | `/teacher/papers/{paperId}/status` | 归档试卷 |
| [A19](#a19) | DELETE | `/teacher/papers/{paperId}` | 删除未发布草稿 |
| [A20](#a20) | GET | `/teacher/classes` | 查询可查看班级 |
| [A21](#a21) | GET | `/teacher/classes/{classId}` | 读取班级资料与可操作范围 |
| [A22](#a22) | POST | `/teacher/classes` | 创建班级 |
| [A23](#a23) | PATCH | `/teacher/classes/{classId}` | 修改班级名称 |
| [A24](#a24) | PATCH | `/teacher/classes/{classId}/status` | 归档班级 |
| [A25](#a25) | GET | `/teacher/classes/{classId}/teachers` | 读取当前任教配置 |
| [A26](#a26) | GET | `/teacher/classes/{classId}/teacher-candidates` | 查询可添加教师 |
| [A27](#a27) | PUT | `/teacher/classes/{classId}/teachers` | 整体保存任教配置 |
| [A28](#a28) | GET | `/teacher/classes/{classId}/students` | 分页查询当前班级学生 |
| [A29](#a29) | GET | `/teacher/classes/{classId}/students/{studentId}` | 读取学生资料及可维护范围 |
| [A30](#a30) | POST | `/teacher/classes/{classId}/students` | 新建学生并入班 |
| [A31](#a31) | POST | `/teacher/classes/{classId}/students/join` | 办理已有学生跨学年续班 |
| [A32](#a32) | PATCH | `/teacher/classes/{classId}/students/{studentId}` | 修改学生资料或账号状态 |
| [A33](#a33) | POST | `/teacher/classes/{classId}/students/{studentId}/transfer` | 同学年转班 |
| [A34](#a34) | POST | `/teacher/classes/{classId}/students/{studentId}/leave` | 结束当前在班关系 |
| [A35](#a35) | POST | `/teacher/classes/{classId}/students/{studentId}/reset-password` | 负责人重置学生密码 |
| [A36](#a36) | GET | `/teacher/tasks` | 任务列表 |
| [A37](#a37) | GET | `/teacher/tasks/{taskId}` | 任务概览 |
| [A38](#a38) | POST | `/teacher/tasks` | 发布试卷 |
| [A39](#a39) | POST | `/teacher/tasks/{taskId}/close` | 结束任务 |
| [A40](#a40) | GET | `/teacher/tasks/{taskId}/collection` | 收卷名单 |
| [A41](#a41) | GET | `/teacher/tasks/{taskId}/grading-queue` | 阅卷队列 |
| [A42](#a42) | GET | `/teacher/tasks/{taskId}/submissions/{taskStudentId}` | 读取已提交整卷 |
| [A43](#a43) | GET | `/teacher/tasks/{taskId}/answers/{answerId}` | 读取单题答案 |
| [A44](#a44) | PUT | `/teacher/tasks/{taskId}/answers/{answerId}/grading-draft` | 保存评分草稿 |
| [A45](#a45) | DELETE | `/teacher/tasks/{taskId}/answers/{answerId}/grading-draft` | 放弃评分草稿 |
| [A46](#a46) | PUT | `/teacher/tasks/{taskId}/answers/{answerId}/grade` | 确认单题评分 |
| [A47](#a47) | GET | `/teacher/tasks/{taskId}/analysis` | 单次试卷分析 |
| [A48](#a48) | GET | `/teacher/tasks/{taskId}/results` | 成绩矩阵 |
| [A49](#a49) | GET | `/student/tasks` | 我的任务 |
| [A50](#a50) | GET | `/student/tasks/{taskId}` | 学生任务详情和草稿恢复 |
| [A51](#a51) | POST | `/student/tasks/{taskId}/start` | 开始或继续答题 |
| [A52](#a52) | PUT | `/student/tasks/{taskId}/answers/{paperItemId}` | 保存一道题答案 |
| [A53](#a53) | POST | `/student/tasks/{taskId}/submit` | 正式交卷 |
| [A54](#a54) | GET | `/student/tasks/{taskId}/receipt` | 提交回执 |

## A01

**登录**　`POST /api/v1/auth/login`

先GET /me获得匿名会话和CSRF。匿名Cookie缺失或过期时在验证密码前返回403 CSRF_INVALID，先重新引导；不要误报密码错误。登录名不允许首尾空格、不区分大小写；密码原样比较。成功撤销匿名会话，生成新登录cookie与CSRF。已有登录先退出；用户名不存在、密码错或停用账号统一INVALID_CREDENTIALS。

会话：无需已登录，但需先由GET /me建立匿名会话与CSRF。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[LoginRequest](api-models.md#loginrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"` |
| `password` | string | 是 | 最短 `1`；最长 `128`；仅请求，不返回 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [AuthenticatedState](api-models.md#authenticatedstate) | 登录成功，设置新会话Cookie。 |

本接口业务错误：`INVALID_CREDENTIALS`、`ALREADY_AUTHENTICATED`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、409、413、415、422、429、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A02

**退出当前登录**　`POST /api/v1/auth/logout`

有效会话需CSRF并软撤销当前会话、清Cookie。已无有效会话时仅同源校验和清Cookie，仍200；不影响其他独立登录会话。

会话：允许无有效会话的幂等退出；有效会话仍验证CSRF。

路径及查询参数：无。

请求头：`X-CSRF-Token` 按会话规则；`Origin` 按会话规则；`Referer` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [LoggedOut](api-models.md#loggedout) | 退出成功或已经退出，清除Cookie。 |

声明的错误HTTP状态：403、429、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A03

**当前身份及CSRF引导**　`GET /api/v1/me`

匿名也返回200，创建或复用15分钟匿名会话并返回CSRF。登录有效时返回本人资料、到期时间与当前CSRF。过期/撤销后重建匿名，不返回旧身份；不产生业务作答记录。

会话：允许匿名；读取当前身份并引导CSRF。

路径及查询参数：无。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [AuthState](api-models.md#authstate) | 当前登录状态；匿名时user/session为null。 |

声明的错误HTTP状态：429、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A04

**修改自己的密码**　`PUT /api/v1/me/password`

验证当前密码后，保存新摘要并撤销本人所有登录会话(含当前)，清cookie并要求重新登录。新密码15-128字符，可空格/Unicode，不做trim；不能与当前密码相同。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[ChangePasswordRequest](api-models.md#changepasswordrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `currentPassword` | string | 是 | 最短 `1`；最长 `128`；仅请求，不返回 |
| `newPassword` | string | 是 | 最短 `15`；最长 `128`；仅请求，不返回 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [PasswordChanged](api-models.md#passwordchanged) | 改密成功，必须重新登录。 |

本接口业务错误：`FORBIDDEN`、`CURRENT_PASSWORD_INVALID`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、413、415、422、429、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A05

**教师工作台汇总**　`GET /api/v1/teacher/dashboard`

当前教师已发布任务的总数、收卷/阅卷计数和最近任务一次返回；不拉取全部答案。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `recentLimit` | query | integer | 否 | 默认 `5`；最小 `1`；最大 `20` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherDashboard](api-models.md#teacherdashboard) | 成功 |

本接口业务错误：`FORBIDDEN`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A06

**分页查询题库**　`GET /api/v1/teacher/questions`

仅查询当前教师创建的题目；不要求有班级或任教关系。keyword按字面包含匹配题干文字或知识点，百分号和下划线不作为通配符；subject、knowledgeTag去首尾空格后精确匹配。默认active、每页20条、最多100条，按updatedAt降序及id稳定排序。列表仅摘要，纯图片题干stemPreview为“图片题干”；空页items=[]。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100`；按该资源说明搜索；空串等同不筛选。 |
| `questionType` | query | [QuestionType](api-models.md#questiontype) | 否 | 见引用类型 |
| `subject` | query | string | 否 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `status` | query | string | 否 | 取值 `["active","archived","all"]`；默认 `"active"` |
| `knowledgeTag` | query | string | 否 | 最短 `1`；最长 `50` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionPage](api-models.md#questionpage) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A07

**读取题目完整内容**　`GET /api/v1/teacher/questions/{questionId}`

仅当前创建教师可读取。包含题面、参考答案与评分说明，不能复用为学生返回模型。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `questionId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionDetail](api-models.md#questiondetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`FORBIDDEN`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A08

**新建题库题目**　`POST /api/v1/teacher/questions`

创建教师与UUID由服务器确定，初始active。严格验证五题型、选项编号、答案引用、空位及图片数量；新增引用仅限本人上传的图片。JSON分值按十进制解析，拒绝超范围或超过两位小数，不自动舍入；答案正文不trim。创建结果未知时不自动重发，相同内容不代表同一记录。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[QuestionCreateRequest](api-models.md#questioncreaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [QuestionDetail](api-models.md#questiondetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`INVALID_QUESTION`、`VALIDATION_ERROR`、`FORBIDDEN`。

声明的错误HTTP状态：400、401、403、404、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A09

**完整保存题目**　`PUT /api/v1/teacher/questions/{questionId}`

仅创建教师；锁题后检查原样expectedUpdatedAt，再检查归档状态。归档题只读，须先恢复；返回409 STATE_CONFLICT。整体保存内容与默认分值，新引用仅本人上传；可保留锁定后的服务器旧题面已有合法图片编号，不能信客户端旧编号或用一般读取权限推导引用权。同内容不推进更新时间，旧令牌仍409；JSON分值按十进制检查，不舍入。已加入试卷的副本不联动修改。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `questionId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[QuestionUpdateRequest](api-models.md#questionupdaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `content` | [QuestionContent](api-models.md#questioncontent) | 是 | 见引用模型及业务规则 |
| `defaultScore` | [PositiveScore](api-models.md#positivescore) | 是 | 见引用模型及业务规则 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionDetail](api-models.md#questiondetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`INVALID_QUESTION`、`VALIDATION_ERROR`、`FORBIDDEN`、`STATE_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A10

**修改题目可用状态**　`PATCH /api/v1/teacher/questions/{questionId}/status`

仅创建教师；锁题后校验原样expectedUpdatedAt。归档后只允许read、restore，恢复active后允许read、edit、archive。同状态有效请求不推进更新时间，旧令牌仍返回409。归档、恢复均保留题目编号、历史副本及图片，不物理删除。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `questionId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[QuestionStatusRequest](api-models.md#questionstatusrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 取值 `["active","archived"]` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionDetail](api-models.md#questiondetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`FORBIDDEN`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A11

**上传题目图片**　`POST /api/v1/teacher/media`

仅正常教师；multipart只接受一个file字段，总请求最多6 MiB、原文件非空且最多5 MiB。接受静态PNG/JPEG/WebP，实际解码、总像素不超过25000000；拒绝重复file、额外字段、损坏表单及无效图片。生成新图片编号和不可覆盖位置，保留原始字节，响应不含storageKey。文件先完整落盘再提交元数据，已知回滚补偿；COMMIT结果不明保留文件核对，不能盲删。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（multipart/form-data）：[MediaUploadRequest](api-models.md#mediauploadrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `file` | string | 是 | 格式 `"binary"`；静态PNG/JPEG/WebP原文件，非空且最多5242880字节；总像素不超过25000000，后端识别实际格式并完整解码；保留原始字节。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [MediaUploadResult](api-models.md#mediauploadresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FILE_TOO_LARGE`、`INVALID_IMAGE`、`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A12

**按权限读取图片**　`GET /api/v1/media/{mediaId}/content`

正常身份按上传归属或合法题目/试卷使用关系授权，编号本身不授权。学生走冻结task_students和paper_items；任一未提交且可读题面的合法分配即可授权，closed未交仍可读，submitted关系不授予权限但不否定其他合法分配；不按当前班级重验。返回原始字节，真实Content-Type、nosniff、private,no-store及追踪号；元数据存在而文件缺失返回503。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `mediaId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | `image/png` 文件内容；`image/jpeg` 文件内容；`image/webp` 文件内容 | 图片原始内容；按实际格式选择Content-Type，文件名已清理。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`FORBIDDEN`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A13

**分页查询试卷**　`GET /api/v1/teacher/papers`

仅当前教师创建的试卷。名称关键词按字面包含匹配，学科去首尾空格后精确匹配；status默认all，包含归档。按updatedAt倒序、id稳定排序；列表不返回完整题目内容。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100`；按该资源说明搜索；空串等同不筛选。 |
| `subject` | query | string | 否 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `status` | query | string | 否 | 取值 `["draft","locked","archived","all"]`；默认 `"all"` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [PaperPage](api-models.md#paperpage) | 成功，直接返回所述对象。 |

本接口业务错误：`VALIDATION_ERROR`、`FORBIDDEN`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A14

**读取完整试卷**　`GET /api/v1/teacher/papers/{paperId}`

仅创建教师，返回全部卷内副本、参考答案和当前更新时间；学生使用单独的题面投影。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `paperId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [PaperDetail](api-models.md#paperdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A15

**创建试卷草稿**　`POST /api/v1/teacher/papers`

创建教师由当前身份确定，允许空草稿。整卷最多999题及2 MiB JSON，同一事务保存父卷和全部卷内项，成功返回完整paper和所有新项itemIdMap。新sourceQuestionId可为空；非空须为本人、同学科且active的真实题库记录。图片引用由服务器核对本人上传及该来源题实际图片，不能借一般读取权授权。来源归档返回409 STATE_CONFLICT，来源不可访问404，跨学科或非法引用422 INVALID_QUESTION。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[PaperCreateRequest](api-models.md#papercreaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 否 | 默认 `""`；最短 `0`；最长 `10000` |
| `items` | 数组＜[NewPaperItemInput](api-models.md#newpaperiteminput)＞ | 否 | 默认 `[]`；最少项 `0`；最多项 `999` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [PaperSaveResult](api-models.md#papersaveresult) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`INVALID_QUESTION`、`VALIDATION_ERROR`、`FORBIDDEN`、`STATE_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A16

**完整保存试卷草稿**　`PUT /api/v1/teacher/papers/{paperId}`

仅创建教师。先锁父卷，校验原样expectedUpdatedAt，再检查draft状态；旧令牌UPDATE_CONFLICT，非草稿PAPER_LOCKED。整卷替换、遗漏旧项即删除；最多999题及2 MiB，不能分批替代整卷保存。现有项须属于本卷，sourceQuestionId不可重绑；新增项null正式编号并附唯一clientItemKey。新来源须本人同科active；旧来源后续修改或归档不阻止保存，不回源覆盖卷内快照。图片授权取自本人上传、服务器核验该项真实来源及本卷锁定旧快照，不能信客户端旧图片集合。父卷和所有增删内容顺序分值一起提交，失败全回滚；仅子项变化亦推进父时间，整卷无变化不推进。正常重排延迟题序唯一约束；更换学科时先删除旧项、修改父卷、重建请求项，保留现有项编号和创建时间、变化项更新时间严格递增。成功必须同时采用paper、itemIdMap与updatedAt。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `paperId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[PaperSaveRequest](api-models.md#papersaverequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 是 | 最短 `0`；最长 `10000` |
| `items` | 数组＜[PaperItemInput](api-models.md#paperiteminput)＞ | 是 | 最少项 `0`；最多项 `999` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [PaperSaveResult](api-models.md#papersaveresult) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`PAPER_LOCKED`、`UPDATE_CONFLICT`、`INVALID_QUESTION`、`VALIDATION_ERROR`、`FORBIDDEN`、`STATE_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A17

**复制为新试卷草稿**　`POST /api/v1/teacher/papers/{paperId}/copy`

仅创建教师；先锁定源卷、校验原样expectedUpdatedAt。draft、locked、archived均可复制；完整继承源卷快照、分值、顺序和来源，生成新的试卷与全部卷内编号，状态draft。继承源卷已有合法图片并复用文件，不因题库后来改图或归档丢图；不复制任务、作答或评分。不提供title时取原名前196个Unicode字符加（副本），总长最多200。复制无变化不修改源卷时间；结果不明不得盲目重复POST。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `paperId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[PaperCopyRequest](api-models.md#papercopyrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 否 | 最短 `1`；最长 `200` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [PaperDetail](api-models.md#paperdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A18

**归档试卷**　`PATCH /api/v1/teacher/papers/{paperId}/status`

仅创建教师；先比较原样expectedUpdatedAt，再归档。重复同状态有效请求不推进时间，旧令牌仍拒绝。归档后只读、不可恢复，只能复制为新草稿；不解锁、不结束任务、不改变历史内容，也不删除图片。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `paperId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[PaperStatusRequest](api-models.md#paperstatusrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 固定 `"archived"` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [PaperDetail](api-models.md#paperdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A19

**删除未发布草稿**　`DELETE /api/v1/teacher/papers/{paperId}`

仅创建教师；expectedUpdatedAt放查询参数，不发送请求体。先锁父卷及校验时间令牌，再检查任务引用：存在引用PAPER_REFERENCED；无引用但非draft为PAPER_LOCKED。仅无引用草稿在同一事务删除卷内项和父卷，不物理删除媒体。网络中断或5xx结果不明先读取核对，不自动重发。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `paperId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `expectedUpdatedAt` | query | [Timestamp](api-models.md#timestamp) | 是 | 最近读取的服务器更新时间令牌。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [PaperDeleteResult](api-models.md#paperdeleteresult) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`PAPER_LOCKED`、`PAPER_REFERENCED`、`UPDATE_CONFLICT`、`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A20

**查询可查看班级**　`GET /api/v1/teacher/classes`

班级负责人或当前有效任课教师可读取；历史任务不自动授予现行名单读取权限。 默认按学年、年级、班号和编号稳定排序。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100`；按该资源说明搜索；空串等同不筛选。 |
| `schoolYear` | query | string | 否 | 最短 `9`；最长 `9`；格式规则 `"^[0-9]{4}-[0-9]{4}$"`；连续学年，例如2026-2027；结束年份必须为开始年份加1。 |
| `gradeLevel` | query | integer | 否 | 最小 `1`；最大 `12` |
| `status` | query | string | 否 | 取值 `["active","archived","all"]`；默认 `"active"` |
| `scope` | query | string | 否 | 取值 `["visible","managed","teaching"]`；默认 `"visible"` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [ClassPage](api-models.md#classpage) | 成功，直接返回所述对象。 |

本接口业务错误：`VALIDATION_ERROR`、`FORBIDDEN`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A21

**读取班级资料与可操作范围**　`GET /api/v1/teacher/classes/{classId}`

班级负责人或当前有效任课教师可读取；历史任务不自动授予现行名单读取权限。 allowedActions仅用于界面展示，后端仍逐次验权。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [ClassDetail](api-models.md#classdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A22

**创建班级**　`POST /api/v1/teacher/classes`

当前教师自动作为managedBy，初始active。schoolYear须连续两年，学年/年级/班号组合唯一，建立后固定。创建不会自动取得任教学科资格，负责人随后通过A27配置。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[ClassCreateRequest](api-models.md#classcreaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `schoolYear` | string | 是 | 最短 `9`；最长 `9`；格式规则 `"^[0-9]{4}-[0-9]{4}$"`；连续学年，例如2026-2027；结束年份必须为开始年份加1。 |
| `gradeLevel` | integer | 是 | 最小 `1`；最大 `12` |
| `classNumber` | integer | 是 | 最小 `1`；最大 `99` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [ClassDetail](api-models.md#classdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`DUPLICATE_CLASS`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A23

**修改班级名称**　`PATCH /api/v1/teacher/classes/{classId}`

仅负责人；锁内比较更新时间并修改名称。不接受managedBy、schoolYear、gradeLevel或classNumber的任意改写。 已归档班级只读，返回STATE_CONFLICT。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[ClassUpdateRequest](api-models.md#classupdaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [ClassDetail](api-models.md#classdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`STATE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A24

**归档班级**　`PATCH /api/v1/teacher/classes/{classId}/status`

仅负责人；比较更新时间，存在尚未结束的学生关系时拒绝。归档不删除任务与历史关系，不自动转班，不赋予历史账号管理权。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[ClassStatusRequest](api-models.md#classstatusrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `status` | string | 是 | 固定 `"archived"` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [ClassDetail](api-models.md#classdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`CLASS_HAS_ACTIVE_STUDENTS`、`UPDATE_CONFLICT`、`STATE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A25

**读取当前任教配置**　`GET /api/v1/teacher/classes/{classId}/teachers`

班级负责人或当前有效任课教师可读取；历史任务不自动授予现行名单读取权限。 返回classUpdatedAt供完整保存时比对；历史已结束任教关系不计入teachers。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [ClassTeachersResult](api-models.md#classteachersresult) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A26

**查询可添加教师**　`GET /api/v1/teacher/classes/{classId}/teacher-candidates`

仅该班负责人；只查询账号正常的教师，返回编号和姓名，不返回密码摘要或其他账号信息。候选角色由后端限定，客户端不能指定其他角色。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100`；按该资源说明搜索；空串等同不筛选。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherCandidatePage](api-models.md#teachercandidatepage) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A27

**整体保存任教配置**　`PUT /api/v1/teacher/classes/{classId}/teachers`

仅负责人及使用中班级；锁定班级、比较expectedUpdatedAt后，结束移除关系并创建新增关系，更新classUpdatedAt。保留历史，不覆盖关系身份和科目。所有教师必须是正常教师账号，任意失败整体回滚。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[ClassTeachersSaveRequest](api-models.md#classteacherssaverequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `teachers` | 数组＜[TeacherAssignmentInput](api-models.md#teacherassignmentinput)＞ | 是 | 最少项 `0`；最多项 `100` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [ClassTeachersResult](api-models.md#classteachersresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`MEMBERSHIP_CONFLICT`、`SCOPE_CONFLICT`、`UPDATE_CONFLICT`、`STATE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A28

**分页查询当前班级学生**　`GET /api/v1/teacher/classes/{classId}/students`

班级负责人或当前有效任课教师可读取；历史任务不自动授予现行名单读取权限。 仅返回未结束的当前学生关系，包含停用账号。账号维护权限另看canManage；不返回密码或登录名。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100`；按该资源说明搜索；空串等同不筛选。 |
| `status` | query | string | 否 | 取值 `["active","disabled","all"]`；默认 `"all"` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentPage](api-models.md#studentpage) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A29

**读取学生资料及可维护范围**　`GET /api/v1/teacher/classes/{classId}/students/{studentId}`

先验证当前有效班级读取权。负责人返回StudentDetail（含登录名、关系编号和账号更新时间），普通任课教师仅返回StudentReadOnly必要资料且canManage=false。历史任务或已结束关系不授账号管理权，目标学生停用不解除当前负责人维护权。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `studentId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentReadResult](api-models.md#studentreadresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A30

**新建学生并入班**　`POST /api/v1/teacher/classes/{classId}/students`

仅使用中班级负责人。一个事务内新建role=student账号、摘要密码并建立学生关系，更新班级时间；同学号或登录名冲突不能接管既有账号，响应不返回初始密码或摘要。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[StudentCreateRequest](api-models.md#studentcreaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"`；登录名大小写不敏感；首尾不能有空格。 |
| `identityNumber` | string | 是 | 最短 `1`；最长 `32`；学号或工号按字符串保存，保留前导零；去首尾空格后非空。 |
| `initialPassword` | string | 是 | 最短 `15`；最长 `128`；仅请求，不返回；保留原文，不trim；仅输入，响应不回显。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [StudentDetail](api-models.md#studentdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`DUPLICATE_IDENTITY_NUMBER`、`DUPLICATE_LOGIN_NAME`、`MEMBERSHIP_CONFLICT`、`VALIDATION_ERROR`、`STATE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A31

**办理已有学生跨学年续班**　`POST /api/v1/teacher/classes/{classId}/students/join`

在学生和相关班级锁内，先验证操作前唯一当前有效来源关系与sourceMembershipId，来源和目标班均由当前教师负责，目标学年须更晚；再原子结束旧关系、建立新关系并更新两班时间。已在目标班且管理权已验证时返回当前关系replayed=true；无可验证当前归属、归属冲突或跨负责人拒绝，交受控维护流程，不能自行认领。 同班重放先在锁内验证当前目标关系和管理权，再识别既有结果；原sourceMembershipId可已结束，但必须属于同一学生，不据此历史关系授予权限。重放没有结束本次关系，previousMembershipId/endedAt返回null；首次续班才要求来源仍当前有效。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[StudentJoinRequest](api-models.md#studentjoinrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `studentId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `sourceMembershipId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentMembershipChangeResult](api-models.md#studentmembershipchangeresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`MEMBERSHIP_CONFLICT`、`SCOPE_CONFLICT`、`STATE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A32

**修改学生资料或账号状态**　`PATCH /api/v1/teacher/classes/{classId}/students/{studentId}`

仅当前有效在籍班级负责人；锁定学生及关系后重新验权，比较expectedUpdatedAt。账号停用原子撤销该学生全部旧登录；不会删除在班关系、历史任务或答案。响应不包含密码字段。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `studentId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[StudentUpdateRequest](api-models.md#studentupdaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 否 | 最短 `1`；最长 `80`；去首尾空格后非空；中文姓名直接保存。 |
| `loginName` | string | 否 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"`；登录名大小写不敏感；首尾不能有空格。 |
| `identityNumber` | string | 否 | 最短 `1`；最长 `32`；学号或工号按字符串保存，保留前导零；去首尾空格后非空。 |
| `status` | string | 否 | 取值 `["active","disabled"]` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentDetail](api-models.md#studentdetail) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`DUPLICATE_IDENTITY_NUMBER`、`DUPLICATE_LOGIN_NAME`、`UPDATE_CONFLICT`、`VALIDATION_ERROR`、`STATE_CONFLICT`、`SCOPE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A33

**同学年转班**　`POST /api/v1/teacher/classes/{classId}/students/{studentId}/transfer`

要求当前来源关系匹配sourceMembershipId，来源班和目标班使用中且同学年，均由当前教师负责，目标不同于来源。在同一事务结束旧关系、建立新关系并更新两班时间。历史任务的接收者与快照不改变。过期来源关系返回冲突。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `studentId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[StudentTransferRequest](api-models.md#studenttransferrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `sourceMembershipId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `targetClassId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentMembershipChangeResult](api-models.md#studentmembershipchangeresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`MEMBERSHIP_CONFLICT`、`SCOPE_CONFLICT`、`STATE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A34

**结束当前在班关系**　`POST /api/v1/teacher/classes/{classId}/students/{studentId}/leave`

仅当前有效归属的班级负责人；锁内验证sourceMembershipId后结束关系并更新班级时间。账号保留，currentClassId/currentMembershipId=null；离班不等于停用。离班后再次入班须受控维护流程，历史关系不能自证账号控制权。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `studentId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[StudentLeaveRequest](api-models.md#studentleaverequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `sourceMembershipId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentMembershipChangeResult](api-models.md#studentmembershipchangeresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`MEMBERSHIP_CONFLICT`、`STATE_CONFLICT`、`SCOPE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A35

**负责人重置学生密码**　`POST /api/v1/teacher/classes/{classId}/students/{studentId}/reset-password`

仅当前有效在籍班级负责人，包括目标学生已停用的情况。与转班共用锁内管理权复核；存储密码摘要并撤销该学生全部旧会话，提交成功才返回，不回显新密码。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `studentId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[StudentPasswordResetRequest](api-models.md#studentpasswordresetrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `newPassword` | string | 是 | 最短 `15`；最长 `128`；仅请求，不返回；保留原文，不trim；仅输入，响应不回显。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentPasswordResetResult](api-models.md#studentpasswordresetresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`、`SCOPE_CONFLICT`、`STATE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A36

**任务列表**　`GET /api/v1/teacher/tasks`

只查当前发布教师的任务；按publishedAt倒序、taskId稳定排序。列表只含摘要与进度，不包含整卷学生答案。 classId在此仅筛选包含该班级的任务，单项progress仍为整项任务；按班级进度通过收卷/分析接口读取。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 最短 `0`；最长 `100`；按任务名称匹配，长度不超过100。 |
| `status` | query | string | 否 | 取值 `["open","closed"]` |
| `subject` | query | string | 否 | 最短 `1`；最长 `64` |
| `schoolYear` | query | string | 否 | 最短 `9`；最长 `9`；格式规则 `"^\\d{4}-\\d{4}$"` |
| `gradeLevel` | query | integer | 否 | 最小 `1`；最大 `12` |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 见引用类型 |
| `from` | query | [Timestamp](api-models.md#timestamp) | 否 | 发布时间下界，包含；与to组成[from,to)。 |
| `to` | query | [Timestamp](api-models.md#timestamp) | 否 | 发布时间上界，不包含；必须晚于from。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherTaskPage](api-models.md#teachertaskpage) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A37

**任务概览**　`GET /api/v1/teacher/tasks/{taskId}`

发布教师读取固定班级范围、锁定试卷摘要、题号导航及收卷阅卷进度。现行任教关系撤销不剥夺其既有任务权限。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherTaskDetail](api-models.md#teachertaskdetail) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A38

**发布试卷**　`POST /api/v1/teacher/tasks`

真实身份校验后按requestId取得数据库事务级互斥锁再读取任务，READ COMMITTED。首次令tasks.id=requestId，锁卷、建任务和完整固定名单同事务提交；同学年各班均须有有效学生，跨班重复学生拒绝。重放比较规范化后的paperId/title/instructions/classIds和原发布者，匹配返回原任务及当前状态，不重查现任教或名单；同键不同参数/发布者409。并发冲突回滚整单，包括锁卷。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[PublishTaskRequest](api-models.md#publishtaskrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 本次发布客户端生成的UUID；首次发布复用为tasks.id，重试保持同值。 |
| `paperId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `classIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `100`；接收班级输入集合；后端将UUID规范化后去重排序，并用于重放比较。 |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `instructions` | string | 否 | 默认 `""`；最短 `0`；最长 `10000` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [PublishTaskCreated](api-models.md#publishtaskcreated) | 成功 |
| 200 | [PublishTaskReplayed](api-models.md#publishtaskreplayed) | 相同请求的成功重放；replayed=true |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`PUBLISH_REQUEST_CONFLICT`、`SCOPE_CONFLICT`、`STATE_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A39

**结束任务**　`POST /api/v1/teacher/tasks/{taskId}/close`

无业务请求体。锁定任务后结束，关闭后拒绝学生开始/保存/交卷但保留草稿；重复结束返回原closedAt，不重新开放，不自动提交学生答案。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [CloseTaskResult](api-models.md#closetaskresult) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A40

**收卷名单**　`GET /api/v1/teacher/tasks/{taskId}/collection`

发布教师按固定名单查询。未开始、答题中、已提交分别显示；不返回未提交的逐题草稿内容。人数进度应用task/class筛选，分页只影响items。 progress按task/class统计，不因姓名搜索或状态过滤而截断；total只计当前items过滤结果。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 必须属于该任务固定接收班级；为空表示全部授权班级。 |
| `answerStatus` | query | string | 否 | 取值 `["not_started","draft","submitted"]` |
| `gradingStatus` | query | string | 否 | 取值 `["not_submitted","pending","graded"]` |
| `keyword` | query | string | 否 | 最短 `0`；最长 `100`；姓名或快照学号 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [CollectionPage](api-models.md#collectionpage) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`SCOPE_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A41

**阅卷队列**　`GET /api/v1/teacher/tasks/{taskId}/grading-queue`

仅已提交作答。student模式先按学生任务分组再分页；question模式按指定题的答案分页。固定快照学号及编号排序；保存后查剩余集合，游标到尾仍有待阅时回到队首，不能页码加一。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `mode` | query | string | 否 | 取值 `["student","question"]`；默认 `"student"` |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 必须属于该任务固定接收班级；为空表示全部授权班级。 |
| `paperItemId` | query | [UUID](api-models.md#uuid) | 否 | mode=question时必填，必须属于本任务试卷；mode=student时不接受该筛选。 |
| `reviewStatus` | query | string | 否 | 取值 `["pending","graded","all"]`；默认 `"pending"` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `cursor` | query | string | 否 | 最短 `1`；最长 `4096`；服务器不透明游标，绑定模式、任务、班级、题目及筛选；改变筛选后重置。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [GradingQueue](api-models.md#gradingqueue) | 成功 |

本接口业务错误：`INVALID_CURSOR`、`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`SCOPE_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A42

**读取已提交整卷**　`GET /api/v1/teacher/tasks/{taskId}/submissions/{taskStudentId}`

核对taskStudentId属于taskId且已经提交；未提交只允许在收卷名单查看状态，不暴露草稿。整卷读取、逐题确认，读取不增加version。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `taskStudentId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [SubmissionDetail](api-models.md#submissiondetail) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`NOT_SUBMITTED`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A43

**读取单题答案**　`GET /api/v1/teacher/tasks/{taskId}/answers/{answerId}`

核对答案任务、试卷及已提交状态，返回教师题面、参考答案、实际答案、当前评分/草稿及共享版本；不得把该结构用于学生响应。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `answerId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherAnswer](api-models.md#teacheranswer) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`NOT_SUBMITTED`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A44

**保存评分草稿**　`PUT /api/v1/teacher/tasks/{taskId}/answers/{answerId}/grading-draft`

仅任务发布教师操作已提交答案。旧版本条件更新并加一；允许草稿分数为空，非空不得超过题目满分。正式得分保持不变。成功返回answer.version，确认评分须使用该新版本。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `answerId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[SaveGradingDraftRequest](api-models.md#savegradingdraftrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `score` | [Score](api-models.md#score) 或 null | 是 | 见引用模型及业务规则 |
| `comment` | string | 是 | 最短 `0`；最长 `10000` |
| `expectedVersion` | integer | 是 | 最小 `1` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [GradeSaveResult](api-models.md#gradesaveresult) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`NOT_SUBMITTED`、`VERSION_CONFLICT`、`SCORE_OUT_OF_RANGE`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A45

**放弃评分草稿**　`DELETE /api/v1/teacher/tasks/{taskId}/answers/{answerId}/grading-draft`

查询参数expectedVersion是读取时同一答案记录版本。仅清除草稿，保留正式评分；实际更新时加一并返回新版本。已经无草稿且版本匹配可返回当前版本；旧版本仍409。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `answerId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `expectedVersion` | query | integer | 是 | 最小 `1` |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [GradeSaveResult](api-models.md#gradesaveresult) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`NOT_SUBMITTED`、`VERSION_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A46

**确认单题评分**　`PUT /api/v1/teacher/tasks/{taskId}/answers/{answerId}/grade`

锁定并检查已提交、当前教师权限及版本，正式分数/评语/教师/时间/来源与清草稿在一个事务完成；实际更新共享版本只加一。任务关闭后仍允许评分。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `answerId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[ConfirmGradeRequest](api-models.md#confirmgraderequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `score` | [Score](api-models.md#score) | 是 | 见引用模型及业务规则 |
| `comment` | string | 是 | 最短 `0`；最长 `10000` |
| `expectedVersion` | integer | 是 | 最小 `1` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [GradeSaveResult](api-models.md#gradesaveresult) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`NOT_SUBMITTED`、`VERSION_CONFLICT`、`SCORE_OUT_OF_RANGE`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A47

**单次试卷分析**　`GET /api/v1/teacher/tasks/{taskId}/analysis`

发布教师读取同一task/class范围；完整已阅才计平均、最高、最低与分布，单题使用该题已评分人数。得分率按本题满分换算，不写死100分。客观题correctRate本版为已评分中满分份数比例；主观题null。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 必须属于该任务固定接收班级；为空表示全部授权班级。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TaskAnalysis](api-models.md#taskanalysis) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`SCOPE_CONFLICT`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A48

**成绩矩阵**　`GET /api/v1/teacher/tasks/{taskId}/results`

按固定接收学生分页，题列按锁定题序。同一class过滤应与A47一致；未提交不公开草稿，待阅分数null；answerId定位已提交的具体答案。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 必须属于该任务固定接收班级；为空表示全部授权班级。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TaskResultsPage](api-models.md#taskresultspage) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`SCOPE_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A49

**我的任务**　`GET /api/v1/student/tasks`

仅当前登录学生的固定接收任务；不接受studentId指定他人。已转班/离班仍按固定接收名单展示，停用账号停止访问。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 最短 `0`；最长 `100`；按任务名称匹配，长度不超过100。 |
| `taskStatus` | query | string | 否 | 取值 `["open","closed"]` |
| `answerStatus` | query | string | 否 | 取值 `["not_started","draft","submitted"]` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentTaskPage](api-models.md#studenttaskpage) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A50

**学生任务详情和草稿恢复**　`GET /api/v1/student/tasks/{taskId}`

返回当前学生专用白名单视图。发布已有taskStudentId不等于已开始。读取不变更状态、不创建答案、不加版本；关闭未交也能只读恢复本人草稿；已提交仅摘要及回执，无题目答案和评分。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentTaskView](api-models.md#studenttaskview) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A51

**开始或继续答题**　`POST /api/v1/student/tasks/{taskId}/start`

无业务请求体。已有学生任务从not_started变draft并记录服务端开始时间；开放已开始不重写时间，已提交直接返回submitted视图；关闭未交409TASK_CLOSED，草稿改由A50只读恢复。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentTaskView](api-models.md#studenttaskview) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`STATE_CONFLICT`、`TASK_CLOSED`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A52

**保存一道题答案**　`PUT /api/v1/student/tasks/{taskId}/answers/{paperItemId}`

当前登录学生+taskId定位自己的学生任务，paperItemId定位卷内题。仅open且draft可写；版本0只用于创建，已有记录旧版本必须匹配。答案结构、选项集合、空数与题型校验；保存成功更新最近保存时间。学生不能改评分字段。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `paperItemId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[SaveStudentAnswerRequest](api-models.md#savestudentanswerrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerContent` | [AnswerValue](api-models.md#answervalue) | 是 | 见引用模型及业务规则 |
| `expectedVersion` | integer | 是 | 最小 `0`；首次保存0；已有记录使用读取版本 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [SavedStudentAnswer](api-models.md#savedstudentanswer) | 成功 |
| 201 | [SavedStudentAnswer](api-models.md#savedstudentanswer) | 第一次保存，创建answerId且version=1 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`STATE_CONFLICT`、`TASK_CLOSED`、`VERSION_CONFLICT`、`INVALID_ANSWER`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A53

**正式交卷**　`POST /api/v1/student/tasks/{taskId}/submit`

同一事务锁定任务与学生任务；先判断已提交并返回原回执，再判断任务关闭/版本。未提交时版本清单恰好覆盖全卷，补齐空白答案、标记提交、客观题规则评分一并提交。答卷不能用旧整卷表单绕过逐题保存。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[SubmitAnswersRequest](api-models.md#submitanswersrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerVersions` | 数组＜object＞ | 是 | 最少项 `1` |

内嵌字段 `answerVersions[]`（该对象存在时）：

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `paperItemId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `version` | integer | 是 | 最小 `0` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentReceipt](api-models.md#studentreceipt) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`STATE_CONFLICT`、`TASK_CLOSED`、`VERSION_CONFLICT`、`INVALID_VERSION_SET`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A54

**提交回执**　`GET /api/v1/student/tasks/{taskId}/receipt`

只读取本人已提交结果，重复读取不重新提交。未提交409NOT_SUBMITTED；返回任务、学生任务、状态和原提交时间，不含分数。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentReceipt](api-models.md#studentreceipt) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`NOT_SUBMITTED`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## 后续预留接口

以下仅保留方向，不生成空响应接口，也不计入54项首轮实现验收。

| 编号 | 路径 | 已知必填筛选 | 状态 |
| --- | --- | --- | --- |
| R01 | `/teacher/learning/students/{studentId}` | `subject`, `from`, `to` | 指标及返回模型另行确定 |
| R02 | `/teacher/learning/classes/{classId}` | `subject`, `from`, `to` | 指标及返回模型另行确定 |
| R03 | `/teacher/learning/grades/{gradeLevel}` | `schoolYear`, `subject`, `from`, `to` | 指标及返回模型另行确定 |

## 第一阶段校验范围

OpenAPI结构、模型引用、54项操作计数、参数位置、示例模型及字段白名单通过静态校验。校验结果详见[校验记录](api-stage1-checks.md)。这是第一阶段历史静态校验；当前基础服务的权限、事务、会话和浏览器验证见 [后端验收](../backend/ACCEPTANCE.md)。

