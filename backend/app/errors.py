"""Public errors contain no SQL, password, cookie, or validation input values."""

MESSAGES = {
    "INVALID_JSON": (400, "请求不是有效 JSON"),
    "INVALID_CURSOR": (400, "分页游标无效或与筛选条件不一致"),
    "INVALID_CREDENTIALS": (401, "账号或密码不正确"),
    "SESSION_REQUIRED": (401, "请先登录"),
    "SESSION_EXPIRED": (401, "登录已过期，请重新登录"),
    "SESSION_REVOKED": (401, "登录已失效，请重新登录"),
    "FORBIDDEN": (403, "没有执行此操作的权限"),
    "CSRF_INVALID": (403, "操作校验已失效"),
    "ORIGIN_NOT_ALLOWED": (403, "请求来源不被允许"),
    "ACCOUNT_DISABLED": (403, "账号已停用"),
    "RESOURCE_NOT_FOUND": (404, "记录不存在或不可访问"),
    "METHOD_NOT_ALLOWED": (405, "请求方法不被允许"),
    "ALREADY_AUTHENTICATED": (409, "当前浏览器已经登录"),
    "DUPLICATE_LOGIN_NAME": (409, "登录名已存在"),
    "DUPLICATE_IDENTITY_NUMBER": (409, "学号或工号已存在"),
    "DUPLICATE_CLASS": (409, "同学年、年级、班号已存在"),
    "UPDATE_CONFLICT": (409, "资料已发生变化"),
    "STATE_CONFLICT": (409, "当前状态不允许此操作"),
    "ROLLOVER_OUTSIDE_WINDOW": (409, "升年级只能在每年 7 月 1 日至 9 月 30 日确认。"),
    "ROLLOVER_YEAR_MISMATCH": (409, "只能确认刚结束的学年。"),
    "PAPER_LOCKED": (409, "当前试卷状态不允许修改或删除"),
    "PAPER_REFERENCED": (409, "试卷已被任务引用，不能删除"),
    "PUBLISH_REQUEST_CONFLICT": (409, "发布编号已被其他请求使用，请核对原发布结果"),
    "PUBLISH_WINDOW_EXPIRED": (409, "原发布截止时间已过，本次发布未创建"),
    "MEMBERSHIP_CONFLICT": (409, "成员关系存在冲突"),
    "CLASS_HAS_ACTIVE_STUDENTS": (409, "班级仍有未结束学生关系"),
    "SCOPE_CONFLICT": (409, "所选范围不能完成该操作"),
    "TASK_CLOSED": (409, "任务已结束或答题时间已到"),
    "VERSION_CONFLICT": (409, "答案记录已发生变化，请核对后继续"),
    "NOT_SUBMITTED": (409, "尚未提交，请核对当前作答状态"),
    "PAYLOAD_TOO_LARGE": (413, "请求内容过大"),
    "FILE_TOO_LARGE": (413, "单张图片不能超过5 MiB"),
    "UNSUPPORTED_MEDIA_TYPE": (415, "不支持的请求或文件格式"),
    "VALIDATION_ERROR": (422, "请求字段不合法"),
    "INVALID_KNOWLEDGE_SELECTION": (422, "请选择1—20个有效且学科一致的具体知识点"),
    "KNOWLEDGE_NODE_CONFLICT": (409, "同一目录下名称或册书身份已存在"),
    "IMPORT_VERSION_CONVERSION_REQUIRED": (422, "版本1导入包需转换为版本3"),
    "INVALID_QUESTION": (422, "题目内容不符合题型或图片引用规则"),
    "INVALID_ANSWER": (422, "答案不符合对应题型"),
    "SCORE_OUT_OF_RANGE": (422, "得分须在本题满分范围内且最多两位小数"),
    "INVALID_VERSION_SET": (422, "提交版本清单须完整覆盖本卷题目"),
    "INVALID_IMAGE": (422, "图片内容无效、为动图或超过像素限制"),
    "INVALID_IMPORT_PACKAGE": (422, "导入包格式或内容不符合要求"),
    "RECOGNITION_ARCHIVED": (503, "图片识题已归档，请使用手工录题或ZIP导入"),
    "QUESTION_IMPORT_DISABLED": (410, "旧版批量导入已停用，请使用 AI 导题或手工新增题目"),
    "RECOGNITION_DISABLED": (410, "图片识题入口已停用，请使用 AI 导题或手工新增题目"),
    "RECOGNITION_NOT_CONFIGURED": (503, "图片识题服务尚未配置"),
    "RECOGNITION_CONFLICT": (409, "识别请求编号已用于不同内容，请核对原任务"),
    "RECOGNITION_INVALID_RESULT": (422, "识别结果不完整或不符合题目结构，请人工处理"),
    "QUESTION_REVIEW_REQUIRED": (409, "请先处理识题质量问题并记录原图核对，再确认为可用"),
    "QUALITY_REVIEW_CONFLICT": (409, "质量检查已发生变化，请重新读取核对"),
    "IMPORT_PACKAGE_CONFLICT": (409, "此批次编号已经导入过不同内容，请核对原导入包"),
    "MATCHING_REVIEW_CONFLICT": (409, "知识点建议或题目已发生变化，请重新匹配或手动选择"),
    "MATCHING_RUN_CONFLICT": (409, "此重试编号已用于不同操作，请核对原任务"),
    "MATCHING_RUN_LIMIT": (409, "此批次已达100次主动运行上限，请手动校对知识点"),
    "MATCHING_NOT_CONFIGURED": (503, "AI知识点匹配尚未配置，可先手动选择并确认草稿"),
    "CURRENT_PASSWORD_INVALID": (422, "当前密码不正确"),
    "RATE_LIMITED": (429, "请求过于频繁"),
    "CONCURRENCY_LIMITED": (429, "同时处理的请求过多"),
    "KEY_REQUIRED": (401, "请提供导题密钥"),
    "KEY_INVALID": (401, "导题密钥无效或已作废"),
    "COOKIE_NOT_ALLOWED": (403, "导题接口不接受登录会话"),
    "IMPORT_KEY_CONFLICT": (409, "此题目编号已经用于不同内容"),
    "BATCH_BOOK_CONFLICT": (409, "同一批次只能属于一册书"),
    "BATCH_SOURCE_CONFLICT": (409, "同一批次的来源说明必须一致"),
    "BATCH_FULL": (409, "本批已记录100道题，请开新批次"),
    "BATCH_SEALED": (409, "本批已封存，不能再加入新题"),
    "BATCH_ITEMS_MISMATCH": (409, "封批清单与已处理题目不一致"),
    "NOTHING_TO_CONFIRM": (409, "本批没有待确认的草稿"),
    "REVIEW_CHANGED": (
        409,
        "本批待重新封批，原清单已失效。请先调用 seal_batch 重新封批，把新清单展示给用户，得到用户明确同意后再确认。",
    ),
    "DUPLICATE_QUESTION": (409, "修改后与已有题目完全重复"),
    "BATCH_CLOSED": (409, "本批已结束，不能再修改"),
    "INTERNAL_ERROR": (500, "服务处理失败"),
    "DEPENDENCY_UNAVAILABLE": (503, "数据或文件服务暂不可用"),
}


class ApiError(Exception):
    def __init__(
        self,
        code,
        *,
        fields=None,
        retry_after=None,
        clear_cookie=False,
        current_updated_at=None,
        current_version=None,
    ):
        self.code = code
        self.status, self.message = MESSAGES[code]
        self.fields = fields
        self.retry_after = retry_after
        self.clear_cookie = clear_cookie
        self.current_updated_at = current_updated_at
        self.current_version = current_version
        super().__init__(code)

    def body(self, trace_id):
        error = {"code": self.code, "message": self.message}
        if self.fields:
            error["fieldErrors"] = self.fields[:100]
        if self.retry_after:
            error["retryAfterSeconds"] = self.retry_after
        if self.current_updated_at is not None:
            error["currentUpdatedAt"] = self.current_updated_at
        if self.current_version is not None:
            error["currentVersion"] = self.current_version
        return {"error": error, "traceId": trace_id}
