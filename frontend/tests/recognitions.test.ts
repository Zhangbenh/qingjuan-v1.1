// 已归档功能的恢复测试，显式解除本地归档标记，不连接真实识题服务。
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { parseRecognitionJob, parseRecognitionPage, useRecognitionApi } from "../src/live/recognitions/api";
import { validateRecognitionSelection } from "../src/live/recognitions/model";
const request = vi.hoisted(() => vi.fn());
vi.mock("../src/live/session", () => ({ useLiveSession: () => ({ authorizedRequest: request }) }));
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const timestamp = "2026-11-12T00:00:00.000001Z";
function summary() { return { id: id(1), requestId: id(2), subject: "科学", bookId: id(3), status: "completed", totalImages: 1, succeededImages: 1, failedImages: 0, discardedImages: 0, draftCount: 1, activeCount: 0, createdAt: timestamp, updatedAt: timestamp }; }
function job() { return { ...summary(), runId: id(4), runKind: "recognize", service: { configured: true, model: "fixture" }, items: [{ itemKey: "image-1", fileId: id(5), fileName: "题图.png", status: "succeeded", questionId: id(6), sourceUrl: "/not-used-directly", originalResult: null, latestResult: null, suggestions: [{ pointId: id(7), name: "知识点", reason: "理由", evidence: "原文" }], warnings: [], error: null, answerSource: "unknown", basedOnUpdatedAt: timestamp }] }; }
beforeEach(() => { request.mockReset(); }); afterEach(() => vi.restoreAllMocks());
describe("识题文件与响应边界", () => {
  it("来源图片允许10MiB以内，但总量和张数均独立限制", () => { const f = new File(["x"], "q.png", { type: "image/png" }); expect(validateRecognitionSelection([f])).toBe(""); expect(validateRecognitionSelection([])).toContain("1—10"); expect(validateRecognitionSelection(Array(11).fill(f))).toContain("1—10"); const big = { size: 10 * 1024 * 1024 + 1, type: "image/png" } as File; expect(validateRecognitionSelection([big])).toContain("10 MiB"); const ten = { size: 10 * 1024 * 1024, type: "image/png" } as File; expect(validateRecognitionSelection(Array(6).fill(ten))).toContain("50 MiB"); });
  it("不接受空文件和不支持的文件类型", () => { expect(validateRecognitionSelection([new File([], "empty.png", { type: "image/png" })])).not.toBe(""); expect(validateRecognitionSelection([new File(["pdf"], "q.pdf", { type: "application/pdf" })])).toContain("静态"); });
  it("规范任务与分页可读取，未配置状态明确保留", () => { const j = job(); expect(parseRecognitionJob(j).items[0]?.questionId).toBe(id(6)); expect(parseRecognitionPage({ items: [summary()], page: 1, pageSize: 20, total: 1, service: { configured: false, model: "qwen3-vl-plus" } }).service.configured).toBe(false); });
  it.each(["id", "bookId", "requestId"])("不接受缺失的任务身份：%s", (key) => { const j: any = job(); delete j[key]; expect(() => parseRecognitionJob(j)).toThrow(); });
  it("非法知识点和重复来源项不能被当作已完成结果", () => { const j = job(); j.items[0]!.suggestions[0]!.pointId = "自己编造的知识点"; expect(() => parseRecognitionJob(j)).toThrow(); const two = job(); two.totalImages = 2; two.items.push({ ...two.items[0]! }); expect(() => parseRecognitionJob(two)).toThrow(); });
  it("旧任务或尚未匹配的任务允许空诊断字段", () => { const j: any = job(); j.items[0].knowledgeDiagnostics = null; j.items[0].visualObservations = []; expect(parseRecognitionJob(j).items[0]!.knowledgeDiagnostics).toBeNull(); });
  it("质量检查独立于任务完成状态，旧记录兼容，非法结构不能作为成功响应", () => { const j: any = job(); j.items[0].quality = { version: 1, revision: id(10), status: "needs_review", contentHash: "hash", reviewedContentHash: null, reviewedAt: null, issues: [{ id: id(11), code: "SOURCE_REVIEW_REQUIRED", field: "content", location: "content", message: "需对照原图", severity: "blocking", requiresEdit: false, state: "open" }], regions: [], attempts: [] }; expect(parseRecognitionJob(j).items[0]!.quality?.status).toBe("needs_review"); j.items[0].quality.issues[0].severity = "success"; expect(() => parseRecognitionJob(j)).toThrow(); expect(parseRecognitionJob(job()).items[0]!.quality).toBeUndefined(); });
  it("图片观察与原文依据分别保留，非法依据类型及诊断结构不接受", () => {
    const j: any = job(); j.items[0].suggestions[0] = { ...j.items[0].suggestions[0], evidenceSource: "visual_observation", observationId: "v1" }; j.items[0].visualObservations = [{ id: "v1", location: "option:C", text: "中央较厚、边缘较薄", mediaIds: [id(8)] }]; j.items[0].knowledgeDiagnostics = { candidateCount: 20, rejected: [{ index: 1, code: "INVALID_EVIDENCE" }] };
    expect(parseRecognitionJob(j).items[0]!.suggestions[0]!.evidenceSource).toBe("visual_observation");
    j.items[0].suggestions[0].evidenceSource = "invented"; expect(() => parseRecognitionJob(j)).toThrow(); j.items[0].suggestions[0].evidenceSource = "printed_text";
    j.items[0].knowledgeDiagnostics.rejected[0].index = -1; expect(() => parseRecognitionJob(j)).toThrow();
  });
  it("服务端依据编号与有限依据集合可读取，旧响应无此字段仍兼容", () => {
    const j: any = job(); j.items[0].suggestions[0].evidenceId = "text-1";
    j.items[0].knowledgeDiagnostics = { candidateCount: 2, rejected: [], anchors: [{ id: "text-1", source: "printed_text", text: "原文" }, { id: "visual-1", source: "visual_observation", text: "中央较厚", observationId: "obs-1" }] };
    const result = parseRecognitionJob(j).items[0]!; expect(result.suggestions[0]!.evidenceId).toBe("text-1"); expect(result.knowledgeDiagnostics!.anchors).toHaveLength(2); expect(parseRecognitionJob(job()).items[0]!.suggestions[0]!.evidenceId).toBeUndefined();
  });
  it.each([123, null, {}])("非法依据编号不作为成功识题结果：%s", (value) => { const j: any = job(); j.items[0].suggestions[0].evidenceId = value; expect(() => parseRecognitionJob(j)).toThrow(); });
  it.each([{ id: "text-1", source: "invented", text: "原文" }, { id: 1, source: "printed_text", text: "原文" }, { id: "visual-1", source: "visual_observation", text: "观察", observationId: 1 }])("非法依据锚点结构被拒绝：%j", (anchor) => { const j: any = job(); j.items[0].knowledgeDiagnostics = { candidateCount: 1, rejected: [], anchors: [anchor] }; expect(() => parseRecognitionJob(j)).toThrow(); });
  it("有限依据最多60项，超量或非数组拒绝", () => { const j: any = job(), anchor = { id: "text-1", source: "printed_text", text: "原文" }; j.items[0].knowledgeDiagnostics = { candidateCount: 1, rejected: [], anchors: Array.from({ length: 60 }, (_, index) => ({ ...anchor, id: `text-${index + 1}` })) }; expect(parseRecognitionJob(j).items[0]!.knowledgeDiagnostics!.anchors).toHaveLength(60); j.items[0].knowledgeDiagnostics.anchors.push({ ...anchor, id: "text-61" }); expect(() => parseRecognitionJob(j)).toThrow(); j.items[0].knowledgeDiagnostics.anchors = {}; expect(() => parseRecognitionJob(j)).toThrow(); });
  it("图片数量与逐项结果数量必须一致", () => { const j = job(); j.totalImages = 2; expect(() => parseRecognitionJob(j)).toThrow(); });
});
describe("识题API只发一次写入，并使用既有鉴权请求层", () => {
  it("上传多个files及固定请求编号，不发送模型密钥", async () => { request.mockResolvedValue(job()); const files = [new File(["a"], "a.png"), new File(["b"], "b.png")]; await useRecognitionApi().create(files, id(2), "科学", id(3)); const [path, options] = request.mock.calls[0]!; expect(path).toBe("/teacher/question-recognitions"); expect(options.body.getAll("files")).toHaveLength(2); expect(options.body.get("requestId")).toBe(id(2)); expect([...options.body.keys()]).toEqual(["requestId", "subject", "bookId", "files", "files"]); });
  it("结果丢失不会隐式再次发起计费识别", async () => { request.mockRejectedValue(new Error("lost")); await expect(useRecognitionApi().create([new File(["x"], "x.png")], id(2), "科学", id(3))).rejects.toThrow(); expect(request).toHaveBeenCalledTimes(1); });
  it("其他任务或其他创建请求的响应不能替代本次结果", async () => { request.mockResolvedValue(job()); const api = useRecognitionApi(); await expect(api.get(id(99))).rejects.toThrow(); await expect(api.create([new File(["x"], "x.png")], id(99), "科学", id(3))).rejects.toThrow(); await expect(api.run(id(99), id(8), "knowledge", timestamp)).rejects.toThrow(); expect(request).toHaveBeenCalledTimes(3); });
  it("重试携带编辑令牌和明确的来源项，原图通过Blob分支读取", async () => { request.mockResolvedValue(job()); const api = useRecognitionApi(); await api.run(id(1), id(8), "knowledge", timestamp, ["image-1"]); expect(request.mock.calls[0]![1].body).toEqual({ requestId: id(8), mode: "knowledge", expectedUpdatedAt: timestamp, itemKeys: ["image-1"] }); request.mockResolvedValue(new Blob(["x"])); await api.file(id(1), id(5)); expect(request.mock.calls[1]![0]).toContain(`/files/${id(5)}`); expect(request.mock.calls[1]![1].responseType).toBe("blob"); });
  it("原图复核作为明确的新运行模式只发送一次", async () => { request.mockResolvedValue(job()); await useRecognitionApi().run(id(1), id(8), "quality", timestamp, ["image-1"]); expect(request).toHaveBeenCalledTimes(1); expect(request.mock.calls[0]![1].body).toEqual({ requestId: id(8), mode: "quality", expectedUpdatedAt: timestamp, itemKeys: ["image-1"] }); });
});

vi.mock("../src/live/recognitions/archive", () => ({ RECOGNITION_ARCHIVED: false, assertRecognitionAvailable: () => {} }));
