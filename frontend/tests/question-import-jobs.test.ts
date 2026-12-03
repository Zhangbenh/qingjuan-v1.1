import { beforeEach, describe, expect, it, vi } from "vitest";
import { parseImportJob, parseImportJobCreated, parseImportJobPage, validImportMatching, useQuestionImportJobsApi } from "../src/live/question-imports/api";
import { matchingContentSignature, matchingIsStale } from "../src/live/question-imports/matching-model";
import { newQuestion } from "../src/live/questions/model";
import { canAddKnowledgeNode } from "../src/live/knowledge/picker-model";
import { importMatchingLabels, importQuestionState } from "../src/live/question-imports/types";
import type { KnowledgeNode } from "../src/live/knowledge/types";
const request = vi.hoisted(() => vi.fn());
vi.mock("../src/live/session", () => ({ useLiveSession: () => ({ authorizedRequest: request }) }));
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-17T01:00:00.123456Z";
export const matchingFixture = () => ({ jobId: id(1), importKey: "q1", sourceNumber: "01", bookId: id(3), runId: id(4), basedOnUpdatedAt: time, status: "matched" as const, suggestions: [{ knowledgePointId: id(10), path: ["五年级上册", "光", "光的传播", "光沿直线传播"], reason: "考查传播路径", evidence: "光在空气中的传播路径" }], warnings: [], error: null, stale: false, matchingAvailable: true });
export const jobFixture = () => ({ id: id(1), packageId: id(2), bookId: id(3), book: { id: id(3), subject: "科学", gradeLevel: 5, name: "五年级上册", volume: "上册" }, status: "completed" as const, runId: id(4), runKind: "initial", questionCount: 1, mediaCount: 0, matchedCount: 1, failedCount: 0, draftCount: 1, activeCount: 0, discardedCount: 0, createdAt: time, updatedAt: time, error: null, matchingAvailable: true, model: "fixture", promptVersion: "v1", items: [{ id: id(5), importKey: "q1", sourceNumber: "01", questionId: id(6), questionStatus: "draft" as const, status: "matched" as const, runId: id(4), basedOnUpdatedAt: time, suggestions: matchingFixture().suggestions, warnings: [], error: null, usage: {}, attemptCount: 1 }] });
beforeEach(() => request.mockReset());
describe("V3导入接口边界", () => {
  it("上传仅发送file与精确bookId，不传前端推断的年级或身份", async () => {
    const job = jobFixture(), result = { job, replayed: false, createdQuestionCount: 1, createdMediaCount: 0 }; request.mockResolvedValue(result);
    const file = new File(["ZIP bytes"], "v3.zip"); expect(await useQuestionImportJobsApi().create(file, id(3))).toEqual(result);
    const [path, opts] = request.mock.calls[0]; expect(path).toBe("/teacher/question-import-jobs"); expect(opts.method).toBe("POST");
    expect([...opts.body.keys()]).toEqual(["file", "bookId"]); expect(opts.body.get("bookId")).toBe(id(3)); expect(await opts.body.get("file").text()).toBe("ZIP bytes");
  });
  it("批次详情/列表和主动重试使用独立接口，重试编号保持原值", async () => {
    const job = jobFixture(), api = useQuestionImportJobsApi(); request.mockResolvedValueOnce({ items: [job], page: 1, pageSize: 20, total: 1 });
    await api.list({ page: 1, bookId: id(3) }); expect(request.mock.calls[0][0]).toContain("bookId=");
    request.mockResolvedValueOnce(job); await api.get(id(1)); expect(request.mock.calls[1][0]).toBe(`/teacher/question-import-jobs/${id(1)}`);
    request.mockResolvedValueOnce({ job, replayed: true, acceptedRunId: id(4) }); await api.run(id(1), id(99), "rematch", ["q1"]);
    expect(request.mock.calls[2][1].body).toEqual({ requestId: id(99), action: "rematch", importKeys: ["q1"] });
  });
  it("未知或错误成功响应不得被当作已经导入，不自动补发写请求", async () => {
    const api = useQuestionImportJobsApi(); request.mockResolvedValue({ job: { id: id(1) } });
    await expect(api.create(new File(["zip"], "v3.zip"), id(3))).rejects.toMatchObject({ code: "INVALID_RESPONSE" }); expect(request).toHaveBeenCalledTimes(1);
    expect(() => parseImportJobCreated({ job: jobFixture(), replayed: true, createdQuestionCount: 1, createdMediaCount: 0 })).toThrow();
    expect(() => parseImportJobPage({ items: [], pagination: { page: 1, pageSize: 20, total: 0 } })).toThrow();
    expect(() => parseImportJob({ ...jobFixture(), items: [] })).toThrow();
  });
  it("推荐上下文独立于归档识图，保留证据与目录完整路径", () => {
    expect(validImportMatching(matchingFixture())).toBe(true);
    expect(validImportMatching({ ...matchingFixture(), suggestions: [{ ...matchingFixture().suggestions[0], knowledgePointId: "invented" }] })).toBe(false);
    for (const autoFillEligible of [true, false]) expect(validImportMatching({ ...matchingFixture(), suggestions: [{ ...matchingFixture().suggestions[0], autoFillEligible }] })).toBe(true);
    expect(validImportMatching({ ...matchingFixture(), suggestions: [{ ...matchingFixture().suggestions[0], autoFillEligible: "true" }] })).toBe(false);
  });
});
describe("知识点建议采用边界", () => {
  it("题目确认状态与AI匹配进度分开：已确认不抹除AI完成或失败事实", () => {
    expect(importQuestionState({ questionStatus: "active", status: "matched" })).toBe("已确认为可用");
    expect(importQuestionState({ questionStatus: "active", status: "failed" })).toBe("已确认为可用");
    expect(importMatchingLabels.matched).toBe("已完成匹配"); expect(importMatchingLabels.failed).toBe("匹配失败");
    expect(importQuestionState({ questionStatus: "archived", status: "matched" })).toBe("已归档");
    expect(importQuestionState({ questionStatus: "draft", status: "matched" })).toBe("待校对草稿");
    expect(importMatchingLabels.confirmed).toBe("人工确认，跳过匹配");
  });
  it("手选知识点不会改变识题依据；题面、答案或分值变化立刻过期", () => {
    const question = newQuestion(), signature = matchingContentSignature(question, "5"), context = matchingFixture();
    question.content.knowledgePointIds = [id(10)]; expect(matchingIsStale(context, time, signature, matchingContentSignature(question, "5"))).toBe(false);
    question.content.stem = [{ type: "text", text: "题面修改" }]; expect(matchingIsStale(context, time, signature, matchingContentSignature(question, "5"))).toBe(true);
    expect(matchingIsStale(context, `${time}different`, signature, signature)).toBe(true); expect(matchingIsStale({ ...context, stale: true }, time, signature, signature)).toBe(true);
  });
  it("草稿人工选择也不能跨册，仅在目录完整且启用时新增", () => {
    const nodes: KnowledgeNode[] = [
      { id: id(3), parentId: null, nodeType: "book", subject: "科学", name: "五上", sortOrder: 0, status: "active", effectiveActive: true, selectable: false },
      { id: id(7), parentId: id(3), nodeType: "unit", name: "光", sortOrder: 0, status: "active", effectiveActive: true, selectable: false },
      { id: id(8), parentId: id(7), nodeType: "lesson", name: "传播", sortOrder: 0, status: "active", effectiveActive: true, selectable: false },
      { id: id(10), parentId: id(8), nodeType: "point", name: "直线传播", sortOrder: 0, status: "active", effectiveActive: true, selectable: true },
    ];
    const map = new Map(nodes.map((n) => [n.id, n])), rules = { filterMode: false, subject: "科学", availableIds: new Set(map.keys()), bookId: id(3) };
    expect(canAddKnowledgeNode(id(10), map, rules)).toBe(true); expect(canAddKnowledgeNode(id(10), map, { ...rules, bookId: id(99) })).toBe(false);
  });
});
