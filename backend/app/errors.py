"""Public errors contain no SQL, password, cookie, or validation input values."""

MESSAGES = {
    "INVALID_JSON": (400, "请求不是有效 JSON"),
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
    "PAPER_LOCKED": (409, "当前试卷状态不允许修改或删除"),
    "PAPER_REFERENCED": (409, "试卷已被任务引用，不能删除"),
    "MEMBERSHIP_CONFLICT": (409, "成员关系存在冲突"),
    "CLASS_HAS_ACTIVE_STUDENTS": (409, "班级仍有未结束学生关系"),
    "SCOPE_CONFLICT": (409, "所选范围不能完成该操作"),
    "PAYLOAD_TOO_LARGE": (413, "请求内容过大"),
    "FILE_TOO_LARGE": (413, "单张图片不能超过5 MiB"),
    "UNSUPPORTED_MEDIA_TYPE": (415, "不支持的请求或文件格式"),
    "VALIDATION_ERROR": (422, "请求字段不合法"),
    "INVALID_QUESTION": (422, "题目内容不符合题型或图片引用规则"),
    "INVALID_IMAGE": (422, "图片内容无效、为动图或超过像素限制"),
    "CURRENT_PASSWORD_INVALID": (422, "当前密码不正确"),
    "RATE_LIMITED": (429, "请求过于频繁"),
    "INTERNAL_ERROR": (500, "服务处理失败"),
    "DEPENDENCY_UNAVAILABLE": (503, "数据或文件服务暂不可用"),
}


class ApiError(Exception):
    def __init__(
        self, code, *, fields=None, retry_after=None, clear_cookie=False, current_updated_at=None
    ):
        self.code = code
        self.status, self.message = MESSAGES[code]
        self.fields = fields
        self.retry_after = retry_after
        self.clear_cookie = clear_cookie
        self.current_updated_at = current_updated_at
        super().__init__(code)

    def body(self, trace_id):
        error = {"code": self.code, "message": self.message}
        if self.fields:
            error["fieldErrors"] = self.fields[:100]
        if self.retry_after:
            error["retryAfterSeconds"] = self.retry_after
        if self.current_updated_at is not None:
            error["currentUpdatedAt"] = self.current_updated_at
        return {"error": error, "traceId": trace_id}
