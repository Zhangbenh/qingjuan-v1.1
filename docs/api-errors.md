# 青卷 API 错误码 V1

日期：2026-11-17。错误定义来自 [OpenAPI](openapi.json)；逐接口允许的错误见 [接口参考](api-reference.md)。当前76项业务可用，识题A62—A66已归档并返回 `RECOGNITION_ARCHIVED`。旧识题错误码保留用于历史记录，见[归档说明](question-recognition-archive.md)。

## 统一错误格式

```json
{
  "error": {
    "code": "VERSION_CONFLICT",
    "message": "答案记录已发生变化",
    "currentVersion": 4
  },
  "traceId": "00000000-0000-4000-8000-000000000999"
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `error.code` | 是 | 稳定业务码，前端据此处理，不根据中文message猜测 |
| `error.message` | 是 | 中文提示，不包含SQL、堆栈、Cookie、密码或其他学生数据 |
| `error.fieldErrors[]` | 否 | 输入错误的field/code/message；只给字段位置，不回显密码或敏感原值 |
| `error.currentVersion` | 否 | 已授权当前作答记录的最新版本；只用于冲突恢复 |
| `error.currentUpdatedAt` | 否 | 已授权资源的服务器更新时间令牌 |
| `error.retryAfterSeconds` | 否 | 限流等待秒数，与Retry-After头一致 |
| `traceId` | 是 | 服务器追踪编号，与X-Trace-Id头一致；不是发布业务requestId |

HTTP错误不伪装为200成功。403表示角色或可见对象上的操作不被允许；对象不存在和无权读取统一404。查询／请求体未知字段属于422。格式错和业务状态错分别处理。

## 错误码表

| HTTP | code | 默认提示 | 前端处理 |
| --- | --- | --- | --- |
| 400 | `INVALID_JSON` | 请求不是有效 JSON | 检查请求编码后再发送。 |
| 400 | `INVALID_CURSOR` | 分页游标无效或与筛选条件不一致 | 清除游标，从当前筛选首批重新读取。 |
| 401 | `INVALID_CREDENTIALS` | 账号或密码不正确 | 统一用于用户名不存在、密码错误或停用账号的登录失败，不暴露具体原因。 |
| 401 | `SESSION_REQUIRED` | 请先登录 | 清理前端身份状态，GET /me 获取匿名CSRF后登录。 |
| 401 | `SESSION_EXPIRED` | 登录已过期，请重新登录 | 保留按当前用户和任务绑定的未确认输入，重新登录后读回核对。 |
| 401 | `SESSION_REVOKED` | 登录已失效，请重新登录 | 停止重试旧会话，重新登录后再读取当前资源。 |
| 403 | `FORBIDDEN` | 没有执行此操作的权限 | 不自动重试，不依据新入班关系反向取得管理权。 |
| 403 | `CSRF_INVALID` | 操作校验已失效 | 业务写入尚未执行；GET /me 获取当前CSRF，核对身份后重新发起。 |
| 403 | `ORIGIN_NOT_ALLOWED` | 请求来源不被允许 | 校正同源部署或代理配置，不放宽为任意来源。 |
| 403 | `ACCOUNT_DISABLED` | 账号已停用 | 清除会话，不继续发起受保护请求。登录阶段仍统一用INVALID_CREDENTIALS。 |
| 404 | `RESOURCE_NOT_FOUND` | 记录不存在或不可访问 | 对象越权与不存在使用相同响应，不返回他人内容。 |
| 409 | `VERSION_CONFLICT` | 答案记录已发生变化 | 保留输入，读回当前内容与version，人工确认合并后再保存。 |
| 409 | `UPDATE_CONFLICT` | 资料已发生变化 | 保留编辑内容，重新读取updatedAt并核对差异。 |
| 409 | `STATE_CONFLICT` | 当前状态不允许此操作 | 重新读取资源状态，不将失败显示为成功。 |
| 409 | `ROLLOVER_OUTSIDE_WINDOW` | 升年级只能在每年 7 月 1 日至 9 月 30 日确认。 | 预览可以全年查看。确认按钮保持禁用，等到每年 7 月 1 日至 9 月 30 日（Asia/Shanghai）再确认。撤回不受这个窗口限制。 |
| 409 | `ROLLOVER_YEAR_MISMATCH` | 只能确认刚结束的学年。 | 当前公历年只能确认上一个刚结束的学年。预览仍可查看，确认按钮保持禁用。撤回不受这个窗口限制。 |
| 409 | `PUBLISH_REQUEST_CONFLICT` | 发布请求编号已被不同操作使用 | 仅真正的新发布生成新requestId；不盲目更换编号重试未知结果。 |
| 409 | `DUPLICATE_LOGIN_NAME` | 登录名已存在 | 更换登录名，不接管已有账号。 |
| 409 | `DUPLICATE_IDENTITY_NUMBER` | 学号或工号已存在 | 检查已有账号归属，不把新建变为认领。 |
| 409 | `DUPLICATE_CLASS` | 同学年、年级、班号已存在 | 读取已有班级或更正班级信息。 |
| 409 | `MEMBERSHIP_CONFLICT` | 成员关系存在冲突 | 读取当前归属，按受控转班或续班规则处理。 |
| 409 | `CLASS_HAS_ACTIVE_STUDENTS` | 班级仍有未结束学生关系 | 先处理归属，再归档。 |
| 409 | `PAPER_LOCKED` | 试卷已锁定或归档 | 复制为新草稿后修改。 |
| 409 | `PAPER_REFERENCED` | 试卷仍被任务使用 | 保留历史记录，按归档流程处理。 |
| 409 | `TASK_CLOSED` | 任务已结束或答题时间已到 | 核对任务状态和提交回执。已交的重复提交返回原回执，历史关闭任务的草稿可以只读查看。 |
| 409 | `ALREADY_AUTHENTICATED` | 当前浏览器已经登录 | 先退出当前账号，再切换身份。 |
| 409 | `NOT_SUBMITTED` | 尚未提交 | 显示当前状态，不生成虚假回执或教师答案详情。 |
| 409 | `SCOPE_CONFLICT` | 所选范围不能完成该操作 | 检查学年、班级范围及重复学生；不静默丢弃范围。 |
| 413 | `FILE_TOO_LARGE` | 图片超过5 MiB | 缩小图片后重新上传。 |
| 413 | `PAYLOAD_TOO_LARGE` | 请求内容过大 | 缩小请求；整卷JSON建议上限2 MiB，由服务配置统一执行。 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | 不支持的请求或文件格式 | JSON接口使用application/json，图片上传使用multipart/form-data。 |
| 422 | `VALIDATION_ERROR` | 请求字段不合法 | 按fieldErrors修正；未知字段、缺失必填项及错误类型均拒绝。 |
| 422 | `INVALID_QUESTION` | 题目内容不符合题型或图片引用规则 | 修正选项、参考答案、空数或配图引用。 |
| 422 | `INVALID_ANSWER` | 答案不符合对应题型 | 单选保存有效ID，多选集合去重，判断使用字符串，填空逐空保存。 |
| 422 | `INVALID_IMAGE` | 图片内容无效、为动图或超过像素限制 | 使用可完整解码的静态PNG/JPEG/WebP，最多2500万像素；不只信扩展名或MIME。 |
| 422 | `INVALID_VERSION_SET` | 提交版本清单不完整 | 恰好覆盖本卷全部题目，未保存题版本为0，不重复或多出题目。 |
| 422 | `SCORE_OUT_OF_RANGE` | 得分超出范围或精度不合法 | 使用0到本题满分之间的数值，最多两位小数。 |
| 422 | `CURRENT_PASSWORD_INVALID` | 当前密码不正确 | 重新输入当前密码，不修改任何会话或密码。 |
| 429 | `RATE_LIMITED` | 请求过于频繁 | 按Retry-After等待，保留输入，不连续自动重试。 |
| 500 | `INTERNAL_ERROR` | 服务处理失败 | 保留输入并记录traceId；不返回SQL、堆栈或密码。 |
| 503 | `DEPENDENCY_UNAVAILABLE` | 数据或文件服务暂不可用 | 保持输入；未知写结果先读回核对，不切换为模拟保存成功。 |
| 405 | `METHOD_NOT_ALLOWED` | 请求方法不被允许 | 使用约定的请求方法，保留Allow响应头；不自动重发写请求。 |
| 422 | `INVALID_IMPORT_PACKAGE` | 导入包格式或内容不符合要求 | 按fieldErrors定位包内题目及字段，修正后再上传。 |
| 409 | `IMPORT_PACKAGE_CONFLICT` | 同一批次编号已经成功导入其他内容 | 核对原ZIP；只有新的独立批次才生成新packageId。 |
| 409 | `PUBLISH_WINDOW_EXPIRED` | 原发布截止时间已过，该次任务未创建 | 只由管理锁和请求锁内、查无原任务并确认本人试卷的过期分支返回。仅释放匹配当前owner/requestId且尚未确认的恢复记录；保留表单，修改后主动确认新发布。其他404/422/网络错误不得套用此处理。此错误不是永久注销requestId。 |
| 422 | `INVALID_KNOWLEDGE_SELECTION` | 知识点选择不符合要求 | 重新选择1—20个同学科、整条链启用的具体知识点；原停用关联未改变可保留。 |
| 409 | `KNOWLEDGE_NODE_CONFLICT` | 知识点目录名称或册书身份重复 | 检查同父名称和册书身份；停用记录也占用名称。 |
| 422 | `IMPORT_VERSION_CONVERSION_REQUIRED` | 版本1导入包需转换为版本3 | 未登记的旧包按V3规范重新制包。已登记的V1原包可以核对回执。 |
| 503 | `RECOGNITION_NOT_CONFIGURED` | 图片识题服务尚未配置 | 保留原图和已保存草稿，核对配置或原任务后主动重试，不自动重复调用。 |
| 409 | `RECOGNITION_CONFLICT` | 识别请求编号已用于不同内容 | 保留原图和已保存草稿，核对配置或原任务后主动重试，不自动重复调用。 |
| 422 | `RECOGNITION_INVALID_RESULT` | 识别结果需人工处理 | 保留原图和已保存草稿，核对配置或原任务后主动重试，不自动重复调用。 |
| 409 | `QUESTION_REVIEW_REQUIRED` | 需要原图核对或质量版本已变化 | 保留输入，读取最新质量状态；修正问题并明确记录核对后再确认。 |
| 409 | `QUALITY_REVIEW_CONFLICT` | 需要原图核对或质量版本已变化 | 保留输入，读取最新质量状态；修正问题并明确记录核对后再确认。 |
| 503 | `RECOGNITION_ARCHIVED` | 图片识题已归档，请使用手工录题或ZIP导入 | 返回题库，使用手工录题或标准ZIP导入；当前版本不重试识别。已有草稿可按普通手工草稿校对、保存和确认。 |
| 409 | `MATCHING_REVIEW_CONFLICT` | 知识点建议或题目基线已变化 | 保留输入，重新读取批次及题目；不更新令牌自动重试。 |
| 409 | `MATCHING_RUN_CONFLICT` | 同一匹配请求编号已用于其他操作 | 核对原动作和题号；独立的新操作使用新requestId。 |
| 409 | `MATCHING_RUN_LIMIT` | 批次主动匹配次数达到100次上限 | 保留现有草稿和建议，改为手工选择知识点。 |
| 503 | `MATCHING_NOT_CONFIGURED` | AI知识点匹配服务尚未配置 | 仍可查看和手工完成草稿；由本机配置后主动重试。 |

## 提交与退出的例外

- 已提交的合法重试返回原回执，不因任务随后关闭或旧版本而改报错误。
- 相同发布编号及相同规范化参数返回既有任务；真正的新发布才使用新编号。
- 已退出或无有效会话的同源退出返回200；其他业务接口仍需有效登录。
- GET /me可返回匿名200，只表示身份引导成功，不表示业务授权。

## 出错时保存状态

版本或状态冲突保留当前输入，不跳下一份。网络超时或503时，写入结果可能未知，应先读回核对。仅确认CSRF在业务执行前被拒绝时，才可刷新令牌后重新发起；仍应重新核对身份与版本。

服务端未知异常统一500，依赖不可用503。不能把数据库已有约束测试通过等同于API错误处理已实现。

