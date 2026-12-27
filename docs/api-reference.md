# 青卷 API 请求与返回字段参考 V1

日期：2026-11-17。保留**90个操作编号**，其中**85项当前可用**，**图片识题A62—A66共5项已归档**；另有班级与年级2个学情接口预留。归档接口当前只返回统一不可用错误，原请求模型用于追溯，见[归档说明](question-recognition-archive.md)。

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
| [A35](#a35) | POST | `/teacher/classes/{classId}/students/{studentId}/reset-password` | 重置学生密码 |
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
| [A55](#a55) | POST | `/teacher/questions/import` | 核对已登记的 V1 原包回执 |
| [A56](#a56) | GET | `/teacher/knowledge-nodes` | 查询知识点目录 |
| [A57](#a57) | GET | `/teacher/knowledge-nodes/{nodeId}` | 读取目录节点 |
| [A58](#a58) | POST | `/teacher/knowledge-nodes` | 创建目录节点 |
| [A59](#a59) | PATCH | `/teacher/knowledge-nodes/{nodeId}` | 保存目录可变信息 |
| [A60](#a60) | GET | `/teacher/knowledge-nodes/{nodeId}/usage` | 读取目录节点使用情况 |
| [A61](#a61) | DELETE | `/teacher/questions/{questionId}` | 删除本人草稿 |
| [A62](#a62) | POST | `/teacher/question-recognitions` | 已归档：上传题图创建识别任务 |
| [A63](#a63) | GET | `/teacher/question-recognitions` | 已归档：查询本人图片识别任务 |
| [A64](#a64) | GET | `/teacher/question-recognitions/{jobId}` | 已归档：读取识别进度与建议 |
| [A65](#a65) | POST | `/teacher/question-recognitions/{jobId}/runs` | 已归档：主动重试识别或知识点推荐 |
| [A66](#a66) | GET | `/teacher/question-recognitions/{jobId}/files/{fileId}` | 已归档：鉴权读取识别原图 |
| [A67](#a67) | GET | `/teacher/learning/students` | 学生分析选择列表 |
| [A68](#a68) | GET | `/teacher/learning/students/{studentId}` | 学生个人跨任务分析 |
| [A69](#a69) | POST | `/teacher/question-import-jobs` | 上传V3 ZIP并保存草稿、启动知识点匹配 |
| [A70](#a70) | GET | `/teacher/question-import-jobs` | 查询本人ZIP知识点匹配批次 |
| [A71](#a71) | GET | `/teacher/question-import-jobs/{jobId}` | 读取匹配批次、逐题建议及疑点 |
| [A72](#a72) | POST | `/teacher/question-import-jobs/{jobId}/runs` | 主动重试失败项或重新匹配 |
| [A73](#a73) | GET | `/teacher/questions/catalog` | 读取题库已关联的知识点 |
| [A74](#a74) | GET | `/teacher/tasks/{taskId}/analysis/questions/{paperItemId}/respondents` | 读取逐题作答分组名单 |
| [A75](#a75) | GET | `/student/tasks/{taskId}/submission-status` | 核对本人收卷状态 |
| [A76](#a76) | GET | `/teacher/learning/students/{studentId}/knowledge/{pointId}/answers` | 读取学生在指定考点的跨试卷作答 |
| [A77](#a77) | GET | `/admin/teachers` | 分页查询教师账号 |
| [A78](#a78) | POST | `/admin/teachers` | 创建教师账号 |
| [A79](#a79) | PATCH | `/admin/teachers/{teacherId}` | 修改教师姓名、状态或管理员身份 |
| [A80](#a80) | POST | `/admin/teachers/{teacherId}/reset-password` | 重置教师密码 |
| [A81](#a81) | GET | `/admin/audit-log` | 分页查询管理操作记录 |
| [A82](#a82) | GET | `/teacher/subjects` | 读取固定学科列表 |
| [A83](#a83) | GET | `/teacher/classes/rollover/preview` | 预览全校升年级与毕业 |
| [A84](#a84) | POST | `/teacher/classes/rollover/preview` | 以空请求体预览全校升年级与毕业 |
| [A85](#a85) | POST | `/teacher/classes/rollover` | 确认执行升年级与毕业 |
| [A86](#a86) | GET | `/teacher/classes/rollover/operations` | 分页查询升年级操作记录 |
| [A87](#a87) | POST | `/teacher/classes/rollover/operations/{operationId}/undo` | 撤回一次升年级 |
| [A88](#a88) | GET | `/teacher/classes/rollover/reminder` | 查询本夏季是否提醒管理员升年级 |
| [A89](#a89) | POST | `/teacher/papers/auto-assembly/scope` | 统计自动组卷范围并给出默认分配 |
| [A90](#a90) | POST | `/teacher/papers/auto-assembly/draw` | 按知识点随机抽取可用题 |
| [A91](#a91) | POST | `/teacher/papers/auto-assembly/mastery` | 读取组卷用的知识点掌握情况 |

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

仅当前发布教师；从本人全部历史任务（含已结束任务）一次一致读取四项计数及两组有界任务摘要，不读取完整答案。recentTasks按发布时间倒序、任务编号升序；pendingTasks仅待阅份数大于0，按发布时间正序、任务编号升序。两组可重叠，指标不由截取列表累加。asOf是本次统一计算时点，不是跨请求版本。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `recentLimit` | query | integer | 否 | 默认 `5`；最小 `1`；最大 `20`；最近发布任务数量；与待阅列表独立截取。 |
| `pendingLimit` | query | integer | 否 | 默认 `5`；最小 `1`；最大 `20`；优先待阅任务数量；包括已截止、已结束任务，按发布先后截取。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherDashboard](api-models.md#teacherdashboard) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A06

**分页查询题库**　`GET /api/v1/teacher/questions`

全校教师可读非草稿题，草稿仅管理员可见；knowledgeNodeIds使用节点编号、含后代点，knowledgeMatch任一/全部按题目去重，名称不再作为分类过滤依据。keyword字面包含匹配题面或目录名称。默认active、每页20、最多100，默认按更新时间和编号稳定排序。order=created 按录入或导入时间从新到旧，整批题目保持包内顺序。 includeFace=true 为每题附上有长度限制的题干、选项和填空数。 includeRecentlyUsed=true 时为每题附上当前教师同学科其他未归档试卷中最近一次使用记录。hideRecentlyUsed=true 时隐藏这些题目，筛选和分页仍按隐藏后的结果计算。这两项都需要 subject。exceptPaperId 排除当前正在编辑的本人试卷。 gradeLevel 只返回至少有一个知识点位于该年级册书下的题目，上册和下册都算同一年级；省略时不按年级筛选。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100`；按该资源说明搜索；空串等同不筛选。 |
| `questionType` | query | [QuestionType](api-models.md#questiontype) | 否 | 见引用类型 |
| `subject` | query | string | 否 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `status` | query | string | 否 | 取值 `["draft","active","archived","all"]`；默认 `"active"` |
| `knowledgeNodeIds` | query | string | 否 | 逗号分隔的最多100个目录UUID；可为任一层，按后代具体点匹配。重复编号按同一节点处理。 |
| `knowledgeMatch` | query | string | 否 | 取值 `["any","all"]`；默认 `"any"` |
| `order` | query | string | 否 | 取值 `["updated","created"]`；默认 `"updated"`；updated 按更新时间排序；created 按录入或导入时间从新到旧，批次内按导入包顺序。 |
| `includeFace` | query | boolean | 否 | 默认 `false`；传 true 返回题面预览，省略或传 false 时维持原摘要。只接受 true 或 false。完整题面使用详情接口。 |
| `includeRecentlyUsed` | query | boolean | 否 | 默认 `false`；传 true 返回最近用过标记。只接受 true 或 false。 |
| `hideRecentlyUsed` | query | boolean | 否 | 默认 `false`；传 true 隐藏当前教师同学科其他未归档试卷用过的题目。只接受 true 或 false。 |
| `exceptPaperId` | query | [UUID](api-models.md#uuid) | 否 | 当前正在编辑的本人试卷，不计入最近用过。 |
| `gradeLevel` | query | integer | 否 | 最小 `1`；最大 `12`；只返回至少有一个知识点位于该年级册书下的题目。上册和下册都算同一年级。省略时结果与现在相同。 |

请求头：`X-CSRF-Token` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionPage](api-models.md#questionpage) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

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
| 200 | [QuestionReadDetail](api-models.md#questionreaddetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`FORBIDDEN`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A08

**新建题库题目**　`POST /api/v1/teacher/questions`

创建教师与UUID由服务器确定，初始active。严格验证五题型、选项编号、答案引用、空位及图片数量；新增引用仅限本人上传的图片。JSON分值按十进制解析，拒绝超范围或超过两位小数，不自动舍入；答案正文不trim。创建结果未知时不自动重发，相同内容不代表同一记录。 知识归属只接受knowledgePointIds；先锁对象并检查编辑令牌，再锁点及祖先校验。返回knowledgeGroups和独立knowledgeTags仅为只读展示。题库关联按差异更新；卷内只写冻结快照，不改题库。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[QuestionCreateCommand](api-models.md#questioncreatecommand)。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [QuestionReadDetail](api-models.md#questionreaddetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`INVALID_QUESTION`、`VALIDATION_ERROR`、`FORBIDDEN`、`INVALID_KNOWLEDGE_SELECTION`。

声明的错误HTTP状态：400、401、403、404、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A09

**完整保存题目**　`PUT /api/v1/teacher/questions/{questionId}`

仅管理员；锁题后检查原样expectedUpdatedAt，再检查归档状态。归档题只读，须先恢复；返回409 STATE_CONFLICT。整体保存内容与默认分值，新引用仅本人上传；可保留锁定后的服务器旧题面已有合法图片编号，不能信客户端旧编号或用一般读取权限推导引用权。同内容不推进更新时间，旧令牌仍409；JSON分值按十进制检查，不舍入。已加入试卷的副本不联动修改。 知识归属只接受knowledgePointIds；先锁对象并检查编辑令牌，再锁点及祖先校验。返回knowledgeGroups和独立knowledgeTags仅为只读展示。题库关联按差异更新；卷内只写冻结快照，不改题库。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `questionId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[QuestionSaveCommand](api-models.md#questionsavecommand)。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionReadDetail](api-models.md#questionreaddetail) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`INVALID_QUESTION`、`VALIDATION_ERROR`、`FORBIDDEN`、`STATE_CONFLICT`、`INVALID_KNOWLEDGE_SELECTION`、`RECOGNITION_ARCHIVED`、`MATCHING_REVIEW_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A10

**修改题目可用状态**　`PATCH /api/v1/teacher/questions/{questionId}/status`

仅管理员；锁题后校验原样expectedUpdatedAt。归档后只允许read、restore，恢复active后允许read、edit、archive。同状态有效请求不推进更新时间，旧令牌仍返回409。归档、恢复均保留题目编号、历史副本及图片，不物理删除。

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

本接口业务错误：`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`FORBIDDEN`、`INVALID_KNOWLEDGE_SELECTION`、`INVALID_QUESTION`、`STATE_CONFLICT`。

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

正常身份按上传归属或合法题目/试卷使用关系授权，编号本身不授权。学生走冻结 task_students 和 paper_items，不按当前班级重验。未开始须任务开放且无个人限时才可读题图，已开始未交且已开放可只读（包括到期或手动结束）。已提交者在整卷正式阅完后可读本人失分题的题干和选项配图，任务开放期间也可读取。同图任一合法分配可授权，教师规则照常。返回原始字节、真实 Content-Type、nosniff、private,no-store 及追踪号。元数据存在而文件缺失返回503。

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

普通教师只看到自己创建的试卷。管理员默认看到全部试卷，owner=mine 时只看自己的；他人试卷只读，名称关键词按字面包含匹配，学科去首尾空格后精确匹配；status默认all，包含归档。按updatedAt倒序、id稳定排序；列表不返回完整题目内容。可按gradeLevel或gradeScope=teaching筛选；teaching时包含本人尚未标注年级的草稿。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100`；按该资源说明搜索；空串等同不筛选。 |
| `subject` | query | string | 否 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `status` | query | string | 否 | 取值 `["draft","locked","archived","all"]`；默认 `"all"` |
| `owner` | query | string | 否 | 取值 `["all","mine"]`；默认 `"all"`；管理员可按全部或只看自己筛选；普通教师忽略该参数，只看到自己的记录。 |
| `gradeLevel` | query | integer | 否 | 最小 `1`；最大 `12`；按单一适用年级筛选，1—12。与gradeScope同时出现时以gradeLevel为准。 |
| `gradeScope` | query | string | 否 | 取值 `["teaching","all"]`；teaching表示当前教师在任且班级为active的任教年级；all表示不按任教年级收窄。无任教班级时teaching回退为不筛选。 |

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

创建教师由当前身份确定，允许空草稿。整卷最多999题及2 MiB JSON，同一事务保存父卷和全部卷内项，成功返回完整paper和所有新项itemIdMap。新sourceQuestionId可为空；非空须为同学科且active的题库题，不限创建人。图片引用由服务器核对本人上传、该来源题，以及非草稿题库题已用图片，不能借一般读取权授权。来源归档返回409 STATE_CONFLICT，来源不可访问404，跨学科或非法引用422 INVALID_QUESTION。 知识归属只接受knowledgePointIds；先锁对象并检查编辑令牌，再锁点及祖先校验。返回knowledgeGroups和独立knowledgeTags仅为只读展示。题库关联按差异更新；卷内只写冻结快照，不改题库。新增项可填写卷内解题解析 explanation，省略时视为空。来源题目含非空白解析时采用题目解析并返回 explanationFromQuestion，卷上另写的解析不进入快照；未改写快照的保存保留已冻结解析。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[PaperCreateRequest](api-models.md#papercreaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短 `1`；最长 `200` |
| `subject` | string | 是 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `description` | string | 否 | 默认 `""`；最短 `0`；最长 `10000` |
| `gradeLevel` | integer / null | 否 | 最小 `1`；最大 `12`；可选适用年级，1—12；空表示尚未标注。 |
| `items` | 数组＜[NewPaperItemInput](api-models.md#newpaperiteminput)＞ | 否 | 默认 `[]`；最少项 `0`；最多项 `999` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [PaperSaveResult](api-models.md#papersaveresult) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`INVALID_QUESTION`、`VALIDATION_ERROR`、`FORBIDDEN`、`STATE_CONFLICT`、`INVALID_KNOWLEDGE_SELECTION`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A16

**完整保存试卷草稿**　`PUT /api/v1/teacher/papers/{paperId}`

仅创建教师。先锁父卷，校验原样expectedUpdatedAt，再检查draft状态；旧令牌UPDATE_CONFLICT，非草稿PAPER_LOCKED。整卷替换、遗漏旧项即删除；最多999题及2 MiB，不能分批替代整卷保存。现有项须属于本卷，sourceQuestionId不可重绑；新增项null正式编号并附唯一clientItemKey。新来源须同科且为active的题库题，不限创建人；旧来源后续修改或归档不阻止保存，不回源覆盖卷内快照。图片授权取自本人上传、该项真实来源、本卷已有图片，以及非草稿题库题已用图片，不能信客户端旧图片集合。父卷和所有增删内容顺序分值一起提交，失败全回滚；仅子项变化亦推进父时间，整卷无变化不推进。正常重排延迟题序唯一约束；更换学科时先删除旧项、修改父卷、重建请求项，保留现有项编号和创建时间、变化项更新时间严格递增。成功必须同时采用paper、itemIdMap与updatedAt。 知识归属只接受knowledgePointIds；先锁对象并检查编辑令牌，再锁点及祖先校验。返回knowledgeGroups和独立knowledgeTags仅为只读展示。题库关联按差异更新；卷内只写冻结快照，不改题库。已有项省略 explanation 时保留原解析，传空字符串清除。新增项省略时视为空。来源题目含非空白解析时采用题目解析并返回 explanationFromQuestion，卷上另写的解析不进入快照；未改写快照的保存保留已冻结解析。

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
| `gradeLevel` | integer / null | 否 | 最小 `1`；最大 `12`；可选适用年级，1—12；空表示尚未标注。 |
| `items` | 数组＜[PaperItemInput](api-models.md#paperiteminput)＞ | 是 | 最少项 `0`；最多项 `999` |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 原样提交服务器最近返回的updatedAt；禁止浏览器生成或截断精度。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [PaperSaveResult](api-models.md#papersaveresult) | 成功，直接返回所述对象。 |

本接口业务错误：`RESOURCE_NOT_FOUND`、`PAPER_LOCKED`、`UPDATE_CONFLICT`、`INVALID_QUESTION`、`VALIDATION_ERROR`、`FORBIDDEN`、`STATE_CONFLICT`、`INVALID_KNOWLEDGE_SELECTION`。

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

管理员或当前任课教师可读取；历史任务不自动授予现行名单读取权限。 默认按学年、年级、班号和编号稳定排序。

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

管理员或当前任课教师可读取；历史任务不自动授予现行名单读取权限。 allowedActions仅用于界面展示，后端仍逐次验权。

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

当前教师记为建班人managedBy，不因此获得管理权；初始active。schoolYear须连续两年，学年/年级/班号组合唯一，建立后固定。创建不会自动取得任教学科资格，管理员随后通过A27配置。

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

仅管理员；锁内比较更新时间并修改名称。不接受managedBy、schoolYear、gradeLevel或classNumber的任意改写。 已归档班级只读，返回STATE_CONFLICT。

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

仅管理员；比较更新时间，存在尚未结束的学生关系时拒绝。归档不删除任务与历史关系，不自动转班，不赋予历史账号管理权。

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

管理员或当前任课教师可读取；历史任务不自动授予现行名单读取权限。 返回classUpdatedAt供完整保存时比对；历史已结束任教关系不计入teachers。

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

仅管理员；只查询账号正常的教师。keyword 去掉首尾空白后，不区分大小写地匹配展示姓名或登录账号；空白等同不筛选。成功时只返回编号和姓名，不返回登录账号、密码摘要或其他账号信息。候选角色由后端限定，客户端不能指定其他角色。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `classId` | path | [UUID](api-models.md#uuid) | 是 | 路径记录编号，使用UUID；授权仍由当前登录身份与对象归属判断。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100`；去掉首尾空白后，不区分大小写匹配展示姓名或登录账号；空串或仅空白等同不筛选。响应不包含登录账号。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherCandidatePage](api-models.md#teachercandidatepage) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A27

**整体保存任教配置**　`PUT /api/v1/teacher/classes/{classId}/teachers`

仅管理员及使用中班级；锁定班级、比较expectedUpdatedAt后，结束移除关系并创建新增关系，更新classUpdatedAt。保留历史，不覆盖关系身份和科目。所有教师必须是正常教师账号，任意失败整体回滚。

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

管理员或当前任课教师可读取；历史任务不自动授予现行名单读取权限。 仅返回未结束的当前学生关系，包含停用账号。账号维护权限另看canManage；不返回密码或登录名。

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

先验证当前有效班级读取权。管理员返回StudentDetail（含登录名、关系编号和账号更新时间）。当前任课教师返回只读资料，canManage=false，并带登录名和canResetPassword。历史任务或已结束关系不授账号管理权。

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

仅管理员，且班级在使用中。一个事务内新建role=student账号、摘要密码并建立学生关系，更新班级时间；同学号或登录名冲突不能接管既有账号，响应不返回初始密码或摘要。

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

在学生和相关班级锁内，先验证操作前唯一当前有效来源关系与sourceMembershipId，来源和目标班均须由管理员维护，目标学年须更晚；再原子结束旧关系、建立新关系并更新两班时间。已在目标班且管理权已验证时返回当前关系replayed=true；无可验证当前归属或归属冲突时拒绝，交受控维护流程，不能自行认领。 同班重放先在锁内验证当前目标关系和管理权，再识别既有结果；原sourceMembershipId可已结束，但必须属于同一学生，不据此历史关系授予权限。重放没有结束本次关系，previousMembershipId/endedAt返回null；首次续班才要求来源仍当前有效。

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

仅管理员；锁定学生及关系后重新验权，比较expectedUpdatedAt。账号停用原子撤销该学生全部旧登录；不会删除在班关系、历史任务或答案。响应不包含密码字段。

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

仅管理员；锁内验证sourceMembershipId后结束关系并更新班级时间。账号保留，currentClassId/currentMembershipId=null；离班不等于停用。离班后再次入班须受控维护流程，历史关系不能自证账号控制权。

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

**重置学生密码**　`POST /api/v1/teacher/classes/{classId}/students/{studentId}/reset-password`

管理员可重置任一使用中班级里当前在籍学生的密码；当前任课教师只能重置自己任教班级中的当前在籍学生。账号已停用但仍在籍时，管理员仍可重置。存储密码摘要并撤销该学生全部旧会话，不回显新密码。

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

普通教师只看到自己发布的任务。管理员默认看到全部任务，owner=mine 时只看自己的；他人任务只读。名称关键词按字面包含匹配。status=active只返回当前开放中任务。可按gradeLevel或gradeScope=teaching筛选任务快照年级。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 最短 `0`；最长 `100`；按任务名称匹配，长度不超过100。 |
| `status` | query | string | 否 | 取值 `["open","closed","active"]`；open为未结束（含待开始/已截止），closed为已结束，active为当前开放中。 |
| `subject` | query | string | 否 | 最短 `1`；最长 `64` |
| `schoolYear` | query | string | 否 | 最短 `9`；最长 `9`；格式规则 `"^\\d{4}-\\d{4}$"` |
| `gradeLevel` | query | integer | 否 | 最小 `1`；最大 `12` |
| `gradeScope` | query | string | 否 | 取值 `["teaching","all"]`；teaching表示当前教师在任且班级为active的任教年级；all表示不按任教年级收窄。无任教班级时teaching回退为不筛选。 |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 见引用类型 |
| `from` | query | [Timestamp](api-models.md#timestamp) | 否 | 发布时间下界，包含；与to组成[from,to)。 |
| `to` | query | [Timestamp](api-models.md#timestamp) | 否 | 发布时间上界，不包含；必须晚于from。 |
| `owner` | query | string | 否 | 取值 `["all","mine"]`；默认 `"all"`；管理员可按全部或只看自己筛选；普通教师忽略该参数，只看到自己的记录。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherTaskPage](api-models.md#teachertaskpage) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A37

**任务概览**　`GET /api/v1/teacher/tasks/{taskId}`

发布教师读取固定班级范围、锁定试卷摘要、题号导航及收卷阅卷进度。现行任教关系撤销不剥夺其既有任务权限。 状态、进度和固定范围使用一致读取；班级与学生范围取发布快照，不回用当前班名和现行名单。 三项时间配置与availability随任务返回；同次响应共用serverNow。availability按closed→expired→scheduled→active计算，到期不写status/closedAt，也不改变统计。status=open筛选仍含待开始/开放中/已截止，from/to仍按实际发布时间。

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

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A38

**发布试卷**　`POST /api/v1/teacher/tasks`

来源与CSRF及真实身份预检通过后，发布事务先取得现有名单管理互斥锁，再锁内重验身份、按requestId取得事务锁并读取既有任务，READ COMMITTED。已有任务先比较发布者及规范化paperId/title/instructions/classIds，匹配返回200/replayed=true，不再校验expectedPaperUpdatedAt、现任教、名单或试卷状态。同编号不同参数或发布者409 PUBLISH_REQUEST_CONFLICT。首发先锁本人试卷并在锁内检查原截止；未过截止再比较expectedPaperUpdatedAt，不一致409 UPDATE_CONFLICT及currentUpdatedAt，只允许非空draft/locked卷。目标班须active、同学年，当前教师有效任教对应学科，各班至少一名正常在籍学生，跨班重复学生409 SCOPE_CONFLICT。首次令tasks.id=requestId；锁卷、建任务、完整快照分配同事务提交，无答案记录。失败含锁卷全回滚。 任务时限第一阶段：可选opensAt/closesAt/timeLimitMinutes规范缺省为NULL，按同一时刻纳入原参数核对；成功重放先于截止与试卷令牌检查。首发等待锁后重新取serverNow，确认本人试卷且查无原任务后，如closesAt<=该时刻则409 PUBLISH_WINDOW_EXPIRED，无任务/锁卷残留；格式与相对先后422。发布后配置冻结。本轮只保存配置和教师侧派生状态，无真实学生计时/自动交卷。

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
| `expectedPaperUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 发布预览A14返回的原样试卷updatedAt，首次发布锁卷后比较；成功请求重放先识别原任务，不再校验该前置令牌，也不将令牌加入业务参数去重比较。 |
| `opensAt` | [Timestamp](api-models.md#timestamp) 或 null | 否 | 默认 `null`；计划开放时间；省略或NULL表示从publishedAt立即开放。允许过去时间，不能因此在发布前作答。 |
| `closesAt` | [Timestamp](api-models.md#timestamp) 或 null | 否 | 默认 `null`；任务统一硬截止；省略或NULL表示无自动截止。两项均非空时必须晚于opensAt，首发时还须晚于锁内实际发布时间。与closedAt不同。 |
| `timeLimitMinutes` | [TaskTimeLimitMinutes](api-models.md#tasktimelimitminutes) | 否 | 默认 `null` |
| `studentIds` | 数组＜[UUID](api-models.md#uuid)＞ 或 null | 否 | 默认 `null`；指定接收学生。省略或 null 表示整班。非空时可对应多个同学年班级，重复学生编号在核对前去重。非空时必须同时给出 studentClasses。每个提交的班至少要有一名被选中的学生，否则整次拒绝。任一人不合格则整次拒绝。 |
| `studentClasses` | 数组＜[StudentClassSelection](api-models.md#studentclassselection)＞ 或 null | 否 | 默认 `null`；指定学生时必填，列出每人在教师确认时所在的已选班级。省略或 null 仅用于整班。学生集合须与 studentIds 一致，班级必须属于 classIds。首发时每人当前在籍班必须与此一致，否则整次拒绝且不改各班人数。成功重放不重新核对这份班级对照。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [PublishTaskCreated](api-models.md#publishtaskcreated) | 成功 |
| 200 | [PublishTaskReplayed](api-models.md#publishtaskreplayed) | 相同请求的成功重放；replayed=true |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`PUBLISH_REQUEST_CONFLICT`、`SCOPE_CONFLICT`、`STATE_CONFLICT`、`VALIDATION_ERROR`、`UPDATE_CONFLICT`、`INVALID_QUESTION`、`PUBLISH_WINDOW_EXPIRED`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A39

**结束任务**　`POST /api/v1/teacher/tasks/{taskId}/close`

无业务请求体，仅任务发布者操作，作用于全部接收班级。同一事务锁定任务并固定关闭时点，按当时已保存答案收取所有已开始且未提交的答卷，空题记为未答，然后关闭任务。关闭时已自然到期的答卷标记为timeout，其余标记为teacher_close。未开始者保留未提交，已交者保留原回执，教师仍可阅卷。重复结束返回原closedAt，历史关闭任务的草稿不补交。任一步失败全部回滚。结果不明先读取核对，若仍开放则允许主动重试。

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

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`。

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

仅任务发布教师读取已提交作答。student模式先按学生任务分组，question模式按指定题目答案；快照学号及记录编号稳定排序。cursor普通翻页；after用于确认后从当前位置查询剩余项，与cursor互斥。锚点即使已移出待阅集合仍有效。pending到尾仍有待阅时前端回队首，all/graded到尾停止；所有计数不受reviewStatus或分页截断。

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
| `after` | query | [UUID](api-models.md#uuid) | 否 | 保存后继续的锚点；与cursor互斥。student模式为taskStudentId，question模式为answerId；在同任务/班级/题目已提交集合内定位，不要求锚点仍匹配reviewStatus。 |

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

核对答案任务、试卷及已提交状态，返回教师题面、参考答案、实际答案、当前评分/草稿及共享版本；不得把该结构用于学生响应。 传 includeExplanation=true 时另返回本卷发布时冻结的解题解析。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `answerId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `includeExplanation` | query | boolean | 否 | 默认 `false`；只接受 true 或 false。传 true 时返回 explanation，省略或传 false 时维持原响应。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherAnswerDetail](api-models.md#teacheranswerdetail) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`NOT_SUBMITTED`、`VALIDATION_ERROR`。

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

查询参数expectedVersion为同一答案记录版本。权限、已提交状态及版本匹配后，始终清除grading_draft并令version加一，即使当前草稿已NULL；正式评分与学生答案不动。此版本边界阻止迟到旧A44重新建草稿；旧版本409，不自动重发。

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

发布教师按固定task/class范围读取。整卷每题有正式得分才计均分、最高、最低与分布；单题按该题正式评分人数。评分草稿不计，0分有效。所有汇总在单次一致快照内计算，asOf不是跨请求快照令牌。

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

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`SCOPE_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A48

**成绩矩阵**　`GET /api/v1/teacher/tasks/{taskId}/results`

按固定接收学生分页，题列按锁定题序。可按快照学号或所选范围的正式总分排序。按分数排序时待阅和未交排在末尾。班级过滤与A47一致，未提交不公开草稿，待阅分数为null。answerId定位已提交的具体答案。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 必须属于该任务固定接收班级；为空表示全部授权班级。 |
| `sort` | query | string | 否 | 取值 `["number","score_asc","score_desc"]`；默认 `"number"`；可按快照学号（number）、正式总分从低到高（score_asc）或从高到低（score_desc）。同分和无完整正式总分的学生按快照学号及任务学生编号稳定排序。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TaskResultsPage](api-models.md#taskresultspage) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`SCOPE_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A49

**我的任务**　`GET /api/v1/student/tasks`

读取当前学生的固定任务分配，按发布时间倒序及任务编号稳定排序，默认每页20条、最多100条。筛选仅缩小本人范围；同时返回个人有效截止、待自动收卷标志和serverNow。读取不开始或提交作答。 includeInstructions=true 时同时返回每项任务的老师说明。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 最短 `0`；最长 `100`；按任务名称匹配，长度不超过100。 |
| `taskStatus` | query | string | 否 | 取值 `["open","closed"]` |
| `answerStatus` | query | string | 否 | 取值 `["not_started","draft","submitted"]` |
| `includeInstructions` | query | boolean | 否 | 默认 `false`；只接受 true 或 false。传 true 时每项本人任务附上老师说明，省略或传 false 时维持原摘要。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentTaskPage](api-models.md#studenttaskpage) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A50

**学生任务详情和草稿恢复**　`GET /api/v1/student/tasks/{taskId}`

一致读取当前学生固定分配、允许查看的题面及本人逐题答案和版本。未开放或个人限时开始前只给说明。自然到期后可等待自动收卷。教师提前结束会收取已开始的答卷。已提交只给回执，历史关闭任务的草稿可只读恢复。GET不执行交卷。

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

无请求体。首次开始固定服务器startedAt和effectiveDeadlineAt。仅已开放且未到期可开始；重复开始不重置，已提交返回submitted视图。题量满分来自摘要，个人限时开始前不返回题面。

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

逐题保存answerContent及expectedVersion。仅本人已开始、未结束且未到期可写；首次expectedVersion=0创建version=1，后续按版本更新并推进savedAt；每次实际写入版本+1。校验题型、选项、空数和长度；学生不可写评分。到期返回TASK_CLOSED且不改变答案，由后台收卷。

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

接收完整answerVersions，不接收整卷答案。锁内先识别已提交并返回原回执。未到期主动提交比较全部版本，到期则只按库内答案以timeout收卷。统一事务补空答案、标记提交、生成单选/多选/判断正式得分。填空/简答待人工。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[SubmitAnswersRequest](api-models.md#submitanswersrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `answerVersions` | 数组＜object＞ | 是 | 最少项 `1`；最多项 `999` |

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

只读本人正式提交回执，返回实际 submittedAt 与 submissionSource。未提交返回 NOT_SUBMITTED，读取不触发收卷。默认返回原回执。includeResult=true 附上本人阅卷状态或完整正式总分。includeReview=true 同时提供错题回顾，整卷正式阅完即可查看，任务开放期间也可读取。错题附带卷内冻结的第四级知识点及所属课时，供统计本卷主要失分考点。失分题同时附带原卷冻结的解题解析，未填写时使用卷内评分说明。两者均缺失时返回空字符串。 同时传 includeReviewPath=true 时附带冻结的目录层级。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `includeResult` | query | boolean | 否 | 默认 `false`；只接受 true 或 false。includeReview 未启用时，传 true 返回回执及成绩状态；省略或传 false 返回原回执。 |
| `includeReview` | query | boolean | 否 | 默认 `false`；只接受 true 或 false。传 true 隐含 includeResult，返回回执、成绩状态和错题回顾。 |
| `includeReviewPath` | query | boolean | 否 | 默认 `false`；仅 includeReview=true 时生效。传 true 时，知识点摘要包含冻结的单元和课时编号以及目录排序。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentReceipt](api-models.md#studentreceipt) 或 [StudentReceiptWithResult](api-models.md#studentreceiptwithresult) 或 [StudentReceiptWithReview](api-models.md#studentreceiptwithreview) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`NOT_SUBMITTED`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A55

**核对已登记的 V1 原包回执**　`POST /api/v1/teacher/questions/import`

仅接受已经成功登记或导入的原版V1 ZIP。教师会话、来源及CSRF必检。按教师、批次编号和原内容摘要查询，匹配时返回200，新增题目和图片均为0。同批次换内容返回409，未成功登记的V1包返回422 IMPORT_VERSION_CONVERSION_REQUIRED。V2包含原先成功过的包一律返回422 INVALID_IMPORT_PACKAGE，fieldErrors定位到version。新题请使用A69上传V3 ZIP。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（multipart/form-data）：[QuestionImportUploadRequest](api-models.md#questionimportuploadrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `file` | string | 是 | 格式 `"binary"`；标准 ZIP，最多50 MiB；只接受这一个字段。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionImportResult](api-models.md#questionimportresult) | 已登记的 V1 原包回执，新增题目和图片均为0 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`INVALID_IMPORT_PACKAGE`、`IMPORT_PACKAGE_CONFLICT`、`IMPORT_VERSION_CONVERSION_REQUIRED`。

声明的错误HTTP状态：400、401、403、409、413、415、422、429、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A56

**查询知识点目录**　`GET /api/v1/teacher/knowledge-nodes`

教师可读完整目录；创建和修改另要求配置的目录维护权限。名称无空白、同父唯一；编号、类型、上级和册书身份不可直接修改；目录只停用不删除。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `parentId` | query | [UUID](api-models.md#uuid) | 否 | 见引用类型 |
| `nodeType` | query | string | 否 | 取值 `["book","unit","lesson","point"]` |
| `bookId` | query | [UUID](api-models.md#uuid) | 否 | 见引用类型 |
| `keyword` | query | string | 否 | 默认 `""`；最长 `100` |
| `status` | query | string | 否 | 取值 `["active","inactive","all"]`；默认 `"all"` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [KnowledgeNodeList](api-models.md#knowledgenodelist) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A57

**读取目录节点**　`GET /api/v1/teacher/knowledge-nodes/{nodeId}`

教师可读完整目录；创建和修改另要求配置的目录维护权限。名称无空白、同父唯一；编号、类型、上级和册书身份不可直接修改；目录只停用不删除。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `nodeId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [KnowledgeNode](api-models.md#knowledgenode) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A58

**创建目录节点**　`POST /api/v1/teacher/knowledge-nodes`

教师可读完整目录；创建和修改另要求配置的目录维护权限。名称无空白、同父唯一；编号、类型、上级和册书身份不可直接修改；目录只停用不删除。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[KnowledgeNodeCreateRequest](api-models.md#knowledgenodecreaterequest)。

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

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [KnowledgeNode](api-models.md#knowledgenode) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`KNOWLEDGE_NODE_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A59

**保存目录可变信息**　`PATCH /api/v1/teacher/knowledge-nodes/{nodeId}`

教师可读完整目录；创建和修改另要求配置的目录维护权限。名称无空白、同父唯一；编号、类型、上级和册书身份不可直接修改；目录只停用不删除。使用服务器原样expectedUpdatedAt防止并发覆盖。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `nodeId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[KnowledgeNodePatchRequest](api-models.md#knowledgenodepatchrequest)。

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

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [KnowledgeNode](api-models.md#knowledgenode) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`KNOWLEDGE_NODE_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A60

**读取目录节点使用情况**　`GET /api/v1/teacher/knowledge-nodes/{nodeId}/usage`

教师可读取本人关联题目统计。具体点包含自身，上层包含所有后代点，按题目编号去重并区分可用与归档；仅统计题库及正式知识关联，不统计历史卷内副本。目录维护者额外读取全库汇总，普通教师catalogQuestions为null。不扩大题目读取权限；同次返回采用同一读取快照，跨请求数量允许变化。未知节点404；不接受查询参数或请求体。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `nodeId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [KnowledgeNodeUsage](api-models.md#knowledgenodeusage) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A61

**删除本人草稿**　`DELETE /api/v1/teacher/questions/{questionId}`



会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `questionId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |
| `expectedUpdatedAt` | query | [Timestamp](api-models.md#timestamp) | 是 | 见引用类型 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionDeleteResult](api-models.md#questiondeleteresult) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`STATE_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、429、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A62

**已归档：上传题图创建识别任务**　`POST /api/v1/teacher/question-recognitions`

2026-11-17起归档，当前版本不可用。通过现有会话、角色、来源和CSRF检查后，返回503 RECOGNITION_ARCHIVED，不读取或保存识题任务、原图，不调用供应商。下方请求模型保留供历史客户端定位；恢复需先修改代码和重新验收。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（multipart/form-data）：[RecognitionUploadRequest](api-models.md#recognitionuploadrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `files` | 数组＜string＞ | 是 | 最少项 `1`；最多项 `10` |

历史请求已归档，当前无成功返回。


本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RECOGNITION_ARCHIVED`。

声明的错误HTTP状态：401、403、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A63

**已归档：查询本人图片识别任务**　`GET /api/v1/teacher/question-recognitions`

2026-11-17起归档，当前版本不可用。通过现有会话、角色、来源和CSRF检查后，返回503 RECOGNITION_ARCHIVED，不读取或保存识题任务、原图，不调用供应商。下方请求模型保留供历史客户端定位；恢复需先修改代码和重新验收。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `status` | query | string | 否 | 取值 `["queued","running","completed","partially_failed","failed"]` |
| `requestId` | query | [UUID](api-models.md#uuid) | 否 | 见引用类型 |

请求体：无。

历史请求已归档，当前无成功返回。


本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RECOGNITION_ARCHIVED`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A64

**已归档：读取识别进度与建议**　`GET /api/v1/teacher/question-recognitions/{jobId}`

2026-11-17起归档，当前版本不可用。通过现有会话、角色、来源和CSRF检查后，返回503 RECOGNITION_ARCHIVED，不读取或保存识题任务、原图，不调用供应商。下方请求模型保留供历史客户端定位；恢复需先修改代码和重新验收。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `jobId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |

请求体：无。

历史请求已归档，当前无成功返回。


本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RECOGNITION_ARCHIVED`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A65

**已归档：主动重试识别或知识点推荐**　`POST /api/v1/teacher/question-recognitions/{jobId}/runs`

2026-11-17起归档，当前版本不可用。通过现有会话、角色、来源和CSRF检查后，返回503 RECOGNITION_ARCHIVED，不读取或保存识题任务、原图，不调用供应商。下方请求模型保留供历史客户端定位；恢复需先修改代码和重新验收。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `jobId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[RecognitionRunRequest](api-models.md#recognitionrunrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `mode` | string | 是 | 取值 `["retry_failed","recognize","knowledge","quality"]` |
| `itemKeys` | array / null | 否 | 最少项 `1`；最多项 `10`；项目不可重复；省略时retry_failed选失败项，其他模式选全部非丢弃项；knowledge要求已有题目。 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

历史请求已归档，当前无成功返回。


本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RECOGNITION_ARCHIVED`。

声明的错误HTTP状态：400、401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A66

**已归档：鉴权读取识别原图**　`GET /api/v1/teacher/question-recognitions/{jobId}/files/{fileId}`

2026-11-17起归档，当前版本不可用。通过现有会话、角色、来源和CSRF检查后，返回503 RECOGNITION_ARCHIVED，不读取或保存识题任务、原图，不调用供应商。下方请求模型保留供历史客户端定位；恢复需先修改代码和重新验收。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `jobId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |
| `fileId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |

请求体：无。

历史请求已归档，当前无成功返回。


本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RECOGNITION_ARCHIVED`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A67

**学生分析选择列表**　`GET /api/v1/teacher/learning/students`

仅教师。候选为当前有权查看的在籍学生与本人历史发布任务接收者的并集，按studentId去重；班级筛选匹配当前可见关系或本人历史快照。历史身份不能授予当前其他班级或其他发布教师成绩权限。关键词按展示姓名和学号字面包含匹配。未知/重复参数和非法分页拒绝。 view=classes 按展示班级分页，同一班级和同一学生各显示一次。近90个北京时间自然日内，按所选学科最近三份完整已阅试卷的得分率等权计算。省略 subject 使用本人最近发布任务的学科。可按gradeLevel或gradeScope=teaching同时收窄学生/班级分组与classes选项。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `keyword` | query | string | 否 | 最短 `0`；最长 `100`；展示姓名或学号的字面包含匹配。 |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 关联班级：当前可见班级或本人任务的发布时班级。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `view` | query | string | 否 | 取值 `["classes"]`；指定 classes 时返回班级色块；省略时返回按学生分页的列表。 |
| `subject` | query | string | 否 | 最短 `1`；最长 `64`；班级色块使用的统计学科。 |
| `gradeLevel` | query | integer | 否 | 最小 `1`；最大 `12`；按展示班级年级筛选，1—12。 |
| `gradeScope` | query | string | 否 | 取值 `["teaching","all"]`；teaching表示当前教师在任且班级为active的任教年级；all表示不按任教年级收窄。无任教班级时teaching回退为不筛选。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [LearningStudentPage](api-models.md#learningstudentpage) 或 [LearningStudentClassPage](api-models.md#learningstudentclasspage) | 成功 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A68

**学生个人跨任务分析**　`GET /api/v1/teacher/learning/students/{studentId}`

落实原R01。仅教师，学生须属于A67同一授权候选并集；无权/未知404，授权学生在所选学科与日期无任务时200空结果。只纳入本人发布任务，时间按publishedAt左闭右开。完整已阅才能形成整卷总分和趋势，0分有效，草稿不参与。知识点使用冻结卷内快照，旧无标准编号记录只计历史未归类。任务明细分页不影响全范围指标、知识点、近期成绩与近期失分点。includeRecent=true 返回最近 6 份完整已阅成绩与最近 3 份的平均得分率。includeRecentLossPoints=true 独立返回最近 3 份有正式评分的答卷中最多 10 个失分考点。GET 不保存或交卷。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `studentId` | path | [UUID](api-models.md#uuid) | 是 | 稳定学生编号；非任务快照姓名或学号。 |
| `subject` | query | string | 是 | 最短 `1`；最长 `64`；去首尾空白后精确匹配，一个学科。 |
| `from` | query | [Timestamp](api-models.md#timestamp) | 是 | UTC、Z结尾，任务发布时间起点（包含）。 |
| `to` | query | [Timestamp](api-models.md#timestamp) | 是 | UTC、Z结尾，任务发布时间终点（不包含），须晚于from。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `includeRecent` | query | boolean | 否 | 默认 `false`；只接受 true 或 false。传 true 时返回 recent，省略或传 false 时维持原响应。 |
| `includeRecentLossPoints` | query | boolean | 否 | 默认 `false`；只接受 true 或 false。传 true 时返回 recentLossPoints，可单独使用。省略或传 false 时省略此字段。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentLearningAnalysis](api-models.md#studentlearninganalysis) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A69

**上传V3 ZIP并保存草稿、启动知识点匹配**　`POST /api/v1/teacher/question-import-jobs`

仅file与bookId。先全量校验完整题面，再同事务保存全部普通草稿、媒体及批次映射。AI只更新建议，教师采用后A09保存，A10逐题确认。服务器固定册书，按教师/packageId幂等；原包原册书重放不新建题、不重启AI。内容、册书或既有历史回执占用同批次编号时返回409。V2包返回422 INVALID_IMPORT_PACKAGE。模型未配置仍保存草稿并明确不可匹配。未知写结果使用原包和原册书核对重试。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（multipart/form-data）：[QuestionImportJobUploadRequest](api-models.md#questionimportjobuploadrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `file` | string | 是 | 格式 `"binary"` |
| `bookId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionImportJobCreated](api-models.md#questionimportjobcreated) | 读取成功或原请求重放 |
| 202 | [QuestionImportJobCreated](api-models.md#questionimportjobcreated) | 新建批次或运行已接受 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`INVALID_IMPORT_PACKAGE`、`IMPORT_PACKAGE_CONFLICT`、`RESOURCE_NOT_FOUND`、`INVALID_KNOWLEDGE_SELECTION`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、429、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A70

**查询本人ZIP知识点匹配批次**　`GET /api/v1/teacher/question-import-jobs`

本人批次，按创建时间倒序和编号稳定排序；仅范围内筛选、分页。匹配进度与当前草稿/可用/丢弃数量分别返回。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `bookId` | query | [UUID](api-models.md#uuid) | 否 | 见引用类型 |
| `status` | query | string | 否 | 取值 `["queued","running","completed","partially_failed","failed"]` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionImportJobPage](api-models.md#questionimportjobpage) | 读取成功或原请求重放 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A71

**读取匹配批次、逐题建议及疑点**　`GET /api/v1/teacher/question-import-jobs/{jobId}`

只读本人批次，返回原题号到题库编号映射及独立AI建议；不返回其他教师任务、密钥或原始供应商请求。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `jobId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionImportJobDetail](api-models.md#questionimportjobdetail) | 读取成功或原请求重放 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A72

**主动重试失败项或重新匹配**　`POST /api/v1/teacher/question-import-jobs/{jobId}/runs`

requestId在批次内稳定重放，同编号变参数409；acceptedRunId始终返回该请求最初登记的运行编号，job是当前批次状态。每批最多100次主动新运行。仅未确认、未丢弃草稿可执行；运行忙时409。原题号不变，不重新建题，不覆盖教师正文或已选知识点。runId及题目更新时间隔离迟到响应。未配置AI返回503，未知计费结果不自动重发。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `jobId` | path | [UUID](api-models.md#uuid) | 是 | 见引用类型 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[QuestionImportJobRunRequest](api-models.md#questionimportjobrunrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `requestId` | [UUID](api-models.md#uuid) | 是 | 见引用模型及业务规则 |
| `action` | string | 是 | 取值 `["retry_failed","rematch"]` |
| `importKeys` | 数组＜string＞ | 否 | 默认 `[]`；最少项 `0`；最多项 `100`；项目不可重复；省略或空数组表示全部当前可处理项；显式选中的题必须全部符合条件。 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionImportJobRunResult](api-models.md#questionimportjobrunresult) | 读取成功或原请求重放 |
| 202 | [QuestionImportJobRunResult](api-models.md#questionimportjobrunresult) | 新建批次或运行已接受 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`、`STATE_CONFLICT`、`MATCHING_RUN_CONFLICT`、`MATCHING_RUN_LIMIT`、`MATCHING_NOT_CONFIGURED`、`INVALID_KNOWLEDGE_SELECTION`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、429、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A73

**读取题库已关联的知识点**　`GET /api/v1/teacher/questions/catalog`

返回全校题库已关联的具体知识点编号，去重并按编号排序。可按学科及题目状态筛选。普通教师看不到草稿。符合条件的题目没有关联时返回空数组。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `subject` | query | string | 否 | 最短 `1`；最长 `64`；规范化的学科名称；去首尾空格，不接受仅空白。 |
| `status` | query | string | 否 | 取值 `["draft","active","archived","all"]`；默认 `"all"` |

请求头：`X-CSRF-Token` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionCatalog](api-models.md#questioncatalog) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A74

**读取逐题作答分组名单**　`GET /api/v1/teacher/tasks/{taskId}/analysis/questions/{paperItemId}/respondents`

发布教师按卷内固定题目、可选接收班级和作答分组分页读取名单。选项查询接受单选、多选和判断题的卷内选项。多选按单个选项筛选，同一学生在同组选项只返回一次。已作答和未作答适用所有题型，范围为已交卷答卷。返回字段使用发布时的名单快照。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 资源唯一编号；校验其属于当前身份可访问范围。 |
| `paperItemId` | path | [UUID](api-models.md#uuid) | 是 | 本次任务所用试卷的固定题目编号。 |
| `group` | query | string | 是 | 取值 `["option","answered","unanswered"]`；按选项、已作答或未作答查询。 |
| `optionId` | query | string | 否 | 最短 `1`；最长 `16`；格式规则 `"^[A-Za-z0-9_-]+$"`；仅 option 分组可提供且必填。判断题使用 true 或 false。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `classId` | query | [UUID](api-models.md#uuid) | 否 | 必须属于该任务固定接收班级；为空表示全部授权班级。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [QuestionRespondentsPage](api-models.md#questionrespondentspage) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`SCOPE_CONFLICT`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、409、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A75

**核对本人收卷状态**　`GET /api/v1/student/tasks/{taskId}/submission-status`

供答题页轻量核对。本人的未开始或草稿答卷返回空回执。正式提交后返回已确认的回执。读取不执行收卷，不返回答案、试题或成绩。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `taskId` | path | [UUID](api-models.md#uuid) | 是 | 任务编号，只能读取当前学生本人的任务分配。 |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentSubmissionStatus](api-models.md#studentsubmissionstatus) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A76

**读取学生在指定考点的跨试卷作答**　`GET /api/v1/teacher/learning/students/{studentId}/knowledge/{pointId}/answers`

仅限教师本人发布任务中的目标学生。按当前学科和任务发布时间范围筛选，再依据卷内完整冻结快照的考点编号归类。recent-losses 沿用 A68 最近失分的统计口径，先按交卷时间取范围内最近 3 份至少有一题正式评分的已交答卷，再返回该考点的正式失分题次，包含已判失分的未作答。all 返回已交答卷中有实际作答的题次，包含待阅。同一道题在不同答卷中的作答分别列出。单题内容通过 A43 读取。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `studentId` | path | [UUID](api-models.md#uuid) | 是 | 稳定学生编号；非任务快照姓名或学号。 |
| `pointId` | path | [UUID](api-models.md#uuid) | 是 | 卷内冻结的第四级考点编号。 |
| `subject` | query | string | 是 | 最短 `1`；最长 `64`；去首尾空白后精确匹配，一个学科。 |
| `mode` | query | string | 是 | 取值 `["recent-losses","all"]`；recent-losses 为近期失分题次，all 为实际作答题次。 |
| `from` | query | [Timestamp](api-models.md#timestamp) | 否 | UTC、Z结尾，任务发布时间起点（包含）。与 to 一同提供，recent-losses 必须提供。 |
| `to` | query | [Timestamp](api-models.md#timestamp) | 否 | UTC、Z结尾，任务发布时间终点（不包含），须晚于 from。与 from 同时省略仅适用于 all，表示全部时间。 |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [StudentKnowledgeAnswersPage](api-models.md#studentknowledgeanswerspage) | 成功 |

本接口业务错误：`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`VALIDATION_ERROR`。

声明的错误HTTP状态：401、403、404、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A77

**分页查询教师账号**　`GET /api/v1/admin/teachers`

仅管理员。返回任教班级、未收卷任务和未批改完的已交卷次数，供停用前提示。不返回密码。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |
| `keyword` | query | string | 否 | 默认 `""`；最短 `0`；最长 `100` |
| `status` | query | string | 否 | 取值 `["active","disabled","all"]`；默认 `"active"` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherAccountPage](api-models.md#teacheraccountpage) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A78

**创建教师账号**　`POST /api/v1/admin/teachers`

仅管理员。可同时授予管理员。不强制首次改密。登录名重复返回 DUPLICATE_LOGIN_NAME。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[TeacherCreateRequest](api-models.md#teachercreaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 是 | 最短 `1`；最长 `80` |
| `loginName` | string | 是 | 最短 `3`；最长 `64`；格式规则 `"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"` |
| `initialPassword` | string | 是 | 最短 `15`；最长 `128` |
| `isAdmin` | boolean | 否 | 见引用模型及业务规则 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 201 | [TeacherAccount](api-models.md#teacheraccount) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`、`STATE_CONFLICT`、`UPDATE_CONFLICT`、`DUPLICATE_LOGIN_NAME`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A79

**修改教师姓名、状态或管理员身份**　`PATCH /api/v1/admin/teachers/{teacherId}`

仅管理员。停用会撤销该教师的会话。不能停用自己、取消自己的管理员身份，也不能移除最后一位在职管理员，这些情况返回 STATE_CONFLICT。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `teacherId` | path | [UUID](api-models.md#uuid) | 是 | 教师账号编号。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[TeacherUpdateRequest](api-models.md#teacherupdaterequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `name` | string | 否 | 最短 `1`；最长 `80` |
| `status` | string | 否 | 取值 `["active","disabled"]` |
| `isAdmin` | boolean | 否 | 见引用模型及业务规则 |
| `expectedUpdatedAt` | [Timestamp](api-models.md#timestamp) | 是 | 见引用模型及业务规则 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherAccount](api-models.md#teacheraccount) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`、`STATE_CONFLICT`、`UPDATE_CONFLICT`、`DUPLICATE_LOGIN_NAME`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A80

**重置教师密码**　`POST /api/v1/admin/teachers/{teacherId}/reset-password`

仅管理员。新密码不能与当前密码相同。重置后撤销该教师的全部会话。响应和审计都不含密码。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `teacherId` | path | [UUID](api-models.md#uuid) | 是 | 教师账号编号。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[TeacherPasswordResetRequest](api-models.md#teacherpasswordresetrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `newPassword` | string | 是 | 最短 `15`；最长 `128` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [TeacherPasswordResetResult](api-models.md#teacherpasswordresetresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`、`STATE_CONFLICT`、`UPDATE_CONFLICT`、`DUPLICATE_LOGIN_NAME`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A81

**分页查询管理操作记录**　`GET /api/v1/admin/audit-log`

仅管理员。按时间倒序。记录谁、何时、做了什么、对象是谁，不含密码。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [AuditLogPage](api-models.md#auditlogpage) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A82

**读取固定学科列表**　`GET /api/v1/teacher/subjects`

教师录入和筛选使用的学科，顺序即界面顺序。列表写在服务代码中；需要新增学科时改代码后重新部署。筛选接口仍接受列表之外的历史字符串，写入接口不接受。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [SubjectCatalog](api-models.md#subjectcatalog) | 成功 |

本接口业务错误：`FORBIDDEN`。

声明的错误HTTP状态：401、403、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A83

**预览全校升年级与毕业**　`GET /api/v1/teacher/classes/rollover/preview`

仅管理员。不选择班级，由服务端确定仍有在籍学生的最晚学年，预览一至五年级升入下一学年、六年级毕业。班名去掉首尾空白后，接受「年级×100+班号」或同一数字加「班」。本接口全年可调用且不写入。confirmAllowed 为 false 时 confirmBlockReason 说明当前不能确认：上海时区不在 7 月 1 日至 9 月 30 日，或来源学年不是刚结束的学年。预览说明会写明尚未写入任何数据。来源班仍有未结束且未交齐的任务时，taskWarnings 列出这些任务，不阻断确认；六年级会说明停用后不能再完成。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [RolloverPreview](api-models.md#rolloverpreview) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A84

**以空请求体预览全校升年级与毕业**　`POST /api/v1/teacher/classes/rollover/preview`

与 GET 预览相同，不写入。请求体必须是空对象。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[RolloverPreviewRequest](api-models.md#rolloverpreviewrequest)。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [RolloverPreview](api-models.md#rolloverpreview) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`UPDATE_CONFLICT`、`STATE_CONFLICT`、`DUPLICATE_CLASS`、`MEMBERSHIP_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A85

**确认执行升年级与毕业**　`POST /api/v1/teacher/classes/rollover`

仅管理员。在一个事务中按预览令牌执行。服务器时钟按 Asia/Shanghai 计算：只允许 7 月 1 日至 9 月 30 日，且来源学年 YYYY-(YYYY+1) 的当前公历年必须等于 YYYY+1，否则分别返回 ROLLOVER_OUTSIDE_WINDOW 或 ROLLOVER_YEAR_MISMATCH，不写入。撤回不受该窗口限制。令牌与当前数据不一致、来源学年已有未撤回的升年级，或目标状态不安全时拒绝，不部分写入。新建目标班沿用原班有无「班」字；已有同年级同班号则沿用，两种班名都可。一至五年级沿用续班规则进入目标班，不复制任教；六年级结束在班关系、停用学生账号并归档班级。历史任务、作答和分析仍留在原班。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[RolloverConfirmRequest](api-models.md#rolloverconfirmrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `previewToken` | string | 是 | 最短 `64`；最长 `64`；格式规则 `"^[0-9a-f]{64}$"` |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [RolloverResult](api-models.md#rolloverresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`UPDATE_CONFLICT`、`STATE_CONFLICT`、`ROLLOVER_OUTSIDE_WINDOW`、`ROLLOVER_YEAR_MISMATCH`、`DUPLICATE_CLASS`、`MEMBERSHIP_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A86

**分页查询升年级操作记录**　`GET /api/v1/teacher/classes/rollover/operations`

仅管理员。按时间倒序返回升年级记录的时间、操作者、数量摘要和是否可以撤回。不返回完整变更明细。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 | 默认 `1`；最小 `1` |
| `pageSize` | query | integer | 否 | 默认 `20`；最小 `1`；最大 `100` |

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [RolloverOperationPage](api-models.md#rolloveroperationpage) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A87

**撤回一次升年级**　`POST /api/v1/teacher/classes/rollover/operations/{operationId}/undo`

仅管理员，无请求体。操作起 30 日内，且新班没有此后的任务或作答、相关班级和学生没有事后变更时，在一个事务中按当时的变更明细恢复。否则返回 STATE_CONFLICT，字段说明给出不能撤回的原因。

会话：须有效登录，并按对象范围检查权限。

参数：

| 名称 | 位置 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- | --- |
| `operationId` | path | [UUID](api-models.md#uuid) | 是 | 升年级操作记录编号。 |

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [RolloverUndoResult](api-models.md#rolloverundoresult) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`、`UPDATE_CONFLICT`、`STATE_CONFLICT`、`DUPLICATE_CLASS`、`MEMBERSHIP_CONFLICT`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A88

**查询本夏季是否提醒管理员升年级**　`GET /api/v1/teacher/classes/rollover/reminder`

仅管理员，只读，不写班级、名单或审计。上海时区日期在 7 月 1 日至 9 月 30 日，且 admin_audit_log 中没有本季来源学年到目标学年、尚未被 class.rollover.undo 抵消的 class.rollover 时，reminderDue 为 true，text 为「今年还没有升年级，建议尽快处理」。来源学年与确认窗口使用同一套规则：当前公历年 Y 的来源学年是 (Y-1)-Y，目标学年是 Y-(Y+1)。窗口外 reason 为 outside_window；已有未撤回记录时 reason 为 already_done，text 为 null。普通教师和学生返回 FORBIDDEN。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求体：无。

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [RolloverReminder](api-models.md#rolloverreminder) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A89

**统计自动组卷范围并给出默认分配**　`POST /api/v1/teacher/papers/auto-assembly/scope`

只读，不写试卷、题目或任务。按已选知识点统计可用题；知识点须属于本学科教材中的有效路径，可跨册。传入 gradeLevel 时，知识点还必须属于该年级册书。同一题关联多个知识点只计一次。默认分配先给每个有可用题的知识点至少1道，再按可用题数比例分配剩余题量，合计等于请求总数且不超过该知识点可用题数。总数少于有题知识点数时，把1道分给可用题最多的知识点。题量不足时明确返回最多可抽数量。教师可提交各知识点题数进行核对。锁定题目所占知识点的分配不得低于锁定题数。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[AutoAssemblyScopeRequest](api-models.md#autoassemblyscoperequest)。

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

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [AutoAssemblyScope](api-models.md#autoassemblyscope) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A90

**按知识点随机抽取可用题**　`POST /api/v1/teacher/papers/auto-assembly/draw`

只读，不写试卷。只使用同学科可用题，排除本卷已有来源题。传入 gradeLevel 时，知识点必须属于该年级册书。可锁定部分题目后重抽其余题目，或更换其中一题。没有可替换题目或题量不足时明确说明，不静默少给。最近用过只作为标记返回，不排除这些题。返回完整题干、选项、参考答案和解析，供预览。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[AutoAssemblyDrawRequest](api-models.md#autoassemblydrawrequest)。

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

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [AutoAssemblyDraw](api-models.md#autoassemblydraw) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## A91

**读取自动组卷用的知识点掌握情况**　`POST /api/v1/teacher/papers/auto-assembly/mastery`

只读，不写试卷、题目、任务或成绩。按本试卷学科和年级统计知识点得分率。`scope=grade` 使用该年级当前最新学年的在用班级；`scope=class` 只统计所选班级，且班级须属于该年级。只纳入已提交并已有正式分数的作答。同一学生同一来源题多次作答只保留最近一次。得分率为正式得分之和除以满分之和，四舍五入到两位。没有正式作答时 `scoreRate` 为空，界面显示未考过。每个知识点同时返回当前可用题目编号，供组卷判断共用题。只考过1道题，或得分率低于80%，为薄弱；80%到90%含两端为巩固；高于90%为掌握较好。班级范围要求管理员或当前任课教师。

会话：须有效登录，并按对象范围检查权限。

路径及查询参数：无。

请求头：`X-CSRF-Token` 必填；`Origin` 按会话规则；`Referer` 按会话规则。

请求体（application/json）：[AutoAssemblyMasteryRequest](api-models.md#autoassemblymasteryrequest)。

| 字段 | 类型 | 必填 | 约束与含义 |
| --- | --- | --- | --- |
| `subject` | string | 是 | 最短 `1`；最长 `64` |
| `pointIds` | 数组＜[UUID](api-models.md#uuid)＞ | 是 | 最少项 `1`；最多项 `500`；项目不可重复 |
| `excludeQuestionIds` | 数组＜[UUID](api-models.md#uuid)＞ | 否 | 默认 `[]`；最多项 `999`；项目不可重复 |
| `exceptPaperId` | [UUID](api-models.md#uuid) 或 null | 否 | 当前试卷，用于排除本卷已有题的可用数 |
| `gradeLevel` | integer | 是 | 本试卷年级，1—12 |
| `scope` | string | 是 | `grade` 或 `class` |
| `classId` | [UUID](api-models.md#uuid) 或 null | 否 | `scope=class` 时必填 |

成功返回：

| HTTP | 模型或内容 | 说明 |
| --- | --- | --- |
| 200 | [AutoAssemblyMastery](api-models.md#autoassemblymastery) | 成功，直接返回所述对象。 |

本接口业务错误：`FORBIDDEN`、`VALIDATION_ERROR`、`RESOURCE_NOT_FOUND`。

声明的错误HTTP状态：400、401、403、404、409、413、415、422、500、503；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。

## 后续预留接口

以下仅保留方向，不生成空响应接口，也不计入已实现业务验收。

| 编号 | 路径 | 已知必填筛选 | 状态 |
| --- | --- | --- | --- |
| R02 | `/teacher/learning/classes/{classId}` | `subject`, `from`, `to` | 指标及返回模型另行确定 |
| R03 | `/teacher/learning/grades/{gradeLevel}` | `schoolYear`, `subject`, `from`, `to` | 指标及返回模型另行确定 |
| R04 | `/teacher/learning/leaderboards` |  | 指标及返回模型另行确定 |
| R05 | `/student/leaderboards` |  | 指标及返回模型另行确定 |

## 第一阶段校验范围

静态检查覆盖OpenAPI结构、模型引用、操作计数、参数位置、正反例及学生字段白名单。第一阶段历史记录见[校验记录](api-stage1-checks.md)；首轮收尾结果见[收尾验收](first-round-cleanup-acceptance.md)。权限、事务、会话和浏览器的运行验证见[后端验收](../backend/ACCEPTANCE.md)。

