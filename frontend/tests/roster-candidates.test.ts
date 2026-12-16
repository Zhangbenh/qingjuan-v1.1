import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { CANDIDATE_PAGE_SIZE, CANDIDATE_SEARCH_DELAY, useClassWorkspace } from "../src/live/roster/flows";

const ctx = vi.hoisted(() => ({ session: {} as any, api: {} as any, route: {} as any }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/roster/api", () => ({ useRosterApi: () => ctx.api }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: vi.fn() }), onBeforeRouteUpdate: vi.fn() }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: () => ({ allow: vi.fn().mockResolvedValue(true), pending: { value: false }, visible: { value: false }, settle: vi.fn() }) }));

const pageOf = (items: { id: string; name: string }[], total = items.length, page = 1) => ({ items, page, pageSize: CANDIDATE_PAGE_SIZE, total });
let scope: EffectScope;
const flush = async () => { for (let i = 0; i < 8; i++) { await Promise.resolve(); await nextTick(); } };
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  scope = effectScope();
  ctx.route = reactive({ params: { classId: "source" }, query: {}, fullPath: "/live/teacher/classes/source" });
  ctx.session = reactive({ principalKey: "teacher-a:teacher", workspaceEpoch: 1, scopeEpoch: 1, user: { id: "teacher-a", role: "teacher" }, checking: false, error: "", busy: false });
  ctx.api = {
    getClass: vi.fn().mockResolvedValue({ id: "source", name: "来源班", schoolYear: "2035-2036", allowedActions: ["manageTeachers", "manageRoster"], updatedAt: "2026-11-13T00:00:00Z" }),
    listStudents: vi.fn().mockResolvedValue({ items: [], page: 1, pageSize: 20, total: 0 }),
    getTeachers: vi.fn().mockResolvedValue({ classId: "source", teachers: [{ teacherId: "t1", name: "甲", subject: "科学", membershipId: "m1", joinedAt: "2026-11-13T00:00:00Z" }], classUpdatedAt: "2026-11-13T00:00:00Z", canManage: true }),
    candidates: vi.fn().mockResolvedValue(pageOf([{ id: "t1", name: "甲" }, { id: "t2", name: "乙" }])),
  };
});
afterEach(() => { scope.stop(); vi.useRealTimers(); vi.restoreAllMocks(); });
async function openTeachers() {
  const flow = scope.run(useClassWorkspace)!;
  await flush();
  await flow.begin("teachers");
  await flush();
  return flow;
}

describe("任教教师候选搜索", () => {
  it("输入去掉首尾空白，并在约300毫秒后才按该词远程查询", async () => {
    const flow = await openTeachers();
    ctx.api.candidates.mockClear();
    vi.useFakeTimers();
    flow.searchCandidates("  教师乙  ");
    await vi.advanceTimersByTimeAsync(CANDIDATE_SEARCH_DELAY - 1);
    expect(ctx.api.candidates).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    await flush();
    expect(ctx.api.candidates).toHaveBeenCalledTimes(1);
    expect(ctx.api.candidates).toHaveBeenCalledWith("source", { page: 1, pageSize: CANDIDATE_PAGE_SIZE, keyword: "教师乙" });
  });
  it("连续输入只提交最后一次去空白后的关键词", async () => {
    const flow = await openTeachers();
    ctx.api.candidates.mockClear();
    vi.useFakeTimers();
    flow.searchCandidates("a");
    await vi.advanceTimersByTimeAsync(200);
    flow.searchCandidates("  ab  ");
    await vi.advanceTimersByTimeAsync(CANDIDATE_SEARCH_DELAY - 1);
    expect(ctx.api.candidates).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    await flush();
    expect(ctx.api.candidates).toHaveBeenCalledTimes(1);
    expect(ctx.api.candidates.mock.calls[0]![1].keyword).toBe("ab");
  });
  it("新的搜索结果不再包含已选教师时清空选择，仍在结果中则保留", async () => {
    const flow = await openTeachers();
    flow.candidateId.value = "t2";
    ctx.api.candidates.mockResolvedValueOnce(pageOf([{ id: "t1", name: "甲" }]));
    vi.useFakeTimers();
    flow.searchCandidates("甲");
    await vi.advanceTimersByTimeAsync(CANDIDATE_SEARCH_DELAY);
    await flush();
    expect(flow.candidateId.value).toBe("");
    ctx.api.candidates.mockResolvedValueOnce(pageOf([{ id: "t2", name: "乙" }]));
    flow.candidateId.value = "t2";
    flow.searchCandidates("乙");
    await vi.advanceTimersByTimeAsync(CANDIDATE_SEARCH_DELAY);
    await flush();
    expect(flow.candidateId.value).toBe("t2");
  });
  it("当前学科已在任教列表的教师标记已在列表并禁用，换学科后可以再选", async () => {
    const flow = await openTeachers();
    const listed = flow.candidateOptions.value.find((person) => person.id === "t1")!;
    const other = flow.candidateOptions.value.find((person) => person.id === "t2")!;
    expect(listed.disabled).toBe(true);
    expect(listed.label).toBe("甲（已在列表）");
    expect(other.disabled).toBe(false);
    expect(other.label).toBe("乙");
    flow.candidateSubject.value = "数学";
    await nextTick();
    expect(flow.candidateOptions.value.find((person) => person.id === "t1")!.disabled).toBe(false);
    flow.candidateId.value = "t1";
    flow.candidateSubject.value = "科学";
    await nextTick();
    expect(flow.candidateId.value).toBe("");
    flow.candidateSubject.value = "数学";
    flow.candidateId.value = "t1";
    flow.addTeacher();
    expect(flow.teacherDraft.value.filter((row) => row.teacherId === "t1" && row.subject === "数学")).toHaveLength(1);
    flow.candidateId.value = "t1";
    flow.candidateSubject.value = "数学";
    flow.addTeacher();
    expect(flow.editorError.value).toBe("请选择教师并选择任教学科。");
    expect(flow.teacherDraft.value.filter((row) => row.teacherId === "t1")).toHaveLength(2);
  });
  it("滚到下拉底部才按已提交的关键词继续翻页，未提交的输入不参与", async () => {
    const first = Array.from({ length: CANDIDATE_PAGE_SIZE }, (_, index) => ({ id: `p${index}`, name: `教师${index}` }));
    const second = [{ id: "p-extra", name: "教师续" }];
    ctx.api.candidates.mockImplementation(async (_id: string, filters: { page: number; keyword: string }) => {
      if (filters.keyword === "续") return pageOf(second, 1);
      return filters.page === 1 ? pageOf(first, 21) : pageOf(second, 21, 2);
    });
    const flow = await openTeachers();
    expect(flow.candidateOptions.value).toHaveLength(CANDIDATE_PAGE_SIZE);
    expect(ctx.api.candidates).toHaveBeenLastCalledWith("source", { page: 1, pageSize: CANDIDATE_PAGE_SIZE, keyword: "" });
    vi.useFakeTimers();
    flow.searchCandidates("  续  ");
    flow.onCandidateEnd("top");
    await flow.loadMoreCandidates();
    expect(ctx.api.candidates).toHaveBeenLastCalledWith("source", { page: 2, pageSize: CANDIDATE_PAGE_SIZE, keyword: "" });
    expect(flow.candidateOptions.value.map((person) => person.id)).toContain("p-extra");
    await vi.advanceTimersByTimeAsync(CANDIDATE_SEARCH_DELAY);
    await flush();
    expect(ctx.api.candidates).toHaveBeenLastCalledWith("source", { page: 1, pageSize: CANDIDATE_PAGE_SIZE, keyword: "续" });
    expect(flow.candidateOptions.value).toHaveLength(1);
    const calls = ctx.api.candidates.mock.calls.length;
    await flow.loadMoreCandidates();
    flow.onCandidateEnd("bottom");
    expect(ctx.api.candidates.mock.calls.length).toBe(calls);
  });
});
