import type { ErrorBody } from "./types";
import { publicPath } from "../app/public-path";

export class LiveApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly traceId?: string,
    readonly fieldErrors?: ErrorBody["error"]["fieldErrors"],
    readonly retryAfterSeconds?: number,
    readonly currentUpdatedAt?: string,
  ) {
    super(message);
    this.name = "LiveApiError";
  }
}

export class StaleSessionError extends Error {
  constructor() { super("登录状态已变化，已丢弃旧请求结果"); }
}

/** A failed write response cannot establish whether its transaction committed. */
export function mayHaveWritten(failure: unknown): boolean {
  return failure instanceof StaleSessionError || failure instanceof LiveApiError && (failure.status >= 500 || ["NETWORK_ERROR", "INVALID_RESPONSE"].includes(failure.code));
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  csrfToken?: string;
  signal?: AbortSignal;
  responseType?: "json" | "blob";
}

/** Exactly one fetch per call. In particular, no automatic write retries or demo fallback. */
export async function liveRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const multipart = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers = new Headers({ Accept: options.responseType === "blob" ? "image/png,image/jpeg,image/webp,application/json" : "application/json" });
  if (options.body !== undefined && !multipart) headers.set("Content-Type", "application/json");
  if (options.csrfToken) headers.set("X-CSRF-Token", options.csrfToken);
  let response: Response;
  try {
    response = await fetch(publicPath(`api/v1${path}`), {
      method: options.method ?? "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers,
      ...(options.body !== undefined ? { body: multipart ? options.body as FormData : JSON.stringify(options.body) } : {}),
      signal: options.signal,
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new LiveApiError(0, "NETWORK_ERROR", "无法连接服务。请检查连接后重试；刚才的操作结果可能需要重新核实。");
  }
  if (response.ok && options.responseType === "blob") {
    const mime = response.headers.get("Content-Type")?.split(";")[0]?.trim();
    if (!mime || !["image/png", "image/jpeg", "image/webp"].includes(mime))
      throw new LiveApiError(response.status, "INVALID_RESPONSE", "图片响应格式不正确，请重试读取。");
    const blob = await response.blob();
    if (!blob.size) throw new LiveApiError(response.status, "INVALID_RESPONSE", "图片内容为空，请重试读取。");
    return blob as T;
  }
  let data: unknown;
  try { data = await response.json(); }
  catch {
    throw new LiveApiError(response.status, "INVALID_RESPONSE", "服务返回了无法识别的结果，请稍后重试。", response.headers.get("X-Trace-Id") ?? undefined);
  }
  if (!response.ok) {
    const body = data && typeof data === "object" ? data as Partial<ErrorBody> : {};
    throw new LiveApiError(
      response.status,
      body.error?.code ?? "INVALID_RESPONSE",
      body.error?.message ?? "请求未能完成，请稍后重试。",
      body.traceId,
      body.error?.fieldErrors,
      body.error?.retryAfterSeconds,
      body.error?.currentUpdatedAt,
    );
  }
  return data as T;
}

const messages: Record<string, string> = {
  INVALID_CREDENTIALS: "账号或密码不正确，或账号已停用。",
  SESSION_REQUIRED: "请先登录。",
  SESSION_EXPIRED: "登录已过期，请重新登录。",
  SESSION_REVOKED: "当前登录已失效，请重新登录。",
  ACCOUNT_DISABLED: "账号已停用，请联系教师。",
  CSRF_INVALID: "会话已变化，请重新确认登录状态后再操作。",
  ORIGIN_NOT_ALLOWED: "当前网页来源不被服务允许，请检查服务配置。",
  ALREADY_AUTHENTICATED: "浏览器已经登录，请重新确认当前账户。",
  CURRENT_PASSWORD_INVALID: "当前密码不正确。",
  FORBIDDEN: "当前账户没有此操作权限。",
  DEPENDENCY_UNAVAILABLE: "服务暂时不可用，请稍后重试。",
  INTERNAL_ERROR: "服务暂时无法完成请求，请稍后重试。",
  UPDATE_CONFLICT: "资料已被其他操作更新。当前输入已保留，请重新加载后核对，未覆盖服务器内容。",
  MEMBERSHIP_CONFLICT: "学生或任教关系已变化，请重新读取当前资料后再操作。",
  DUPLICATE_LOGIN_NAME: "登录名已存在，请使用其他登录名；不能接管已有账号。",
  DUPLICATE_IDENTITY_NUMBER: "学号已存在，请先核实已有账号。",
  DUPLICATE_CLASS: "该学年、年级和班号已存在。",
  CLASS_HAS_ACTIVE_STUDENTS: "班级仍有在籍学生（包括停用账号），请先处理学生归属。",
  SCOPE_CONFLICT: "当前对象或目标班级不符合本次操作范围，请重新核对。",
  STATE_CONFLICT: "当前状态不允许此操作，请重新读取资料。",
  ROLLOVER_OUTSIDE_WINDOW: "升年级只能在每年 7 月 1 日至 9 月 30 日确认。",
  ROLLOVER_YEAR_MISMATCH: "只能确认刚结束的学年。",
  TASK_CLOSED: "当前任务尚未开放、已截止或已结束，请核对任务状态。",
  NOT_SUBMITTED: "服务器尚未确认提交，请继续核对任务状态。",
  VERSION_CONFLICT: "答案在另一个页面发生了变化，当前输入已保留，请核对后选择。",
  INVALID_QUESTION: "题目内容不符合题型规则，请检查选项、参考答案、空位与图片。",
  PAPER_LOCKED: "试卷已锁定或归档，不能修改。请读取最新试卷；需要调整时复制为新草稿。",
  PUBLISH_REQUEST_CONFLICT: "原发布编号与当前请求不一致，请先核对原任务，不要另建发布重试。",
  PAPER_REFERENCED: "试卷已有发布记录，不能删除。可以归档保留。",
  INVALID_IMAGE: "图片无效：请使用静态PNG、JPEG或WebP，像素不超过2500万。",
  FILE_TOO_LARGE: "单张图片不能超过5MiB。",
  PAYLOAD_TOO_LARGE: "内容超过请求大小限制，请减少文字或图片文件大小。",
  UNSUPPORTED_MEDIA_TYPE: "请求或文件格式不支持，请核对当前操作要求的格式。",
};
export function liveErrorMessage(error: unknown): string {
  if (error instanceof LiveApiError) {
    if (error.code === "RATE_LIMITED")
      return `操作过于频繁，请${error.retryAfterSeconds ? ` ${error.retryAfterSeconds} 秒后` : "稍后"}重试。`;
    return messages[error.code] ?? (error.fieldErrors?.length ? error.fieldErrors.map((x) => x.message).join("；") : error.message);
  }
  return error instanceof Error ? error.message : "请求未能完成，请重试。";
}
