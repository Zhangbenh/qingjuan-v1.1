import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { setActivePinia, createPinia } from "pinia";
import { liveRequest, LiveApiError, StaleSessionError } from "../src/live/http";
import { useLiveSession } from "../src/live/session";
import { useQuestionApi } from "../src/live/questions/api";
import { filtersFromQuery, filterQuery, newQuestion, validateQuestion, imageCount, serialize, validateScoreText, mayHaveWritten } from "../src/live/questions/model";
import { inspectImage, validateImageFile } from "../src/live/questions/image-validation";
import type { DraftQuestion } from "../src/live/questions/types";
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const timestamp = "2026-11-10T10:00:00.123456Z";
const auth = { authenticated: true, user: { id: uuid(1), name: "教师", loginName: "teacher", role: "teacher", status: "active", updatedAt: timestamp, identityNumber: null, currentClass: null }, csrfToken: "c".repeat(43), serverTime: timestamp, session: { authenticatedAt: timestamp, lastSeenAt: timestamp, idleExpiresAt: timestamp, absoluteExpiresAt: timestamp } };
function question(): DraftQuestion { const q = newQuestion("科学"); q.content.knowledgePointIds = [uuid(900)]; q.content.stem[0] = { type: "text", text: "题干" }; q.content.options.forEach((o) => { o.content = [{ type: "text", text: `选项${o.id}` }]; }); q.content.referenceAnswer = "A"; return q; }
function png(width = 1, height = 1, animated = false) {
  const values = [137, 80, 78, 71, 13, 10, 26, 10];
  const chunk = (name: string, data: number[]) => values.push(...[data.length >>> 24, data.length >>> 16 & 255, data.length >>> 8 & 255, data.length & 255], ...Array.from(name).map((x) => x.charCodeAt(0)), ...data, 0, 0, 0, 0);
  const uint = (n: number) => [n >>> 24, n >>> 16 & 255, n >>> 8 & 255, n & 255];
  chunk("IHDR", [...uint(width), ...uint(height), 8, 2, 0, 0, 0]); if (animated) chunk("acTL", [0, 0, 0, 1, 0, 0, 0, 0]); chunk("IEND", []);
  return new Uint8Array(values);
}
let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => { setActivePinia(createPinia()); fetchMock = vi.fn(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });
async function ready() { fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(auth))); const session = useLiveSession(); await session.refresh(); return session; }

describe("真实题库的内容与题型契约", () => {
  it("五种题型按约定保存，判断没有选项，空白人工参考答案合法", () => {
    const q = question(); expect(validateQuestion(q)).toBe("");
    q.content.questionType = "multiple"; q.content.referenceAnswer = ["A", "C"]; expect(validateQuestion(q)).toBe("");
    q.content.questionType = "judge"; q.content.referenceAnswer = "false"; q.content.options = []; expect(validateQuestion(q)).toBe("");
    q.content.questionType = "blank"; q.content.blankCount = 999; q.content.referenceAnswer = Array.from({ length: 999 }, () => ""); expect(validateQuestion(q)).toBe("");
    q.content.questionType = "essay"; q.content.blankCount = 0; q.content.referenceAnswer = ""; expect(validateQuestion(q)).toBe("");
  });
  it("选项顺序不改变ID与答案；不存在或重复的答案、错长填空会被拒绝", () => {
    const q = question(); q.content.options.reverse(); expect(q.content.referenceAnswer).toBe("A"); expect(validateQuestion(q)).toBe("");
    q.content.referenceAnswer = "missing"; expect(validateQuestion(q)).toContain("参考答案");
    q.content.questionType = "multiple"; q.content.referenceAnswer = ["A", "A"]; expect(validateQuestion(q)).toContain("参考答案");
    q.content.questionType = "blank"; q.content.options = []; q.content.blankCount = 21; q.content.referenceAnswer = [""]; expect(validateQuestion(q)).toContain("逐空");
  });
  it("同一图片跨题干与选项重复只算一张，四张不同图为总限制", () => {
    const q = question(); q.content.stem = [{ type: "image", mediaId: uuid(11) }]; q.content.options[0]!.content = [{ type: "image", mediaId: uuid(11) }];
    expect(imageCount(q)).toBe(1); expect(validateQuestion(q)).toBe("");
    [12, 13, 14].forEach((n) => q.content.stem.push({ type: "image", mediaId: uuid(n) })); expect(validateQuestion(q)).toBe("");
    q.content.stem.push({ type: "image", mediaId: uuid(15) }); expect(validateQuestion(q)).toContain("四张不同");
  });
  it("图文原顺序保留；上传草稿字段不进入API，正文答案不trim", () => {
    const q = question(); q.content.stem = [{ type: "text", text: " 前文\n" }, { type: "image", mediaId: uuid(9), alt: "图示", assetKey: "local" }, { type: "text", text: "后文 " }];
    const body = serialize(q); expect(body.content.stem).toEqual([{ type: "text", text: " 前文\n" }, { type: "image", mediaId: uuid(9), alt: "图示" }, { type: "text", text: "后文 " }]);
    expect(JSON.stringify(body)).not.toContain("assetKey");
    q.content.questionType = "essay"; q.content.options = []; q.content.referenceAnswer = "  原文答案  "; expect(serialize(q).content.referenceAnswer).toBe("  原文答案  ");
  });
  it("图片未验证、上传不明或空题面不能开始保存", () => {
    const q = question(); q.content.stem = [{ type: "image", mediaId: "", assetKey: "pending" }];
    expect(validateQuestion(q)).not.toBe("");
    const asset = { key: "pending", file: new File([png()], "test.png", { type: "image/png" }), status: "uncertain" as const, error: "上传结果未确认", previewUrl: "" };
    expect(validateQuestion(q, { pending: asset }, true)).toContain("未确认");
    expect(validateQuestion(q, { pending: { ...asset, status: "ready", error: "" } }, true)).toBe("");
    q.content.stem = [{ type: "text", text: "   " }]; expect(validateQuestion(q)).not.toBe("");
  });
  it("分数、标签及全量JSON大小都独立校验", () => {
    const q = question(); q.defaultScore = 0.29; expect(validateQuestion(q)).toBe("");
    q.defaultScore = 0.001; expect(validateQuestion(q)).toContain("分值"); q.defaultScore = 5;
    q.content.knowledgePointIds = [uuid(900), uuid(900)]; expect(validateQuestion(q)).toContain("知识点"); q.content.knowledgePointIds = [uuid(900)];
    q.content.stem = Array.from({ length: 50 }, () => ({ type: "text", text: "a".repeat(50000) })); expect(validateQuestion(q)).toContain("2MiB");
  });
  it("原始分值文本不把1.001舍入成1.00，0.29合法", () => {
    expect(validateScoreText("1.001")).not.toBe(""); expect(validateScoreText("0.29")).toBe("");
    expect(validateScoreText("0")).not.toBe(""); expect(validateScoreText("1000000")).not.toBe(""); expect(validateScoreText("999999.99")).toBe("");
  });
  it("5xx和迟到写响应保守视为结果不明，4xx明确校验/冲突不要求重复创建", () => {
    expect(mayHaveWritten(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "unknown"))).toBe(true);
    expect(mayHaveWritten(new LiveApiError(500, "INTERNAL_ERROR", "unknown"))).toBe(true);
    expect(mayHaveWritten(new StaleSessionError())).toBe(true);
    expect(mayHaveWritten(new LiveApiError(409, "UPDATE_CONFLICT", "conflict"))).toBe(false);
    expect(mayHaveWritten(new LiveApiError(422, "INVALID_QUESTION", "invalid"))).toBe(false);
  });
  it("列表筛选不包含预览ID和编辑空位分组，刷新可以还原分页", () => {
    const a = filtersFromQuery({ keyword: "水", questionType: "blank", subject: "科学", status: "all", knowledgeNodeIds: uuid(900), knowledgeMatch: "all", page: "2", pageSize: "50", previewId: uuid(1), blankPage: "3" });
    expect(filterQuery(a)).not.toHaveProperty("previewId"); expect(filterQuery(a)).not.toHaveProperty("blankPage");
    expect(filtersFromQuery(filterQuery(a))).toEqual(a);
  });
});

describe("图片静态与资源限制", () => {
  it("上传前检查25MP边界、动画标记和MIME与真实文件一致", () => {
    expect(inspectImage(png(5000, 5000), "image/png").width).toBe(5000);
    expect(() => inspectImage(png(5001, 5000), "image/png")).toThrow("2500万");
    expect(() => inspectImage(png(1, 1, true), "image/png")).toThrow("动画");
    expect(() => inspectImage(png(), "image/jpeg")).toThrow("图片损坏");
  });
  it("空文件、5MiB超限、损坏文件被拒；客户端还执行实际解码", async () => {
    await expect(validateImageFile(new File([], "empty.png", { type: "image/png" }))).rejects.toThrow("为空");
    await expect(validateImageFile(new File([new Uint8Array(5 * 1024 * 1024 + 1)], "big.png", { type: "image/png" }))).rejects.toThrow("5MiB");
    const close = vi.fn(); vi.stubGlobal("createImageBitmap", vi.fn().mockResolvedValue({ width: 1, height: 1, close }));
    await expect(validateImageFile(new File([png()], "valid.png", { type: "image/png" }))).resolves.toMatchObject({ mimeType: "image/png" }); expect(close).toHaveBeenCalledOnce();
    vi.stubGlobal("createImageBitmap", vi.fn().mockRejectedValue(new Error("decode")));
    await expect(validateImageFile(new File([png()], "bad.png", { type: "image/png" }))).rejects.toThrow("无法解码");
  });
});

describe("安全multipart与Blob传输", () => {
  it("FormData由浏览器生成边界，保留CSRF，不JSON.stringify也不重发", async () => {
    const session = await ready(); fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ mediaId: uuid(1) })));
    const file = new File([png()], "test.png", { type: "image/png" }); await useQuestionApi().upload(file);
    const [, request] = fetchMock.mock.calls[1]!; expect(request.body).toBeInstanceOf(FormData); expect(request.body.get("file").name).toBe("test.png");
    expect(request.headers.has("Content-Type")).toBe(false); expect(request.headers.get("X-CSRF-Token")).toBe(auth.csrfToken); expect(fetchMock).toHaveBeenCalledTimes(2); expect(session.user?.role).toBe("teacher");
  });
  it("图片成功按字节读取，错误仍按JSON解析", async () => {
    fetchMock.mockResolvedValueOnce(new Response(png(), { headers: { "Content-Type": "image/png" } }));
    const blob = await liveRequest<Blob>(`/media/${uuid(1)}/content`, { responseType: "blob" }); expect(blob.type).toBe("image/png"); expect(blob.size).toBeGreaterThan(0);
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: "FORBIDDEN", message: "无权读取" }, traceId: uuid(2) }), { status: 403 }));
    await expect(liveRequest("/media/x/content", { responseType: "blob" })).rejects.toMatchObject({ code: "FORBIDDEN", status: 403 });
  });
  it("身份换人后旧图片响应被丢弃，不能创建可显示结果", async () => {
    const session = await ready(); let resolve!: (r: Response) => void;
    fetchMock.mockReturnValueOnce(new Promise<Response>((r) => { resolve = r; }));
    const pending = useQuestionApi().image(uuid(1)); const rejected = expect(pending).rejects.toBeInstanceOf(StaleSessionError); session.clear();
    resolve(new Response(png(), { headers: { "Content-Type": "image/png" } })); await rejected;
  });
  it("题目更新只送完整契约和原样时间，409当前令牌不被当成可自动重写基线", async () => {
    await ready(); fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: "UPDATE_CONFLICT", message: "冲突", currentUpdatedAt: "2026-11-10T10:00:01.999999Z" }, traceId: uuid(2) }), { status: 409 }));
    await expect(useQuestionApi().update(uuid(3), serialize(question()), timestamp)).rejects.toBeInstanceOf(LiveApiError);
    const [, request] = fetchMock.mock.calls[1]!; expect(JSON.parse(request.body).expectedUpdatedAt).toBe(timestamp); expect(request.method).toBe("PUT"); expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  it("归档后拒绝发送识题质量凭证，手工保存请求不附带该字段", async () => {
    await ready(); const body = { ...serialize(question()), qualityReview: { expectedRevision: uuid(8), issueIds: [], confirmSource: true, note: "已对照原图核对" } };
    await expect(useQuestionApi().update(uuid(3), body, timestamp)).rejects.toMatchObject({ code: "RECOGNITION_ARCHIVED" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it("读取普通题目时忽略归档的识题上下文，不妨碍已有题目校对", async () => {
    await ready(); fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ id: uuid(3), recognition: { quality: null, suggestedQuality: { status: "checked" } } })));
    const result = await useQuestionApi().get(uuid(3));
    expect(result.id).toBe(uuid(3)); expect(result).not.toHaveProperty("recognition");
  });
});
